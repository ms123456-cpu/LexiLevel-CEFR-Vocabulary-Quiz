"""Team 3 automated test suite - functional + security tests for FR1-FR10.
Run: python test_team3.py   (writes test_results.json)"""
import json
import re
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as T

DB = os.path.join(tempfile.mkdtemp(), "test.db")
WB = os.environ.get("WORDBANK_XLSX", "CEFR_Word_Bank_All_Levels.xlsx")
flask_app = T.create_app(DB_PATH=DB, WORDBANK_XLSX=WB, FORCE_HTTPS=True)
flask_app.testing = True
HTTPS = {"base_url": "https://localhost"}
results = []


def case(tid, fr, title, steps, expected, fn):
    try:
        actual, ok = fn()
    except Exception as e:  # noqa
        actual, ok = f"EXCEPTION: {e!r}", False
    results.append({"id": tid, "fr": fr, "title": title, "steps": steps, "expected": expected,
                    "actual": actual, "status": "Pass" if ok else "Fail"})
    print(f"{tid:7} {'PASS' if ok else 'FAIL'}  {title}  ->  {actual}")


def last_token():
    return re.search(r"token=([A-Za-z0-9_-]+)", T.OUTBOX[-1]["body"]).group(1)


def client():
    return flask_app.test_client()


def reg(c, email, pw="Str0ng!Pass#1", ack=True):
    return c.post("/api/auth/register", json={"email": email, "password": pw, "privacy_ack": ack}, **HTTPS)


def login(c, email, pw="Str0ng!Pass#1"):
    return c.post("/api/auth/login", json={"email": email, "password": pw}, **HTTPS)


def csrf(c):
    return c.get("/api/auth/me", **HTTPS).get_json()["csrf_token"]


def Q(c, body):
    """Test setup only: register a quiz run (issued questions) covering the items in body, as /api/quiz/items would."""
    if not isinstance(body, dict):
        return body
    me = c.get("/api/auth/me", **HTTPS)
    if me.status_code != 200:
        return body
    ids = lambda lst: " ".join(x["item_id"] for x in (lst if isinstance(lst, list) else [])
                              if isinstance(x, dict) and isinstance(x.get("item_id"), str))
    tok = "test-" + T.secrets.token_urlsafe(12)
    con = sqlite3.connect(DB)
    uid = con.execute("SELECT user_id FROM users WHERE email=?", (me.get_json()["user"]["email"],)).fetchone()[0]
    con.execute("INSERT INTO quiz_runs (user_id, quiz_token, quiz_items, pron_items, created_at) VALUES (?,?,?,?,?)",
                (uid, tok, ids(body.get("responses")), ids(body.get("pronunciation")), T.iso(T.now())))
    con.commit()
    con.close()
    return {**body, "quiz_token": tok}


ITEMS = ["A1-001", "A1-002", "A2-001", "A2-002", "B1-001", "B1-002", "B2-001", "C1-001", "C2-001", "C2-002"]
ANS = {"A1-001": "B", "A1-002": "B", "A2-001": "A", "A2-002": "C", "B1-001": "B", "B1-002": "A",
       "B2-001": "A", "C1-001": "A", "C2-001": "D", "C2-002": "C"}

# ---------------- FR1 / FR2 registration ----------------
c1 = client()
case("TC-01", "FR1", "Register with valid email and strong password",
     "POST /api/auth/register {ayesha.t3@example.com, Str0ng!Pass#1, privacy_ack}",
     "201 Created; session cookie set",
     lambda: (lambda r: (f"{r.status_code}; cookie={'__Host-sid' in r.headers.get('Set-Cookie','')}",
                         r.status_code == 201 and "__Host-sid" in r.headers.get("Set-Cookie", "")))(
         reg(c1, "ayesha.t3@example.com")))

case("TC-02", "FR2", "Reject invalid email format", "Register with email 'ayesha@@mail'",
     "422 with field error on email",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['fields'].get('email')}",
                         r.status_code == 422 and "email" in r.get_json()["error"]["fields"]))(
         reg(client(), "ayesha@@mail")))

case("TC-03", "FR2", "Reject short password", "Register with password 'Ab1!' (4 chars)",
     "422 'at least 10 characters'",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['fields'].get('password')}",
                         r.status_code == 422 and "at least 10" in r.get_json()["error"]["fields"]["password"]))(
         reg(client(), "short.pw@example.com", "Ab1!")))

case("TC-04", "FR2", "Reject weak password (one character class)", "Register with 'abcdefghijkl'",
     "422 'at least 3 of: lowercase, uppercase, digit, symbol'",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['fields'].get('password')}",
                         r.status_code == 422 and "3 of" in r.get_json()["error"]["fields"]["password"]))(
         reg(client(), "weak.pw@example.com", "abcdefghijkl")))

case("TC-05", "FR2", "Reject common password", "Register with 'Password123'",
     "422 'too common'",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['fields'].get('password')}",
                         r.status_code == 422 and "common" in r.get_json()["error"]["fields"]["password"]))(
         reg(client(), "common.pw@example.com", "Password123")))

case("TC-06", "FR2", "Reject duplicate account (case-insensitive)", "Register AYESHA.T3@EXAMPLE.COM again",
     "409 'already exists'",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['message']}",
                         r.status_code == 409))(reg(client(), "AYESHA.T3@EXAMPLE.COM")))

case("TC-07", "FR2", "Require privacy notice consent", "Register with privacy_ack=false",
     "422 field error privacy_ack",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['fields'].get('privacy_ack')}",
                         r.status_code == 422 and "privacy_ack" in r.get_json()["error"]["fields"]))(
         reg(client(), "noack@example.com", ack=False)))


# ---------------- FR3 hashing ----------------
def t_hash():
    con = sqlite3.connect(DB)
    h = con.execute("SELECT password_hash FROM users WHERE email='ayesha.t3@example.com'").fetchone()[0]
    con.close()
    return (h[:40] + "...", h.startswith("$argon2id$") and "Str0ng!Pass#1" not in h)


case("TC-08", "FR3", "Password stored as salted Argon2id hash", "Inspect users.password_hash in DB",
     "Value starts with $argon2id$, plaintext absent", t_hash)


def t_salt():
    reg(client(), "bilal.t3@example.com")  # same password as Ayesha
    con = sqlite3.connect(DB)
    hs = [r[0] for r in con.execute("SELECT password_hash FROM users WHERE email IN "
                                    "('ayesha.t3@example.com','bilal.t3@example.com')")]
    con.close()
    return (f"hashes differ = {hs[0] != hs[1]}", len(hs) == 2 and hs[0] != hs[1])


case("TC-09", "FR3", "Unique salt per user", "Two users register with the same password; compare hashes",
     "Hashes differ", t_salt)

# ---------------- FR4 login / session ----------------
c2 = client()


def t_login():
    r = login(c2, "ayesha.t3@example.com")
    sc = r.headers.get("Set-Cookie", "")
    flags = all(f in sc for f in ("HttpOnly", "Secure", "SameSite=Strict"))
    return (f"{r.status_code}; HttpOnly+Secure+SameSite=Strict={flags}", r.status_code == 200 and flags)


case("TC-10", "FR4", "Login issues secure HTTP-only session cookie", "POST /api/auth/login with valid creds",
     "200; cookie has HttpOnly, Secure, SameSite=Strict", t_login)

case("TC-11", "FR4", "Wrong password gives generic error", "Login with wrong password",
     "401 'Invalid email or password.'",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['message']}",
                         r.status_code == 401 and r.get_json()["error"]["message"] == "Invalid email or password."))(
         login(client(), "bilal.t3@example.com", "Wrong!Pass#99")))

case("TC-12", "FR4", "Unknown email gives the same generic error (no enumeration)", "Login nobody@example.com",
     "401 identical message to TC-11",
     lambda: (lambda r: (f"{r.status_code}; {r.get_json()['error']['message']}",
                         r.status_code == 401 and r.get_json()["error"]["message"] == "Invalid email or password."))(
         login(client(), "nobody@example.com")))


def t_idle():
    c = client()
    login(c, "bilal.t3@example.com")
    con = sqlite3.connect(DB)
    old = (datetime.now(timezone.utc) - timedelta(minutes=31)).strftime("%Y-%m-%d %H:%M:%S")
    con.execute("UPDATE sessions SET last_seen_at=? WHERE user_id=(SELECT user_id FROM users WHERE email="
                "'bilal.t3@example.com')", (old,))
    con.commit()
    con.close()
    r = c.get("/api/auth/me", **HTTPS)
    return (f"{r.status_code} after 31 min idle", r.status_code == 401)


case("TC-13", "FR4", "Session expires after 30 min idle", "Age session last_seen 31 min, call /api/auth/me",
     "401 not_authenticated", t_idle)

# ---------------- FR5 access control + CSRF ----------------
ca = client()
login(ca, "ayesha.t3@example.com")
tok_a = csrf(ca)
payload = {"mode": "fixed", "responses": [{"item_id": i, "selected_option": ANS[i]} for i in ITEMS[:6]] +
           [{"item_id": "B2-001", "selected_option": "C"}, {"item_id": "C1-001", "selected_option": None},
            {"item_id": "C2-001", "selected_option": "A"}, {"item_id": "C2-002", "selected_option": "B"}],
           "pronunciation": [{"item_id": "A1-001", "outcome": "correct", "recognized_text": "eat"},
                             {"item_id": "B1-001", "outcome": "close", "recognized_text": "admired"},
                             {"item_id": "C2-001", "outcome": "incorrect", "recognized_text": "a rose"}]}
save = ca.post("/api/attempts", json=Q(ca, payload), headers={"X-CSRF-Token": tok_a}, **HTTPS)
aid = save.get_json().get("quiz_attempt_id") if save.status_code == 201 else None

case("TC-14", "FR5", "Results endpoint requires login", "GET /api/attempts without cookie",
     "401", lambda: (lambda r: (str(r.status_code), r.status_code == 401))(client().get("/api/attempts", **HTTPS)))

case("TC-15", "FR5", "Save attempt; server grades answers", "POST /api/attempts (10 items, 6 correct) with CSRF token",
     "201; correct=6 computed server-side",
     lambda: (f"{save.status_code}; correct={save.get_json().get('correct')}; level={save.get_json().get('cefr_estimate')}",
              save.status_code == 201 and save.get_json()["correct"] == 6))

case("TC-16", "FR5", "Client cannot inject its own score", "POST attempt with extra field correct_items=10",
     "Server ignores it; correct reflects real answers",
     lambda: (lambda r: (f"{r.status_code}; correct={r.get_json().get('correct')}",
                         r.status_code == 201 and r.get_json()["correct"] == 6))(
         ca.post("/api/attempts", json=Q(ca, {**payload, "correct_items": 10, "cefr_estimate": "C2"}),
                 headers={"X-CSRF-Token": tok_a}, **HTTPS)))


def t_idor():
    cb = client()
    login(cb, "bilal.t3@example.com")
    r = cb.get(f"/api/attempts/{aid}", **HTTPS)
    h = cb.get("/api/attempts", **HTTPS).get_json()["attempts"]
    return (f"{r.status_code}; Bilal history count={len(h)}", r.status_code == 404 and len(h) == 0)


case("TC-17", "FR5", "User B cannot read User A's attempt (IDOR)", "Bilal requests /api/attempts/<Ayesha's id>",
     "404; Bilal's history is empty", t_idor)

case("TC-18", "FR5", "State-changing request without CSRF token rejected", "POST /api/attempts with no X-CSRF-Token",
     "403 csrf_failed",
     lambda: (lambda r: (str(r.status_code), r.status_code == 403))(ca.post("/api/attempts", json=payload, **HTTPS)))

case("TC-19", "FR5/NFR", "SQL injection in login is harmless", "Login email: ' OR '1'='1' --",
     "401 (parameterised query, no bypass)",
     lambda: (lambda r: (str(r.status_code), r.status_code == 401))(
         login(client(), "' OR '1'='1' --", "x")))

case("TC-20", "FR5/NFR", "Unknown / forged item_id rejected", "POST attempt with item_id \"<script>\"",
     "422 validation_failed",
     lambda: (lambda r: (str(r.status_code), r.status_code == 422))(
         ca.post("/api/attempts", json=Q(ca, {"mode": "fixed", "responses": [{"item_id": "<script>", "selected_option": "A"}]}),
                 headers={"X-CSRF-Token": tok_a}, **HTTPS)))


# ---------------- FR6 rate limiting ----------------
def t_lock():
    c = client()
    reg(c, "lock.t3@example.com")
    codes = [login(client(), "lock.t3@example.com", "Wrong!Pass#00").status_code for _ in range(5)]
    r = login(client(), "lock.t3@example.com")  # correct password, but locked
    return (f"5 fails={codes}; 6th (correct pw)={r.status_code}, Retry-After={r.headers.get('Retry-After')}",
            r.status_code == 429 and r.headers.get("Retry-After") == "900")


case("TC-21", "FR6", "Lockout after 5 failed logins", "5 wrong passwords, then the correct one",
     "6th attempt 429 with Retry-After: 900 s", t_lock)


# ---------------- FR7 logout ----------------
def t_logout():
    c = client()
    login(c, "bilal.t3@example.com")
    old_cookie = c.get_cookie("__Host-sid").value
    r = c.post("/api/auth/logout", headers={"X-CSRF-Token": csrf(c)}, **HTTPS)
    c2_ = client()
    c2_.set_cookie("__Host-sid", old_cookie, domain="localhost")  # replay stolen cookie
    r2 = c2_.get("/api/auth/me", **HTTPS)
    return (f"logout {r.status_code}; replay old cookie -> {r2.status_code}", r.status_code == 200 and r2.status_code == 401)


case("TC-22", "FR7", "Logout invalidates session server-side", "Logout, then replay the old cookie",
     "200 then 401", t_logout)


# ---------------- FR8 password reset ----------------
def t_reset():
    T.OUTBOX.clear()
    c = client()
    login(c, "bilal.t3@example.com")
    r1 = client().post("/api/auth/password-reset/request", json={"email": "bilal.t3@example.com"}, **HTTPS)
    r_unknown = client().post("/api/auth/password-reset/request", json={"email": "ghost@example.com"}, **HTTPS)
    tok = last_token()
    r2 = client().post("/api/auth/password-reset/confirm", json={"token": tok, "new_password": "N3w!Secure#Pw"}, **HTTPS)
    r3 = client().post("/api/auth/password-reset/confirm", json={"token": tok, "new_password": "An0ther!Pw#9"}, **HTTPS)
    old_sess = c.get("/api/auth/me", **HTTPS).status_code
    new_login = login(client(), "bilal.t3@example.com", "N3w!Secure#Pw").status_code
    same_msg = r1.get_json() == r_unknown.get_json()
    ok = r1.status_code == 202 and same_msg and r2.status_code == 200 and r3.status_code == 400 \
        and old_sess == 401 and new_login == 200
    return (f"request {r1.status_code} (same msg for unknown={same_msg}); confirm {r2.status_code}; "
            f"reuse {r3.status_code}; old session {old_sess}; new login {new_login}", ok)


case("TC-23", "FR8", "Password reset by emailed single-use link", "Request reset, confirm, reuse token, check sessions",
     "202 generic; 200; reuse 400; old sessions 401; new pw login 200", t_reset)


def t_reset_expired():
    T.OUTBOX.clear()
    client().post("/api/auth/password-reset/request", json={"email": "ayesha.t3@example.com"}, **HTTPS)
    tok = last_token()
    con = sqlite3.connect(DB)
    con.execute("UPDATE password_reset_tokens SET expires_at='2000-01-01 00:00:00' WHERE used_at IS NULL")
    con.commit()
    con.close()
    r = client().post("/api/auth/password-reset/confirm", json={"token": tok, "new_password": "N3w!Secure#Pw"}, **HTTPS)
    return (str(r.status_code), r.status_code == 400)


case("TC-24", "FR8", "Expired reset link rejected", "Set token expiry in the past, then confirm",
     "400 invalid_token", t_reset_expired)

# ---------------- FR9 history / export / delete ----------------
case("TC-25", "FR9", "User views own history", "GET /api/attempts as Ayesha",
     "200; list of her attempts only",
     lambda: (lambda r: (f"{r.status_code}; attempts={len(r.get_json()['attempts'])}",
                         r.status_code == 200 and len(r.get_json()["attempts"]) == 2))(ca.get("/api/attempts", **HTTPS)))

case("TC-26", "FR9", "Export history as CSV", "GET /api/attempts/export.csv",
     "200 text/csv with header row",
     lambda: (lambda r: (f"{r.status_code}; {r.headers['Content-Type']}; first line: {r.data.decode().splitlines()[0]}",
                         r.status_code == 200 and r.data.decode().startswith("date,mode")))(
         ca.get("/api/attempts/export.csv", **HTTPS)))


def t_delete():
    wrong = ca.delete("/api/account", json={"password": "nope"}, headers={"X-CSRF-Token": tok_a}, **HTTPS)
    r = ca.delete("/api/account", json={"password": "Str0ng!Pass#1"}, headers={"X-CSRF-Token": tok_a}, **HTTPS)
    con = sqlite3.connect(DB)
    left = {t: con.execute(f"SELECT COUNT(*) FROM {t} WHERE {k}").fetchone()[0] for t, k in [
        ("users", "email='ayesha.t3@example.com'"),
        ("quiz_attempts", "user_id NOT IN (SELECT user_id FROM users)"),
        ("item_responses", "quiz_attempt_id NOT IN (SELECT quiz_attempt_id FROM quiz_attempts)"),
        ("sessions", "user_id NOT IN (SELECT user_id FROM users)"),
        ("quiz_runs", "user_id NOT IN (SELECT user_id FROM users)")]}
    con.close()
    return (f"wrong pw {wrong.status_code}; delete {r.status_code}; leftover rows {left}",
            wrong.status_code == 401 and r.status_code == 200 and sum(left.values()) == 0)


case("TC-27", "FR9", "Delete account removes all associated data",
     "DELETE /api/account (wrong pw first, then correct)", "401 then 200; zero rows left in any table", t_delete)

# ---------------- FR10 HTTPS ----------------
case("TC-28", "FR10", "Plain-HTTP API call refused", "POST /api/auth/login over http://",
     "400 https_required",
     lambda: (lambda r: (str(r.status_code), r.status_code == 400))(
         flask_app.test_client().post("/api/auth/login", json={}, base_url="http://localhost")))

case("TC-29", "FR10", "Plain-HTTP page request redirected to HTTPS", "GET http://localhost/api/auth/me",
     "301 to https://",
     lambda: (lambda r: (f"{r.status_code} -> {r.headers.get('Location')}",
                         r.status_code == 301 and r.headers.get("Location", "").startswith("https://")))(
         flask_app.test_client().get("/api/auth/me", base_url="http://localhost")))

case("TC-30", "FR10/NFR", "Security headers present (HSTS, CSP, nosniff, DENY)", "Inspect any HTTPS response",
     "All four headers set",
     lambda: (lambda h: (", ".join(k for k in ("Strict-Transport-Security", "Content-Security-Policy",
                                              "X-Content-Type-Options", "X-Frame-Options") if k in h),
                         all(k in h for k in ("Strict-Transport-Security", "Content-Security-Policy",
                                              "X-Content-Type-Options", "X-Frame-Options"))))(
         client().get("/api/attempts", **HTTPS).headers))

# ---------------- added after peer review ----------------
def t_pron_tamper():
    c = client()
    reg(c, "pron.t3@example.com")
    tk = csrf(c)
    body = {"mode": "fixed", "responses": [{"item_id": "A1-001", "selected_option": "B"}],
            "pronunciation": [{"item_id": "A1-001", "recognized_text": "banana", "outcome": "correct", "similarity": 1},
                              {"item_id": "A1-002", "recognized_text": "drink", "outcome": "incorrect"},
                              {"item_id": "B1-001", "recognized_text": "admired"},
                              {"item_id": "A2-001", "recognized_text": ""}]}
    r = c.post("/api/attempts", json=Q(c, body), headers={"X-CSRF-Token": tk}, **HTTPS)
    d = c.get(f"/api/attempts/{r.get_json()['quiz_attempt_id']}", **HTTPS).get_json()
    got = [p["outcome"] for p in d["pronunciation"]]
    return (f"stored outcomes {got}; score {r.get_json()['pronunciation_score']}",
            got == ["incorrect", "correct", "close", "no_speech"] and r.get_json()["pronunciation_score"] == 37.5)


case("TC-31", "FR5/FR22", "Pronunciation outcome graded on server, client label ignored",
     "Send transcript 'banana' for target 'eat' labelled correct; 'drink' labelled incorrect; 'admired'; empty",
     "Stored: incorrect, correct, close, no_speech; score 37.5", t_pron_tamper)


def t_items():
    c = client()
    login(c, "pron.t3@example.com")
    r = c.get("/api/quiz/items?per_level=5", **HTTPS)
    items = r.get_json()["items"]
    leak = [k for it in items for k in it if k in ("answer", "correct_answer", "word", "ipa_us", "audio_us")]
    lv = {L: sum(1 for it in items if it["level"] == L) for L in T.LEVELS}
    anon = client().get("/api/quiz/items", **HTTPS).status_code
    return (f"{r.status_code}; {len(items)} items {lv}; answer/word fields leaked={leak}; no login -> {anon}",
            r.status_code == 200 and len(items) == 30 and not leak and anon == 401)


case("TC-32", "FR12", "Question delivery sends no answers", "GET /api/quiz/items?per_level=5 (and without login)",
     "200; 30 items, 5 per level; no answer/word/IPA/audio fields; 401 without login", t_items)


def t_smtp():
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): sent.append(("connect", host, port))
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): sent.append(("starttls",))
        def login(self, u, p): sent.append(("login", u))
        def send_message(self, m): sent.append(("send", m["To"], m["Subject"], "token=" in m.get_content()))

    real = T.smtplib.SMTP
    T.smtplib.SMTP = FakeSMTP
    T.CFG.update(SMTP_HOST="smtp.example.com", SMTP_USER="apikey", SMTP_PASS="x")
    try:
        r = client().post("/api/auth/password-reset/request", json={"email": "pron.t3@example.com"}, **HTTPS)
    finally:
        T.smtplib.SMTP = real
        T.CFG.update(SMTP_HOST="")
    ok = r.status_code == 202 and ("starttls",) in sent and any(s[0] == "send" and s[1] == "pron.t3@example.com"
                                                                and s[3] for s in sent)
    return (f"{r.status_code}; SMTP calls {sent}", ok)


case("TC-33", "FR8", "Reset e-mail sent through SMTP with STARTTLS", "Configure SMTP_HOST, request reset (SMTP server mocked)",
     "202; connect, STARTTLS, login, message with reset link sent to the user", t_smtp)

# ---------------- added after robustness review ----------------
def t_malformed():
    c = client()
    reg(c, "fuzz.t3@example.com")
    tk = csrf(c)
    h = {"X-CSRF-Token": tk}
    ok = {"item_id": "A1-001", "selected_option": "B"}
    bodies = [{"mode": "fixed", "responses": [{"item_id": ["x"], "selected_option": "A"}]},
              {"mode": "fixed", "responses": ["A1-001"]},
              {"mode": "fixed", "responses": {"a": 1}},
              {"mode": "fixed", "responses": [ok], "pronunciation": ["x"]},
              [1, 2, 3]]
    codes = [c.post("/api/attempts", json=Q(c, b), headers=h, **HTTPS).status_code for b in bodies]
    codes += [client().post("/api/auth/login", json={"email": 123, "password": ["x"]}, **HTTPS).status_code,
              client().post("/api/auth/register", json=[1], **HTTPS).status_code]
    r = c.post("/api/attempts", json=Q(c, {"mode": "fixed", "responses": [ok], "pronunciation":
               [{"item_id": "A1-001", "recognized_text": "eat", "tries": "abc"}]}), headers=h, **HTTPS)
    return (f"codes={codes}; non-int tries -> {r.status_code}",
            all(x in (401, 422) for x in codes) and r.status_code == 201)


case("TC-34", "FR2/FR5/NFR", "Malformed JSON types never cause HTTP 500", "Send lists/strings/ints where objects or strings expected",
     "422 or 401 for every case; no 500", t_malformed)


def t_dupe():
    c = client()
    login(c, "fuzz.t3@example.com")
    ok = {"item_id": "A1-001", "selected_option": "B"}
    r = c.post("/api/attempts", json=Q(c, {"mode": "fixed", "responses": [ok] * 50}), headers={"X-CSRF-Token": csrf(c)}, **HTTPS)
    return (str(r.status_code), r.status_code == 422)


case("TC-35", "FR5/FR16", "Repeating one correct item to inflate the score is rejected", "POST attempt with the same item_id 50 times",
     "422 Duplicate item_id", t_dupe)


def t_big():
    c = client()
    login(c, "fuzz.t3@example.com")
    r = c.post("/api/attempts", data='{"x":"' + "a" * 400000 + '"}', content_type="application/json",
               headers={"X-CSRF-Token": csrf(c)}, **HTTPS)
    return (str(r.status_code), r.status_code == 413)


case("TC-36", "NFR", "Oversized request body rejected", "POST 400 KB JSON body", "413", t_big)


def t_started():
    c = client()
    login(c, "fuzz.t3@example.com")
    tk = csrf(c)
    ok = {"item_id": "A1-001", "selected_option": "B"}
    out = []
    for v in ["<script>alert(1)</script>", "2999-01-01 00:00:00"]:
        r = c.post("/api/attempts", json=Q(c, {"mode": "fixed", "responses": [ok], "started_at": v}),
                   headers={"X-CSRF-Token": tk}, **HTTPS)
        d = c.get(f"/api/attempts/{r.get_json()['quiz_attempt_id']}", **HTTPS).get_json()
        out.append(d["started_at"])
    return (f"stored {out}", all("<" not in x and x < "2100" for x in out))


case("TC-37", "NFR", "Client start time sanitised (no script text, not in the future)", "Send started_at='<script>..' and a year-2999 date",
     "Stored value is a valid, non-future timestamp", t_started)


def t_reset_unlock():
    c = client()
    reg(c, "unlock.t3@example.com")
    for _ in range(5):
        login(client(), "unlock.t3@example.com", "Wrong!Pass#00")
    T.OUTBOX.clear()
    client().post("/api/auth/password-reset/request", json={"email": "unlock.t3@example.com"}, **HTTPS)
    client().post("/api/auth/password-reset/confirm", json={"token": last_token(), "new_password": "N3w!Secure#Pw9"}, **HTTPS)
    r = login(client(), "unlock.t3@example.com", "N3w!Secure#Pw9")
    return (f"login after reset -> {r.status_code}", r.status_code == 200)


case("TC-38", "FR6/FR8", "Completed password reset lifts the failed-login lockout", "Lock account, reset password, log in",
     "200 (user is not stuck locked out after proving e-mail ownership)", t_reset_unlock)


def t_idem():
    c = client()
    reg(c, "retry.t3@example.com")
    tk = csrf(c)
    body = Q(c, {"mode": "fixed", "client_request_id": "req-0001-abcdef", "responses": [{"item_id": "A1-001", "selected_option": "B"}]})
    r1 = c.post("/api/attempts", json=body, headers={"X-CSRF-Token": tk}, **HTTPS)
    r2 = c.post("/api/attempts", json=body, headers={"X-CSRF-Token": tk}, **HTTPS)
    n = len(c.get("/api/attempts", **HTTPS).get_json()["attempts"])
    bad = c.post("/api/attempts", json={**body, "client_request_id": "x y"}, headers={"X-CSRF-Token": tk}, **HTTPS).status_code
    same = r1.get_json()["quiz_attempt_id"] == r2.get_json()["quiz_attempt_id"] and r2.get_json()["correct"] == 1
    return (f"first {r1.status_code}, retry {r2.status_code}, same id={same}, saved rows={n}, bad id -> {bad}",
            r1.status_code == 201 and r2.status_code == 200 and same and n == 1 and bad == 422)


case("TC-39", "NFR", "Retrying a save after a network loss does not create a duplicate attempt",
     "POST the same attempt twice with the same client_request_id", "201 then 200 with the same attempt id; one history row", t_idem)

def t_review():
    c = client()
    reg(c, "review.t3@example.com")
    tk = csrf(c)
    body = {"mode": "fixed", "responses": [{"item_id": "A1-001", "selected_option": "B"},
                                          {"item_id": "A2-001", "selected_option": "D"},
                                          {"item_id": "B1-001", "selected_option": None}],
            "pronunciation": [{"item_id": "A1-001", "recognized_text": "eats"}]}
    r = c.post("/api/attempts", json=Q(c, body), headers={"X-CSRF-Token": tk}, **HTTPS).get_json()
    d = c.get(f"/api/attempts/{r['quiz_attempt_id']}", **HTTPS).get_json()
    m = {x["item_id"]: x for x in r["missed_items"]}
    ok = (set(m) == {"A2-001", "B1-001"} and m["A2-001"]["correct_option"] == "A" and m["A2-001"]["correct_answer"]
          and m["B1-001"]["your_answer"] is None and r["per_level"]["A1"] == {"total": 1, "correct": 1, "dont_know": 0} and r["per_level"]["B1"]["dont_know"] == 1
          and d["missed_items"] == r["missed_items"] and d["per_level"] == r["per_level"]
          and r["pronunciation"][0]["word"] == "eat" and r["pronunciation"][0]["outcome"] == "incorrect")  # Teams 4/5 rule: 3-letter words need an exact match
    anon = client().get(f"/api/attempts/{r['quiz_attempt_id']}", **HTTPS).status_code
    return (f"missed={sorted(m)}; correct answers shown; pron word='{r['pronunciation'][0]['word']}' outcome={r['pronunciation'][0]['outcome']}; same in detail; anon={anon}",
            ok and anon == 401)


case("TC-40", "FR26/FR24", "Results include missed words with correct answers, per-level accuracy and pronunciation words",
     "Save an attempt with 1 correct, 1 wrong, 1 'I don't know' and one near-miss spoken word; read the response and the detail",
     "missed_items list correct option and text; per_level counts; pronunciation lists word, heard text, outcome; login required", t_review)

def t_csp_audio():
    h = client().get("/api/attempts", **HTTPS).headers["Content-Security-Policy"]
    pol = dict((p.strip().split(" ", 1) + [""])[:2] for p in h.split(";") if p.strip())
    ok = ("https://translate.google.com" in pol.get("media-src", "") and pol.get("script-src") == "'self'"
          and "unsafe-inline" not in pol.get("default-src", "") and "fonts.googleapis.com" in pol.get("style-src", ""))
    return (h, ok)


case("TC-41", "FR17/NFR", "CSP lets audio, the pages' styles and fonts load but still blocks inline scripts",
     "Read the Content-Security-Policy header",
     "media-src allows the audio host; script-src is 'self' only (no inline scripts); styles may use the pages' CSS and Google Fonts", t_csp_audio)

# ---------------- anti-cheating: only issued questions, once ----------------
def t_issued():
    c = client()
    reg(c, "issued.t3@example.com")
    tk = csrf(c)
    h = {"X-CSRF-Token": tk}
    q = c.get("/api/quiz/items?per_level=1", **HTTPS).get_json()
    token, items = q["quiz_token"], [it["item_id"] for it in q["items"]]
    known = next(i for i in ITEMS if i not in items)   # answer known from an earlier result screen
    reuse = c.post("/api/attempts", json={"mode": "fixed", "quiz_token": token,
                   "responses": [{"item_id": known, "selected_option": ANS[known]}]}, headers=h, **HTTPS)
    no_tok = c.post("/api/attempts", json={"mode": "fixed", "responses": [{"item_id": items[0], "selected_option": "A"}]},
                    headers=h, **HTTPS)
    other = client()
    reg(other, "other.t3@example.com")
    stolen = other.post("/api/attempts", json={"mode": "fixed", "quiz_token": token,
                        "responses": [{"item_id": items[0], "selected_option": "A"}]},
                        headers={"X-CSRF-Token": csrf(other)}, **HTTPS)
    pw = c.get(f"/api/pronunciation/items?per_level=1&quiz_token={token}", **HTTPS).get_json()["items"][0]["item_id"]
    good = c.post("/api/attempts", json={"mode": "fixed", "quiz_token": token,
                  "responses": [{"item_id": i, "selected_option": "A"} for i in items],
                  "pronunciation": [{"item_id": pw, "recognized_text": "x"}]}, headers=h, **HTTPS)
    return (f"earlier-seen item {reuse.status_code}; no quiz_token {no_tok.status_code}; other user's token "
            f"{stolen.status_code}; issued items {good.status_code}",
            reuse.status_code == 422 and no_tok.status_code == 422 and stolen.status_code == 422 and good.status_code == 201)


case("TC-42", "FR5/FR16", "Only questions the server issued for this quiz are accepted",
     "Get a quiz; submit an item answered on an earlier result screen; submit without quiz_token; "
     "submit with another user's token; then submit the issued items",
     "422, 422, 422, then 201", t_issued)


def t_once():
    c = client()
    login(c, "issued.t3@example.com")
    h = {"X-CSRF-Token": csrf(c)}
    q = c.get("/api/quiz/items?per_level=1", **HTTPS).get_json()
    body = {"mode": "fixed", "quiz_token": q["quiz_token"],
            "responses": [{"item_id": it["item_id"], "selected_option": "B"} for it in q["items"]]}
    first = c.post("/api/attempts", json=body, headers=h, **HTTPS).status_code
    again = c.post("/api/attempts", json=body, headers=h, **HTTPS).status_code
    pron = c.get(f"/api/pronunciation/items?quiz_token={q['quiz_token']}", **HTTPS).status_code
    return (f"first {first}; same quiz again {again}; words for used quiz {pron}",
            first == 201 and again == 422 and pron == 422)


case("TC-43", "FR5/FR16", "A quiz can be submitted only once", "Submit an issued quiz twice; ask for words for the used quiz",
     "201, then 422, and 422", t_once)

# ---------------- integration with the Team 1/2 front end ----------------
def t_frontend():
    fe = tempfile.mkdtemp()
    os.makedirs(os.path.join(fe, "css")); os.makedirs(os.path.join(fe, "data"))
    for name, text in [("index.html", "<h1>home</h1>"), ("login.html", "<h1>login</h1>"),
                       ("css/styles.css", "body{}"), ("data/A1.json", '[{"answer":1}]')]:
        open(os.path.join(fe, name), "w").write(text)
    old = T.CFG["FRONTEND_DIR"]
    T.CFG["FRONTEND_DIR"] = fe
    try:
        c = client()
        codes = {u: c.get(u, **HTTPS).status_code for u in
                 ["/", "/login.html", "/css/styles.css", "/data/A1.json", "/app.py", "/../app.py", "/api/nothing"]}
        same_cookie = reg(c, "fe.t3@example.com").status_code == 201 and c.get("/api/auth/me", **HTTPS).status_code == 200
    finally:
        T.CFG["FRONTEND_DIR"] = old
    ok = (codes["/"] == codes["/login.html"] == codes["/css/styles.css"] == 200
          and codes["/data/A1.json"] == codes["/app.py"] == codes["/../app.py"] == codes["/api/nothing"] == 404 and same_cookie)
    return (f"{codes}; login works from the same site={same_cookie}", ok)


case("TC-44", "FR4/NFR", "Front-end pages served by the same server; word-bank JSON (with answers) never served",
     "Put pages, CSS and data/A1.json in the frontend folder; request each, plus /app.py, ../ and an unknown /api path",
     "Pages and CSS 200; data/*.json, code files, ../ and unknown API paths 404; login cookie works", t_frontend)


def t_listen():
    c = client()
    login(c, "fe.t3@example.com")
    bad, with_listen, blanks = [], 0, 0
    for _ in range(4):
        for it in c.get("/api/quiz/items?per_level=15", **HTTPS).get_json()["items"]:
            w = T.WORDBANK[it["item_id"]]["word"].lower()
            visible = re.search(r"\b" + re.escape(w) + r"\b", it["question"].lower()) is not None
            blanks += it["question_type"] == "Sentence-blank"
            if it["listen"]:
                with_listen += 1
            if bool(it["listen"]) != visible or (it["listen"] and it["listen"]["word"].lower() != w):
                bad.append(it["item_id"])
    return (f"Listen data on {with_listen} questions; {blanks} fill-in-the-blank questions checked; wrong={bad[:5]}",
            not bad and with_listen > 0 and blanks > 0)


case("TC-45", "FR5/FR17", "Listen button data only when the word is already printed in the question",
     "Fetch 360 questions; compare each question's listen data with whether the word appears in the question text",
     "Definition questions carry word, IPA and audio; fill-in-the-blank questions carry none", t_listen)


def t_reset_link():
    T.OUTBOX.clear()
    client().post("/api/auth/password-reset/request", json={"email": "fe.t3@example.com"}, **HTTPS)
    body = T.OUTBOX[-1]["body"]
    link = re.search(r"https?://\S+", body).group(0)
    return (link.split("token=")[0] + "token=…", "/reset-password.html?token=" in link)


case("TC-46", "FR8", "Reset e-mail links to the front end's reset page", "Request a reset; read the link in the e-mail",
     "Link opens reset-password.html with the token", t_reset_link)

passed = sum(r["status"] == "Pass" for r in results)
print(f"\n{passed}/{len(results)} passed")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_results.json"), "w") as f:
    json.dump(results, f, indent=1, ensure_ascii=False)
