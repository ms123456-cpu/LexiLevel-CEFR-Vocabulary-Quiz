"""
Team 3 - Secure backend for the CEFR Vocabulary Quiz
Covers FR1-FR10: registration, login, logout, sessions, rate limiting,
password reset, per-user results, history, CSV export, account deletion, HTTPS.

Stack: Python 3 / Flask / SQLite (swap DATABASE_URL for PostgreSQL in production)
Run:   pip install flask argon2-cffi openpyxl
       python app.py            (dev, http://127.0.0.1:5000, FORCE_HTTPS=0)
"""
import csv
import hashlib
import io
import os
import re
import random
import secrets
import smtplib
import sqlite3
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from flask import Flask, g, jsonify, request, make_response, redirect, send_from_directory

import scoring  # Teams 4/5: scoring rule and CEFR mapping (FR15, FR16)

# ----------------------------------------------------------------------------
# Configuration (all secrets / tunables come from environment, never client)
# ----------------------------------------------------------------------------
CFG = {
    "DB_PATH": os.environ.get("DB_PATH", "cefr_quiz.db"),
    "WORDBANK_XLSX": os.environ.get("WORDBANK_XLSX", "CEFR_Word_Bank_All_Levels.xlsx"),
    "FORCE_HTTPS": os.environ.get("FORCE_HTTPS", "1") == "1",
    "SESSION_IDLE_MIN": 30,          # idle timeout
    "SESSION_ABSOLUTE_HOURS": 8,     # hard expiry
    "RESET_TOKEN_MIN": 30,           # password-reset link lifetime
    "LOCK_MAX_FAILS_EMAIL": 5,       # failures per account per window
    "LOCK_MAX_FAILS_IP": 20,         # failures per IP per window
    "LOCK_WINDOW_MIN": 15,
    "PW_MIN": 10,
    "PW_MAX": 128,
    "APP_BASE_URL": os.environ.get("APP_BASE_URL", "https://cefr-quiz.example.edu"),
    # e-mail (password reset). If SMTP_HOST is empty the app runs in dev mode and keeps mails in OUTBOX.
    "SMTP_HOST": os.environ.get("SMTP_HOST", ""),
    "SMTP_PORT": int(os.environ.get("SMTP_PORT", "587")),
    "SMTP_USER": os.environ.get("SMTP_USER", ""),
    "SMTP_PASS": os.environ.get("SMTP_PASS", ""),
    "MAIL_FROM": os.environ.get("MAIL_FROM", "CEFR Quiz <no-reply@cefr-quiz.example.edu>"),
    # pronunciation thresholds (interim; Teams 4/5 own the final rule - Design Challenge 2)
    "PRON_CORRECT_SIM": 1.0,
    "PRON_CLOSE_SIM": 0.80,   # Teams 4/5: similarity >= 80% = close
    "MIN_ITEMS_PER_LEVEL": 15,  # FR12: every level must have at least this many items in the word bank
    "QUIZ_RUN_HOURS": 3,   # an issued quiz must be submitted within this time
    # Front end (Teams 1/2 pages) is served by this same server, so the session cookie works (same origin).
    "FRONTEND_DIR": os.environ.get("FRONTEND_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend")),
}
LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"]
COOKIE = "__Host-sid"  # __Host- prefix: Secure, Path=/, no Domain -> blocks subdomain cookie injection

# Argon2id with OWASP-recommended parameters (19 MiB memory, 2 iterations, 1 lane)
ph = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16)
DUMMY_HASH = ph.hash("dummy-password-for-timing")  # used so unknown emails take the same time

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$")
COMMON_PASSWORDS = {
    "password123", "1234567890", "qwerty12345", "password1!", "iloveyou123",
    "welcome123", "admin12345", "letmein123", "pakistan123", "abc1234567",
}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024   # reject oversized bodies (413)
if os.environ.get("TRUSTED_PROXY") == "1":      # behind Nginx/Render/Railway: use real client IP for rate limiting
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
OUTBOX = []  # dev mode only (SMTP_HOST not set)


def send_email(to, subject, body):
    """Send via SMTP with STARTTLS (works with Gmail SMTP, SendGrid, Mailgun, Brevo...)."""
    if not CFG["SMTP_HOST"]:
        # Dev mode (no mail server set): keep the mail and print it in the server window so a tester can open the link.
        OUTBOX.append({"to": to, "subject": subject, "body": body})
        print(f"\n[DEV MODE - e-mail not sent, SMTP_HOST not set]\nTo: {to}\nSubject: {subject}\n{body}\n", flush=True)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = CFG["MAIL_FROM"], to, subject
    msg.set_content(body)
    with smtplib.SMTP(CFG["SMTP_HOST"], CFG["SMTP_PORT"], timeout=10) as s:
        s.starttls()
        if CFG["SMTP_USER"]:
            s.login(CFG["SMTP_USER"], CFG["SMTP_PASS"])
        s.send_message(msg)


def now():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def sha256(s):
    return hashlib.sha256(s.encode()).hexdigest()


# ----------------------------------------------------------------------------
# Database
# ----------------------------------------------------------------------------
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
    user_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT    NOT NULL,
    created_at      TEXT    NOT NULL,
    last_login_at   TEXT,
    privacy_ack_at  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash      TEXT    NOT NULL UNIQUE,
    csrf_token      TEXT    NOT NULL,
    created_at      TEXT    NOT NULL,
    last_seen_at    TEXT    NOT NULL,
    expires_at      TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    reset_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash      TEXT    NOT NULL UNIQUE,
    created_at      TEXT    NOT NULL,
    expires_at      TEXT    NOT NULL,
    used_at         TEXT
);
CREATE TABLE IF NOT EXISTS login_attempts (
    attempt_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT    NOT NULL COLLATE NOCASE,
    ip_hash         TEXT    NOT NULL,
    success         INTEGER NOT NULL CHECK (success IN (0,1)),
    attempted_at    TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS quiz_attempts (
    quiz_attempt_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    mode                TEXT    NOT NULL CHECK (mode IN ('fixed','adaptive')),
    started_at          TEXT    NOT NULL,
    completed_at        TEXT    NOT NULL,
    total_items         INTEGER NOT NULL,
    correct_items       INTEGER NOT NULL,
    dont_know_items     INTEGER NOT NULL,
    cefr_estimate       TEXT    CHECK (cefr_estimate IN ('Below A1','A1','A2','B1','B2','C1','C2')),
    pronunciation_score REAL    CHECK (pronunciation_score BETWEEN 0 AND 100),
    client_request_id   TEXT
);
CREATE TABLE IF NOT EXISTS item_responses (
    response_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_attempt_id INTEGER NOT NULL REFERENCES quiz_attempts(quiz_attempt_id) ON DELETE CASCADE,
    item_id         TEXT    NOT NULL,
    cefr_level      TEXT    NOT NULL,
    selected_option TEXT    CHECK (selected_option IN ('A','B','C','D') OR selected_option IS NULL),
    is_correct      INTEGER NOT NULL CHECK (is_correct IN (0,1)),
    response_ms     INTEGER
);
CREATE TABLE IF NOT EXISTS pronunciation_responses (
    pron_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_attempt_id INTEGER NOT NULL REFERENCES quiz_attempts(quiz_attempt_id) ON DELETE CASCADE,
    item_id         TEXT    NOT NULL,
    recognized_text TEXT,
    outcome         TEXT    NOT NULL CHECK (outcome IN ('correct','close','incorrect','no_speech')),
    similarity      REAL,
    tries           INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS ix_login_email_time ON login_attempts(email, attempted_at);
CREATE INDEX IF NOT EXISTS ix_login_ip_time ON login_attempts(ip_hash, attempted_at);
CREATE INDEX IF NOT EXISTS ix_attempts_user ON quiz_attempts(user_id, completed_at);
-- Anti-cheating: the questions and words the server issued for one quiz. Only these can be answered, once.
CREATE TABLE IF NOT EXISTS quiz_runs (
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    quiz_token      TEXT    NOT NULL UNIQUE,
    quiz_items      TEXT    NOT NULL,           -- space-separated item IDs issued by /api/quiz/items
    pron_items      TEXT    NOT NULL DEFAULT '',-- space-separated item IDs issued by /api/pronunciation/items
    created_at      TEXT    NOT NULL,
    used_at         TEXT                        -- set when the attempt is saved; a run cannot be used twice
);
CREATE INDEX IF NOT EXISTS ix_runs_user ON quiz_runs(user_id);
-- Adaptive mode (Teams 4/5): the browser needs to know right/wrong after each answer to pick the next level.
-- The answer is locked here at that moment, so it cannot be changed when the attempt is saved.
CREATE TABLE IF NOT EXISTS quiz_answers (
    run_id          INTEGER NOT NULL REFERENCES quiz_runs(run_id) ON DELETE CASCADE,
    item_id         TEXT    NOT NULL,
    selected_option TEXT,
    PRIMARY KEY (run_id, item_id)
);
"""

# Added later: safe retry of "save attempt" (NFR reliability). Applied separately so older DB files are upgraded too.
MIGRATIONS = [
    ("quiz_attempts", "client_request_id", "ALTER TABLE quiz_attempts ADD COLUMN client_request_id TEXT"),
]
INDEX_IDEMPOTENCY = ("CREATE UNIQUE INDEX IF NOT EXISTS ux_attempt_request "
                     "ON quiz_attempts(user_id, client_request_id) WHERE client_request_id IS NOT NULL")


def db():
    if "db" not in g:
        g.db = sqlite3.connect(CFG["DB_PATH"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    conn = sqlite3.connect(CFG["DB_PATH"])
    conn.executescript(SCHEMA)
    for tbl, col, ddl in MIGRATIONS:
        if col not in [r[1] for r in conn.execute(f"PRAGMA table_info({tbl})")]:
            conn.execute(ddl)
    conn.execute(INDEX_IDEMPOTENCY)
    conn.commit()
    conn.close()


# ----------------------------------------------------------------------------
# Word bank (answers stay on the server; only IDs travel to the browser)
# ----------------------------------------------------------------------------
WORDBANK = {}


def load_wordbank(path=None):
    import openpyxl
    path = path or CFG["WORDBANK_XLSX"]
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.path.basename(path)) if "__file__" in globals() else path
    if not os.path.isfile(path) and os.path.isfile(here):
        path = here
    wb = openpyxl.load_workbook(path, read_only=True)
    for lvl in LEVELS:
        if lvl not in wb.sheetnames:
            continue
        for row in wb[lvl].iter_rows(min_row=2, values_only=True):
            if row[0]:
                WORDBANK[row[0]] = {"level": row[2], "answer": row[10], "word": row[1], "pos": row[3],
                                    "type": row[4], "question": row[5], "options": list(row[6:10]),
                                    "ipa_us": row[11], "ipa_uk": row[12], "audio_us": row[13], "audio_uk": row[14]}
    wb.close()


# ----------------------------------------------------------------------------
# Helpers: errors, validation, security headers, HTTPS
# ----------------------------------------------------------------------------
def err(status, code, message, **extra):
    body = {"error": {"code": code, "message": message}}
    body["error"].update(extra)
    return jsonify(body), status


def body():
    """JSON object body or {} (never a list/str/number, which would crash handlers)."""
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def as_str(v):
    return v if isinstance(v, str) else ""


@app.errorhandler(404)
def _404(_):
    return err(404, "not_found", "Not found.")


@app.errorhandler(405)
def _405(_):
    return err(405, "method_not_allowed", "Method not allowed.")


@app.errorhandler(413)
def _413(_):
    return err(413, "too_large", "Request is too large.")


@app.errorhandler(500)
def _500(_):
    return err(500, "server_error", "Something went wrong. Please try again.")


def validate_email(email):
    if not email or not isinstance(email, str):
        return "Email is required."
    if len(email) > 254 or not EMAIL_RE.match(email):
        return "Enter a valid email address (e.g. name@example.com)."
    return None


def validate_password(pw, email=""):
    if not pw or not isinstance(pw, str):
        return "Password is required."
    if len(pw) < CFG["PW_MIN"]:
        return f"Password must be at least {CFG['PW_MIN']} characters."
    if len(pw) > CFG["PW_MAX"]:
        return f"Password must be at most {CFG['PW_MAX']} characters."
    classes = sum([bool(re.search(r"[a-z]", pw)), bool(re.search(r"[A-Z]", pw)),
                   bool(re.search(r"\d", pw)), bool(re.search(r"[^A-Za-z0-9]", pw))])
    if classes < 3:
        return "Password must use at least 3 of: lowercase, uppercase, digit, symbol."
    if pw.lower() in COMMON_PASSWORDS:
        return "This password is too common. Choose a different one."
    local = (email or "").split("@")[0].lower()
    if len(local) >= 4 and local in pw.lower():
        return "Password must not contain your email name."
    return None


def client_ip_hash():
    # store only a hash of the IP (data minimisation); used solely for rate limiting
    return sha256((request.remote_addr or "unknown") + "|cefr-salt")


@app.before_request
def enforce_https():
    if not CFG["FORCE_HTTPS"]:
        return None
    secure = request.is_secure or request.headers.get("X-Forwarded-Proto", "") == "https"
    if not secure:
        if request.method == "GET":
            return redirect(request.url.replace("http://", "https://", 1), code=301)
        return err(400, "https_required", "HTTPS is required.")
    return None


@app.after_request
def security_headers(resp):
    resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    # Scripts: only our own .js files (no inline script). Styles: the pages' stylesheet, inline style attributes and
    # Google Fonts. media-src allows the word-bank audio links (Google TTS).
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; media-src 'self' https://translate.google.com; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ----------------------------------------------------------------------------
# Sessions (server-side, opaque token in Secure HttpOnly SameSite=Strict cookie)
# ----------------------------------------------------------------------------
def create_session(user_id):
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    t = now()
    db().execute("DELETE FROM sessions WHERE expires_at < ?", (iso(t),))  # housekeeping: purge expired sessions
    db().execute(
        "INSERT INTO sessions (user_id, token_hash, csrf_token, created_at, last_seen_at, expires_at) "
        "VALUES (?,?,?,?,?,?)",
        (user_id, sha256(token), csrf, iso(t), iso(t), iso(t + timedelta(hours=CFG["SESSION_ABSOLUTE_HOURS"]))),
    )
    return token, csrf


def set_session_cookie(resp, token):
    resp.set_cookie(COOKIE, token, httponly=True, secure=True, samesite="Strict", path="/",
                    max_age=CFG["SESSION_ABSOLUTE_HOURS"] * 3600)


def clear_session_cookie(resp):
    resp.set_cookie(COOKIE, "", expires=0, httponly=True, secure=True, samesite="Strict", path="/")


def current_session():
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    row = db().execute("SELECT * FROM sessions WHERE token_hash = ?", (sha256(token),)).fetchone()
    if not row:
        return None
    t = now()
    expired = iso(t) > row["expires_at"]
    idle = iso(t - timedelta(minutes=CFG["SESSION_IDLE_MIN"])) > row["last_seen_at"]
    if expired or idle:
        db().execute("DELETE FROM sessions WHERE session_id = ?", (row["session_id"],))
        db().commit()
        return None
    db().execute("UPDATE sessions SET last_seen_at = ? WHERE session_id = ?", (iso(t), row["session_id"]))
    db().commit()
    return row


def login_required(f):
    """Authentication + CSRF check for every protected endpoint (FR5)."""
    @wraps(f)
    def wrapper(*a, **kw):
        s = current_session()
        if not s:
            return err(401, "not_authenticated", "Please log in.")
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            sent = request.headers.get("X-CSRF-Token", "")
            if not secrets.compare_digest(sent, s["csrf_token"]):
                return err(403, "csrf_failed", "Security token missing or invalid. Refresh and try again.")
        g.session = s
        g.user_id = s["user_id"]
        return f(*a, **kw)
    return wrapper


# ----------------------------------------------------------------------------
# Rate limiting / lockout (FR6)
# ----------------------------------------------------------------------------
def lockout_status(email, ip_hash):
    since = iso(now() - timedelta(minutes=CFG["LOCK_WINDOW_MIN"]))
    q = db().execute
    # failures since last success for this email inside the window
    last_ok = q("SELECT MAX(attempted_at) FROM login_attempts WHERE email=? AND success=1", (email,)).fetchone()[0]
    start = max(since, last_ok) if last_ok else since
    fails_email = q("SELECT COUNT(*), MIN(attempted_at) FROM login_attempts "
                    "WHERE email=? AND success=0 AND attempted_at > ?", (email, start)).fetchone()
    fails_ip = q("SELECT COUNT(*) FROM login_attempts WHERE ip_hash=? AND success=0 AND attempted_at > ?",
                 (ip_hash, since)).fetchone()[0]
    if fails_email[0] >= CFG["LOCK_MAX_FAILS_EMAIL"] or fails_ip >= CFG["LOCK_MAX_FAILS_IP"]:
        return CFG["LOCK_WINDOW_MIN"] * 60
    return 0


def record_login(email, ip_hash, success):
    db().execute("INSERT INTO login_attempts (email, ip_hash, success, attempted_at) VALUES (?,?,?,?)",
                 (email, ip_hash, 1 if success else 0, iso(now())))
    # retention: purge login logs older than 24 h
    db().execute("DELETE FROM login_attempts WHERE attempted_at < ?", (iso(now() - timedelta(hours=24)),))
    db().commit()


# ----------------------------------------------------------------------------
# Auth endpoints
# ----------------------------------------------------------------------------
@app.post("/api/auth/register")
def register():                                                    # FR1, FR2, FR3
    data = body()
    email = as_str(data.get("email")).strip().lower()
    pw = as_str(data.get("password"))
    errors = {}
    e1 = validate_email(email)
    if e1:
        errors["email"] = e1
    e2 = validate_password(pw, email)
    if e2:
        errors["password"] = e2
    if data.get("password_confirm") is not None and data.get("password_confirm") != pw:
        errors["password_confirm"] = "Passwords do not match."
    if not data.get("privacy_ack"):
        errors["privacy_ack"] = "Please accept the privacy notice to continue."
    if errors:
        return err(422, "validation_failed", "Please fix the highlighted fields.", fields=errors)
    if db().execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        return err(409, "email_taken", "An account with this email already exists. Log in or reset your password.")
    t = iso(now())
    try:
        cur = db().execute("INSERT INTO users (email, password_hash, created_at, privacy_ack_at) VALUES (?,?,?,?)",
                           (email, ph.hash(pw), t, t))
        token, csrf = create_session(cur.lastrowid)
        db().commit()
    except sqlite3.IntegrityError:  # race on UNIQUE(email)
        db().rollback()
        return err(409, "email_taken", "An account with this email already exists. Log in or reset your password.")
    resp = make_response(jsonify({"user": {"email": email}, "csrf_token": csrf}), 201)
    set_session_cookie(resp, token)
    return resp


@app.post("/api/auth/login")
def login():                                                       # FR4, FR6
    data = body()
    email = as_str(data.get("email")).strip().lower()
    pw = as_str(data.get("password"))
    iph = client_ip_hash()
    retry = lockout_status(email, iph)
    if retry:
        r = err(429, "too_many_attempts",
                f"Too many failed attempts. Try again in {retry // 60} minutes or reset your password.")
        r[0].headers["Retry-After"] = str(retry)
        return r
    user = db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    ok = False
    try:
        ph.verify(user["password_hash"] if user else DUMMY_HASH, pw)
        ok = user is not None
    except (VerifyMismatchError, InvalidHashError):
        ok = False
    record_login(email, iph, ok)
    if not ok:
        return err(401, "invalid_credentials", "Invalid email or password.")
    if ph.check_needs_rehash(user["password_hash"]):
        db().execute("UPDATE users SET password_hash=? WHERE user_id=?", (ph.hash(pw), user["user_id"]))
    db().execute("UPDATE users SET last_login_at=? WHERE user_id=?", (iso(now()), user["user_id"]))
    token, csrf = create_session(user["user_id"])  # new token every login -> no session fixation
    db().commit()
    resp = make_response(jsonify({"user": {"email": user["email"]}, "csrf_token": csrf}))
    set_session_cookie(resp, token)
    return resp


@app.post("/api/auth/logout")
@login_required
def logout():                                                      # FR7
    db().execute("DELETE FROM sessions WHERE session_id = ?", (g.session["session_id"],))
    db().commit()
    resp = make_response(jsonify({"message": "Logged out."}))
    clear_session_cookie(resp)
    return resp


@app.get("/api/auth/me")
@login_required
def me():
    u = db().execute("SELECT email, created_at, last_login_at FROM users WHERE user_id=?", (g.user_id,)).fetchone()
    return jsonify({"user": dict(u), "csrf_token": g.session["csrf_token"]})


@app.post("/api/auth/password-reset/request")
def reset_request():                                               # FR8 (step 1)
    data = body()
    email = as_str(data.get("email")).strip().lower()
    generic = jsonify({"message": "If an account exists for that email, a reset link has been sent."})
    if validate_email(email):
        return generic, 202
    user = db().execute("SELECT user_id FROM users WHERE email=?", (email,)).fetchone()
    if user:
        # one live token per user: older unused ones are invalidated
        db().execute("DELETE FROM password_reset_tokens WHERE user_id=? AND used_at IS NULL", (user["user_id"],))
        token = secrets.token_urlsafe(32)
        t = now()
        db().execute("INSERT INTO password_reset_tokens (user_id, token_hash, created_at, expires_at) VALUES (?,?,?,?)",
                     (user["user_id"], sha256(token), iso(t), iso(t + timedelta(minutes=CFG["RESET_TOKEN_MIN"]))))
        db().commit()
        link = f"{CFG['APP_BASE_URL']}/reset-password.html?token={token}"
        try:
            send_email(email, "Reset your CEFR Quiz password",
                       f"Someone asked to reset the password for this account.\n\n"
                       f"Open this link within {CFG['RESET_TOKEN_MIN']} minutes to choose a new password:\n{link}\n\n"
                       f"The link works once. If you did not ask for this, ignore this e-mail.")
        except (smtplib.SMTPException, OSError):
            app.logger.exception("reset e-mail failed")  # same generic reply either way (no enumeration)
    return generic, 202


@app.post("/api/auth/password-reset/confirm")
def reset_confirm():                                               # FR8 (step 2)
    data = body()
    token = as_str(data.get("token"))
    pw = as_str(data.get("new_password"))
    row = db().execute("SELECT r.*, u.email FROM password_reset_tokens r JOIN users u USING(user_id) "
                       "WHERE r.token_hash=?", (sha256(token),)).fetchone()
    if not row or row["used_at"] or iso(now()) > row["expires_at"]:
        return err(400, "invalid_token", "This reset link is invalid or has expired. Request a new one.")
    e = validate_password(pw, row["email"])
    if e:
        return err(422, "validation_failed", e, fields={"new_password": e})
    db().execute("UPDATE users SET password_hash=? WHERE user_id=?", (ph.hash(pw), row["user_id"]))
    db().execute("UPDATE password_reset_tokens SET used_at=? WHERE reset_id=?", (iso(now()), row["reset_id"]))
    db().execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))   # sign out everywhere
    db().execute("DELETE FROM login_attempts WHERE email=? AND success=0", (row["email"],))  # lift lockout after proof of e-mail ownership
    db().commit()
    return jsonify({"message": "Password updated. Please log in with your new password."})


@app.delete("/api/account")
@login_required
def delete_account():                                              # FR9
    data = body()
    u = db().execute("SELECT password_hash FROM users WHERE user_id=?", (g.user_id,)).fetchone()
    try:
        ph.verify(u["password_hash"], as_str(data.get("password")))
    except (VerifyMismatchError, InvalidHashError):
        return err(401, "reauth_failed", "Password is incorrect. Account was not deleted.")
    email = db().execute("SELECT email FROM users WHERE user_id=?", (g.user_id,)).fetchone()["email"]
    with db():  # one transaction; ON DELETE CASCADE removes sessions, tokens, attempts, responses
        db().execute("DELETE FROM users WHERE user_id=?", (g.user_id,))
        db().execute("DELETE FROM login_attempts WHERE email=?", (email,))
    resp = make_response(jsonify({"message": "Your account and all associated data have been deleted."}))
    clear_session_cookie(resp)
    return resp


# ----------------------------------------------------------------------------
# Per-user results storage (FR5, FR9; supports FR16 & FR27 for Teams 4/5)
# ----------------------------------------------------------------------------
def estimate_level(per_level):
    """FR15: weighted, guessing-corrected scoring and CEFR mapping live in scoring.py (rules in SCORING.md).
    per_level = {"A1": {"total": n, "correct": c, "dont_know": d}, ...}"""
    return scoring.estimate_level(per_level)


def _norm(t):
    return re.sub(r"[^a-z]", "", (t or "").lower())


def _levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


HOMOPHONES = [  # words a speech recogniser cannot tell apart from their sound: either spelling counts as the target
    {"write", "right", "rite"}, {"hear", "here"}, {"two", "to", "too"}, {"there", "their", "theyre"},
    {"buy", "by", "bye"}, {"know", "no"}, {"son", "sun"}, {"see", "sea"}, {"week", "weak"}, {"wait", "weight"},
    {"meet", "meat"}, {"new", "knew"}, {"one", "won"}, {"pair", "pear", "pare"}, {"piece", "peace"},
    {"plain", "plane"}, {"road", "rode"}, {"sale", "sail"}, {"tale", "tail"}, {"whole", "hole"},
    {"wear", "where", "ware"}, {"which", "witch"}, {"allowed", "aloud"}, {"principal", "principle"},
    {"stationary", "stationery"}, {"brake", "break"}, {"cereal", "serial"}, {"course", "coarse"},
    {"fair", "fare"}, {"flour", "flower"}, {"for", "four", "fore"}, {"hair", "hare"}, {"idle", "idol"},
    {"mail", "male"}, {"missed", "mist"}, {"sight", "site", "cite"}, {"steal", "steel"}, {"threw", "through"},
    {"waste", "waist"}, {"cell", "sell"}, {"die", "dye"}, {"eye", "i"}, {"made", "maid"}, {"mind", "mined"},
]


def grade_pronunciation(target, heard):
    """Server-side grading of the speech-recognition transcript (FR22, Teams 4/5; method in SCORING.md section 3).
    similarity = 1 - edit_distance / longer_length on letters only.
      exact match (or a homophone of the target)  -> correct
      similarity >= 80%                           -> close
      otherwise                                   -> incorrect
    Short words (3 letters or fewer) are judged on exact match only, because one wrong letter already changes them
    to a different word.  This is an intelligibility check, not a phoneme-level assessment."""
    t, h = _norm(target), _norm(heard)
    if not h:
        return "no_speech", 0.0
    if t == h or any(t in g and h in g for g in HOMOPHONES):
        return "correct", 1.0
    sim = round(1 - _levenshtein(t, h) / max(len(t), len(h)), 2)
    if len(t) > 3 and sim >= CFG["PRON_CLOSE_SIM"]:
        return "close", sim
    return "incorrect", sim


def wordbank_report():
    """Number of items per level (FR12)."""
    return {lvl: sum(1 for v in WORDBANK.values() if v["level"] == lvl) for lvl in LEVELS}


def _sample(per_level_arg, default, cap):
    short = {l: n for l, n in wordbank_report().items() if n < CFG["MIN_ITEMS_PER_LEVEL"]}
    if short:  # FR12: refuse to start a quiz if a level has too few items
        return None, err(500, "wordbank_short", "Not enough items in the word bank for level(s): "
                         + ", ".join(f"{l} ({n})" for l, n in short.items()) + f". Each level needs {CFG['MIN_ITEMS_PER_LEVEL']}.")
    try:
        n = max(1, min(int(request.args.get("per_level", default)), cap))
    except ValueError:
        return None, err(422, "validation_failed", f"per_level must be a number 1-{cap}.")
    picked = []
    for lvl in LEVELS:
        ids = [k for k, v in WORDBANK.items() if v["level"] == lvl]
        if len(ids) < n:
            return None, err(500, "wordbank_short", f"Not enough {lvl} items in the word bank.")
        picked += random.sample(ids, n)
    return picked, None


@app.get("/api/quiz/items")
@login_required
def quiz_items():
    """Vocabulary questions WITHOUT answers, word, IPA or audio (those would reveal sentence-blank answers).
    Supports FR12/FR13 - Teams 4/5 own item selection (fixed or adaptive) on the client."""
    ids, e = _sample("per_level", 5, 15)
    if e:
        return e
    token = secrets.token_urlsafe(24)
    db().execute("INSERT INTO quiz_runs (user_id, quiz_token, quiz_items, created_at) VALUES (?,?,?,?)",
                 (g.user_id, token, " ".join(ids), iso(now())))
    db().commit()
    items = [_question(k) for k in ids]
    return jsonify({"quiz_token": token, "items": items, "count": len(items)})


def _question(k):
    """One quiz question for the browser. The Listen data (word, IPA, audio) is added only when the word is already
    printed in the question (e.g. "What does 'eat' mean?"), so it never gives away a fill-in-the-blank answer (FR17/FR18)."""
    v = WORDBANK[k]
    q = {"item_id": k, "level": v["level"], "question_type": v["type"], "question": v["question"],
         "options": dict(zip("ABCD", v["options"])), "listen": None}
    if re.search(r"\b" + re.escape(str(v["word"]).lower()) + r"\b", str(v["question"]).lower()):
        q["listen"] = {"word": v["word"], "ipa_us": v["ipa_us"], "ipa_uk": v["ipa_uk"],
                       "audio_us": v["audio_us"], "audio_uk": v["audio_uk"]}
    return q


def _open_run(token):
    """The caller's unused, unexpired quiz run for this token, or None."""
    if not isinstance(token, str) or not token:
        return None
    since = iso(now() - timedelta(hours=CFG["QUIZ_RUN_HOURS"]))
    return db().execute("SELECT * FROM quiz_runs WHERE quiz_token=? AND user_id=? AND used_at IS NULL AND created_at>=?",
                        (token, g.user_id, since)).fetchone()


@app.post("/api/quiz/answer")
@login_required
def quiz_answer():
    """Adaptive mode (FR13): lock the answer to ONE question and say whether it was right, so the browser can pick the
    next level.  The locked answer is the one used when the attempt is saved, so it cannot be changed afterwards.
    Only reveals right/wrong (not the correct option) for a question the user has just answered."""
    data = body()
    run = _open_run(data.get("quiz_token"))
    if not run:
        return err(422, "invalid_quiz", "Start the quiz first (quiz_token is missing, used or expired).")
    iid, sel = data.get("item_id"), data.get("selected_option")
    if not isinstance(iid, str) or iid not in run["quiz_items"].split() or iid not in WORDBANK:
        return err(422, "validation_failed", "This question was not part of this quiz.")
    if sel not in ("A", "B", "C", "D", None):
        return err(422, "validation_failed", "selected_option must be A-D or null (I don't know).")
    try:
        db().execute("INSERT INTO quiz_answers (run_id, item_id, selected_option) VALUES (?,?,?)", (run["run_id"], iid, sel))
        db().commit()
    except sqlite3.IntegrityError:
        return err(409, "already_answered", "This question was already answered.")
    return jsonify({"item_id": iid, "is_correct": sel == WORDBANK[iid]["answer"]})


@app.get("/api/pronunciation/items")
@login_required
def pronunciation_items():
    """Target words for the spoken test (word, IPA, audio) - FR17, FR18, FR20. Added to the quiz given by quiz_token."""
    run = _open_run(request.args.get("quiz_token"))
    if not run:
        return err(422, "invalid_quiz", "Start the quiz first (quiz_token from /api/quiz/items is missing, used or expired).")
    ids, e = _sample("per_level", 2, 4)
    if e:
        return e
    db().execute("UPDATE quiz_runs SET pron_items=? WHERE run_id=?", (" ".join(ids), run["run_id"]))
    db().commit()
    items = [{"item_id": k, "level": WORDBANK[k]["level"], "word": WORDBANK[k]["word"],
              "ipa_us": WORDBANK[k]["ipa_us"], "ipa_uk": WORDBANK[k]["ipa_uk"],
              "audio_us": WORDBANK[k]["audio_us"], "audio_uk": WORDBANK[k]["audio_uk"]} for k in ids]
    return jsonify({"items": items, "count": len(items)})


class _RunUsed(Exception):
    pass


def _started(v, fallback):
    """Client start time is informational only: accept 'YYYY-MM-DD HH:MM:SS' / ISO, never in the future."""
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        d = d.astimezone(timezone.utc) if d.tzinfo else d
        out = iso(d)
        return out if out <= fallback else fallback
    except (ValueError, TypeError):
        return fallback


@app.post("/api/attempts")
@login_required
def save_attempt():
    data = body()
    mode = data.get("mode")
    responses = data.get("responses")
    pron = data.get("pronunciation") or []
    if mode not in ("fixed", "adaptive"):
        return err(422, "validation_failed", "mode must be 'fixed' or 'adaptive'.")
    if not isinstance(responses, list) or not (1 <= len(responses) <= 100):
        return err(422, "validation_failed", "responses must be a list of 1-100 items.")
    if not isinstance(pron, list) or len(pron) > 40:
        return err(422, "validation_failed", "pronunciation must be a list of at most 40 items.")
    rid = data.get("client_request_id")
    if rid is not None and not (isinstance(rid, str) and 8 <= len(rid) <= 64 and re.fullmatch(r"[A-Za-z0-9_-]+", rid)):
        return err(422, "validation_failed", "client_request_id must be 8-64 letters, digits, '-' or '_'.")
    if rid:  # retry of an attempt that was already saved (e.g. response lost on a bad network): return the original result
        prev = db().execute("SELECT * FROM quiz_attempts WHERE user_id=? AND client_request_id=?", (g.user_id, rid)).fetchone()
        if prev:
            return _attempt_result(prev), 200
    run = _open_run(data.get("quiz_token"))
    if not run:
        return err(422, "invalid_quiz", "This quiz was not issued to you, was already submitted or has expired. Start a new quiz.")
    issued_q, issued_p = set(run["quiz_items"].split()), set(run["pron_items"].split())
    locked = {r["item_id"]: r["selected_option"] for r in
              db().execute("SELECT item_id, selected_option FROM quiz_answers WHERE run_id=?", (run["run_id"],))}
    per_level = {lvl: {"total": 0, "correct": 0, "dont_know": 0} for lvl in LEVELS}
    rows, seen = [], set()
    for r in responses:
        iid = r.get("item_id") if isinstance(r, dict) else None
        item = WORDBANK.get(iid) if isinstance(iid, str) else None
        if not item:
            return err(422, "validation_failed", f"Unknown item_id: {str(iid)[:20]}")
        if iid in seen:  # a question can be answered once per attempt (stops score inflation by repeating easy items)
            return err(422, "validation_failed", f"Duplicate item_id: {iid}")
        if iid not in issued_q:  # only questions the server issued for this quiz count (no reuse of earlier answers)
            return err(422, "validation_failed", f"Question {iid} was not part of this quiz.")
        seen.add(iid)
        sel = r.get("selected_option")
        if iid in locked:  # adaptive mode: the answer given at the time wins over anything the browser sends now
            sel = locked[iid]
        if sel not in ("A", "B", "C", "D", None):
            return err(422, "validation_failed", "selected_option must be A-D or null (I don't know).")
        ms = r.get("response_ms")
        ms = ms if isinstance(ms, int) and not isinstance(ms, bool) and 0 <= ms <= 3_600_000 else None
        correct = 1 if sel == item["answer"] else 0          # graded on the server, never trusted from client
        per_level[item["level"]]["total"] += 1
        per_level[item["level"]]["correct"] += correct
        per_level[item["level"]]["dont_know"] += 1 if sel is None else 0
        rows.append((iid, item["level"], sel, correct, ms))
    pron_rows, pron_ok, pseen = [], 0.0, set()
    for p in pron:
        piid = p.get("item_id") if isinstance(p, dict) else None
        if not isinstance(piid, str) or piid not in WORDBANK or piid in pseen \
                or not isinstance(p.get("recognized_text", ""), (str, type(None))):
            return err(422, "validation_failed", "Invalid pronunciation entry.")
        if piid not in issued_p:
            return err(422, "validation_failed", f"Word {piid} was not part of this quiz.")
        pseen.add(piid)
        heard = (p.get("recognized_text") or "")[:64]
        outcome, sim = grade_pronunciation(WORDBANK[piid]["word"], heard)  # client 'outcome' is ignored
        pron_ok += {"correct": 1, "close": 0.5}.get(outcome, 0)
        tries = p.get("tries")
        tries = tries if isinstance(tries, int) and not isinstance(tries, bool) else 1
        pron_rows.append((piid, heard, outcome, sim, max(1, min(tries, 3))))
    pron_score = round(100 * pron_ok / len(pron_rows), 1) if pron_rows else None
    total = len(rows)
    correct = sum(r[3] for r in rows)
    dont_know = sum(1 for r in rows if r[2] is None)
    t = iso(now())
    try:
      with db():  # atomic: attempt + all responses + closing the quiz run, together or not at all
        if db().execute("UPDATE quiz_runs SET used_at=? WHERE run_id=? AND used_at IS NULL", (t, run["run_id"])).rowcount != 1:
            raise _RunUsed()
        cur = db().execute(
            "INSERT INTO quiz_attempts (user_id, mode, started_at, completed_at, total_items, correct_items, "
            "dont_know_items, cefr_estimate, pronunciation_score, client_request_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (g.user_id, mode, _started(data.get("started_at"), t), t, total, correct, dont_know,
             estimate_level(per_level), pron_score, rid))
        aid = cur.lastrowid
        db().executemany("INSERT INTO item_responses (quiz_attempt_id, item_id, cefr_level, selected_option, "
                         "is_correct, response_ms) VALUES (?,?,?,?,?,?)", [(aid, *r) for r in rows])
        db().executemany("INSERT INTO pronunciation_responses (quiz_attempt_id, item_id, recognized_text, outcome, "
                         "similarity, tries) VALUES (?,?,?,?,?,?)", [(aid, *p) for p in pron_rows])
    except _RunUsed:
        return err(422, "invalid_quiz", "This quiz was already submitted. Start a new quiz.")
    return jsonify({"quiz_attempt_id": aid, "cefr_estimate": estimate_level(per_level),
                    "correct": correct, "total": total, "pronunciation_score": pron_score,
                    **_review(aid)}), 201


def _review(aid):
    """Everything the result screen needs (FR24, FR26). Correct answers are revealed only AFTER submission."""
    per_level = {lvl: {"total": 0, "correct": 0, "dont_know": 0} for lvl in LEVELS}
    responses, missed = [], []
    for r in db().execute("SELECT item_id, cefr_level, selected_option, is_correct FROM item_responses "
                          "WHERE quiz_attempt_id=? ORDER BY response_id", (aid,)):
        it = WORDBANK.get(r["item_id"], {})
        opts = dict(zip("ABCD", it.get("options", [])))
        per_level[r["cefr_level"]]["total"] += 1
        per_level[r["cefr_level"]]["correct"] += r["is_correct"]
        per_level[r["cefr_level"]]["dont_know"] += 1 if r["selected_option"] is None else 0
        row = {"item_id": r["item_id"], "cefr_level": r["cefr_level"], "selected_option": r["selected_option"],
               "is_correct": r["is_correct"], "word": it.get("word"), "question": it.get("question"),
               "correct_option": it.get("answer"), "correct_answer": opts.get(it.get("answer"))}
        responses.append(row)
        if not r["is_correct"]:
            missed.append({**row, "your_answer": opts.get(r["selected_option"]) if r["selected_option"] else None})
    pron = []
    for p in db().execute("SELECT item_id, recognized_text, outcome, similarity, tries FROM pronunciation_responses "
                          "WHERE quiz_attempt_id=? ORDER BY pron_id", (aid,)):
        it = WORDBANK.get(p["item_id"], {})
        pron.append({"item_id": p["item_id"], "cefr_level": it.get("level"), "word": it.get("word"),
                     "recognized_text": p["recognized_text"], "outcome": p["outcome"],
                     "similarity": p["similarity"], "tries": p["tries"]})
    return {"per_level": per_level, "responses": responses, "missed_items": missed, "pronunciation": pron,
            "scoring": scoring.summarize(per_level)}


def _attempt_result(a):
    """Rebuild the save-attempt response for a stored attempt (used when a save is retried)."""
    return jsonify({"quiz_attempt_id": a["quiz_attempt_id"], "cefr_estimate": a["cefr_estimate"],
                    "correct": a["correct_items"], "total": a["total_items"],
                    "pronunciation_score": a["pronunciation_score"], **_review(a["quiz_attempt_id"]),
                    "duplicate_of_earlier_save": True})


@app.get("/api/attempts")
@login_required
def history():
    rows = db().execute("SELECT quiz_attempt_id, mode, completed_at, total_items, correct_items, cefr_estimate, "
                        "pronunciation_score FROM quiz_attempts WHERE user_id=? ORDER BY completed_at DESC",
                        (g.user_id,)).fetchall()
    return jsonify({"attempts": [dict(r) for r in rows]})


@app.get("/api/attempts/<int:aid>")
@login_required
def attempt_detail(aid):
    a = db().execute("SELECT * FROM quiz_attempts WHERE quiz_attempt_id=? AND user_id=?", (aid, g.user_id)).fetchone()
    if not a:  # 404 (not 403) so other users' IDs cannot be probed
        return err(404, "not_found", "Attempt not found.")
    out = dict(a)
    out.pop("user_id", None)
    out.pop("client_request_id", None)
    out.update(_review(aid))
    return jsonify(out)


@app.get("/api/attempts/export.csv")
@login_required
def export_csv():
    rows = db().execute("SELECT completed_at, mode, total_items, correct_items, cefr_estimate, pronunciation_score "
                        "FROM quiz_attempts WHERE user_id=? ORDER BY completed_at", (g.user_id,)).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "mode", "total_items", "correct_items", "cefr_estimate", "pronunciation_score"])
    for r in rows:
        # neutralise spreadsheet formula injection
        w.writerow([("'" + str(v)) if str(v)[:1] in ("=", "+", "-", "@") else v for v in r])
    resp = make_response(buf.getvalue())
    resp.headers["Content-Type"] = "text/csv; charset=utf-8"
    resp.headers["Content-Disposition"] = "attachment; filename=cefr_history.csv"
    return resp


# ----------------------------------------------------------------------------
# Front-end pages (Teams 1/2) served from the same origin as the API
# ----------------------------------------------------------------------------
FRONTEND_TYPES = (".html", ".css", ".js", ".png", ".jpg", ".jpeg", ".svg", ".ico", ".webp", ".woff", ".woff2")


@app.get("/")
def frontend_home():
    if os.path.isfile(os.path.join(CFG["FRONTEND_DIR"], "index.html")):
        return send_from_directory(CFG["FRONTEND_DIR"], "index.html")
    return jsonify({"message": "CEFR quiz API is running. Put the front-end pages in the 'frontend' folder."})


@app.get("/<path:path>")
def frontend_file(path):
    # Never serve the API namespace, the word-bank JSON (it contains the answers) or any non-page file type.
    p = path.lower()
    if p.startswith("api/") or p.startswith("data/") or not p.endswith(FRONTEND_TYPES):
        return err(404, "not_found", "Not found.")
    return send_from_directory(CFG["FRONTEND_DIR"], path)  # safe_join inside: blocks ../ traversal


def create_app(**overrides):
    CFG.update(overrides)
    init_db()
    if not WORDBANK:
        load_wordbank()
    return app


if __name__ == "__main__":
    CFG["FORCE_HTTPS"] = os.environ.get("FORCE_HTTPS", "0") == "1"
    if "APP_BASE_URL" not in os.environ:          # dev: reset links point to this local server
        CFG["APP_BASE_URL"] = "http://127.0.0.1:5000"
    create_app()
    app.run(debug=False)
