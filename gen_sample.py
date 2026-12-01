"""Populate a demo DB through the real API, then dump every table to sample_data.json."""
import json, os, random, sqlite3, sys, tempfile
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as T

DB = os.path.join(tempfile.mkdtemp(), "demo.db")
A = T.create_app(DB_PATH=DB, WORDBANK_XLSX="CEFR_Word_Bank_All_Levels.xlsx", FORCE_HTTPS=True)
H = {"base_url": "https://localhost"}
rnd = random.Random(23)
LEVELS = T.LEVELS
import openpyxl
_wb = openpyxl.load_workbook("CEFR_Word_Bank_All_Levels.xlsx", read_only=True)
WORD = {r[0]: r[1] for l in LEVELS for r in _wb[l].iter_rows(min_row=2, values_only=True) if r[0]}
by_level = {l: [k for k, v in T.WORDBANK.items() if v["level"] == l] for l in LEVELS}

# ability = probability of a correct answer at each level
users = [
    ("ayesha.khan@example.com", "Ayes#2026kq", [.95, .95, .9, .8, .55, .35]),
    ("bilal.ahmed@example.com", "Bil@lQuiz77", [.95, .85, .7, .45, .3, .2]),
    ("sana.malik@example.com", "S4na!Words9", [1, .95, .95, .9, .85, .6]),
    ("usman.tariq@example.com", "Usm4n#Learn", [.85, .6, .4, .3, .2, .15]),
    ("hira.javed@example.com", "H1ra$Vocab2", [.95, .9, .85, .65, .45, .3]),
    ("teacher.demo@example.com", "T3ach!Demo#", [1, 1, .95, .95, .9, .8]),
]
plan = {0: 2, 1: 2, 2: 1, 3: 2, 4: 2, 5: 1}  # attempts per user
base = datetime(2026, 11, 2, 10, 0)
backdate = []
for ui, (email, pw, ab) in enumerate(users):
    c = A.test_client()
    c.post("/api/auth/register", json={"email": email, "password": pw, "privacy_ack": True}, **H)
    tok = c.get("/api/auth/me", **H).get_json()["csrf_token"]
    for k in range(plan[ui]):
        ab2 = [min(1, a + 0.08 * k) for a in ab]  # small improvement on the 2nd attempt
        resp, pron = [], []
        q = c.get("/api/quiz/items?per_level=3", **H).get_json()          # the server issues the questions
        pw = c.get(f"/api/pronunciation/items?per_level=1&quiz_token={q['quiz_token']}", **H).get_json()
        q_by = {L: [it["item_id"] for it in q["items"] if it["level"] == L] for L in LEVELS}
        p_by = {it["level"]: it["item_id"] for it in pw["items"]}
        for li, lvl in enumerate(LEVELS):
            for item in q_by[lvl]:
                ans = T.WORDBANK[item]["answer"]
                r = rnd.random()
                if r < ab2[li]:
                    sel = ans
                elif r < ab2[li] + 0.12:
                    sel = None  # "I don't know"
                else:
                    sel = rnd.choice([o for o in "ABCD" if o != ans])
                resp.append({"item_id": item, "selected_option": sel, "response_ms": rnd.randint(3500, 19000)})
            pi = p_by[lvl]
            x = rnd.random()
            outcome = "correct" if x < ab2[li] else ("close" if x < ab2[li] + .2 else "incorrect")
            w = WORD[pi]
            rec = w if outcome == "correct" else ((w[:-1] if len(w) > 4 else w + "s") if outcome == "close"
                                                   else WORD[rnd.choice(by_level[lvl])])
            pron.append({"item_id": pi, "outcome": outcome, "recognized_text": rec, "tries": 1 if outcome == "correct" else rnd.randint(2, 3),
                         "similarity": 1.0 if outcome == "correct" else round(rnd.uniform(.72, .88) if outcome == "close" else rnd.uniform(.2, .6), 2)})
        r = c.post("/api/attempts", json={"mode": "fixed" if k == 0 else "adaptive", "quiz_token": q["quiz_token"], "responses": resp,
                                          "pronunciation": pron}, headers={"X-CSRF-Token": tok}, **H)
        assert r.status_code == 201, r.get_json()
        t = base + timedelta(days=ui + 4 * k, hours=rnd.randint(0, 8), minutes=rnd.randint(0, 59))
        backdate.append((r.get_json()["quiz_attempt_id"], t))
    if ui == 3:  # Usman forgets his password -> lockout
        for _ in range(5):
            A.test_client().post("/api/auth/login", json={"email": email, "password": "usman1234!!"}, **H)
        A.test_client().post("/api/auth/login", json={"email": email, "password": pw}, **H)
    if ui == 1:
        A.test_client().post("/api/auth/login", json={"email": email, "password": "Bilal-typo"}, **H)
        A.test_client().post("/api/auth/login", json={"email": email, "password": pw}, **H)

T.OUTBOX.clear()
A.test_client().post("/api/auth/password-reset/request", json={"email": "hira.javed@example.com"}, **H)
A.test_client().post("/api/auth/password-reset/confirm", json={"token": __import__("re").search(r"token=([A-Za-z0-9_-]+)", T.OUTBOX[-1]["body"]).group(1), "new_password": "H1ra$NewPw#3"}, **H)
A.test_client().post("/api/auth/password-reset/request", json={"email": "teacher.demo@example.com"}, **H)
# resolve plaintext of pronunciation recognized text for display
con = sqlite3.connect(DB)
for aid, t in backdate:
    st = (t - timedelta(minutes=rnd.randint(11, 16))).strftime("%Y-%m-%d %H:%M:%S")
    con.execute("UPDATE quiz_attempts SET started_at=?, completed_at=? WHERE quiz_attempt_id=?",
                (st, t.strftime("%Y-%m-%d %H:%M:%S"), aid))
con.commit()
# align account/session/log timestamps with the backdated attempts
for uid in range(1, 7):
    first, last = con.execute("SELECT MIN(started_at), MAX(completed_at) FROM quiz_attempts WHERE user_id=?", (uid,)).fetchone()
    f = datetime.strptime(first, "%Y-%m-%d %H:%M:%S") - timedelta(minutes=6)
    l = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
    con.execute("UPDATE users SET created_at=?, privacy_ack_at=?, last_login_at=? WHERE user_id=?",
                (f.strftime("%Y-%m-%d %H:%M:%S"), f.strftime("%Y-%m-%d %H:%M:%S"),
                 (l - timedelta(minutes=17)).strftime("%Y-%m-%d %H:%M:%S"), uid))
    s0 = l - timedelta(minutes=17)
    con.execute("UPDATE sessions SET created_at=?, last_seen_at=?, expires_at=? WHERE user_id=?",
                (s0.strftime("%Y-%m-%d %H:%M:%S"), l.strftime("%Y-%m-%d %H:%M:%S"),
                 (s0 + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S"), uid))
# keep only each user's latest session (older ones would have been purged on expiry)
con.execute("DELETE FROM sessions WHERE session_id NOT IN (SELECT MAX(session_id) FROM sessions GROUP BY user_id)")
ids = [r[0] for r in con.execute("SELECT attempt_id FROM login_attempts ORDER BY attempt_id")]
bl = datetime.strptime(con.execute("SELECT last_login_at FROM users WHERE user_id=2").fetchone()[0], "%Y-%m-%d %H:%M:%S")
times = [(bl - timedelta(seconds=29)).strftime("%Y-%m-%d %H:%M:%S"), bl.strftime("%Y-%m-%d %H:%M:%S"),  # Bilal: typo then success
         "2026-11-10 21:05:03", "2026-11-10 21:05:31", "2026-11-10 21:06:02", "2026-11-10 21:06:40", "2026-11-10 21:07:15"]
for i, t in zip(ids, times):
    con.execute("UPDATE login_attempts SET attempted_at=? WHERE attempt_id=?", (t, i))
con.execute("UPDATE password_reset_tokens SET created_at='2026-11-10 20:14:05', expires_at='2026-11-10 20:44:05', used_at='2026-11-10 20:17:52' WHERE used_at IS NOT NULL")
con.execute("UPDATE password_reset_tokens SET created_at='2026-11-11 09:10:30', expires_at='2026-11-11 09:40:30' WHERE used_at IS NULL")
con.commit()
con.row_factory = sqlite3.Row
out = {}
for tbl in ["users", "sessions", "password_reset_tokens", "login_attempts", "quiz_attempts",
            "item_responses", "pronunciation_responses"]:
    out[tbl] = [dict(r) for r in con.execute(f"SELECT * FROM {tbl}")]
json.dump(out, open("sample_data.json", "w"), indent=1)
print({k: len(v) for k, v in out.items()})
for a in out["quiz_attempts"]:
    print(a)
