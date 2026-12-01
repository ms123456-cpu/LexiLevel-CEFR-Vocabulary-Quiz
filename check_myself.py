"""Hands-on check of the Team 3 backend. Run from the 1_Code_and_Tests folder:  python check_myself.py
Uses a throw-away database (check_demo.db), so it never touches real data."""
import os
import sqlite3
import app as T

if os.path.exists("check_demo.db"):
    os.remove("check_demo.db")
api = T.create_app(DB_PATH="check_demo.db", FORCE_HTTPS=True)
H = {"base_url": "https://localhost"}


def show(step, ok, detail):
    print(f"[{'OK ' if ok else 'BAD'}] {step:<55} {detail}")


# 1. Register and log in
c = api.test_client()
r = c.post("/api/auth/register", json={"email": "student@example.com", "password": "Quiz!Pass#2026", "privacy_ack": True}, **H)
show("1. Register a new account", r.status_code == 201, f"HTTP {r.status_code}")
csrf = r.get_json()["csrf_token"]
h = {"X-CSRF-Token": csrf}

# 2. Password stored only as a hash
pw = sqlite3.connect("check_demo.db").execute("SELECT password_hash FROM users").fetchone()[0]
show("2. Password saved as Argon2id hash, not plain text", pw.startswith("$argon2id$"), pw[:30] + "...")

# 3. Start a quiz: questions arrive WITHOUT answers
q = c.get("/api/quiz/items?per_level=1", **H).get_json()
token, items = q["quiz_token"], q["items"]
leak = [k for it in items for k in it if k in ("answer", "correct_answer", "word")]
show("3. Start quiz: questions have no answers", not leak, f"{len(items)} questions, quiz_token received")
print("     example question:", items[0]["question"], items[0]["options"])

# 4. Submit the quiz (choose A for everything); the server marks it
body = {"mode": "fixed", "quiz_token": token, "responses": [{"item_id": it["item_id"], "selected_option": "A"} for it in items]}
r = c.post("/api/attempts", json=body, headers=h, **H)
res = r.get_json()
show("4. Submit quiz; server marks the answers", r.status_code == 201, f"HTTP {r.status_code}, score {res['correct']}/{res['total']}, level {res['cefr_estimate']}")

# 5. CHEAT 1: submit the same quiz again
r = c.post("/api/attempts", json=body, headers=h, **H)
show("5. Cheat: submit the same quiz twice", r.status_code == 422, f"HTTP {r.status_code}: {r.get_json()['error']['message']}")

# 6. CHEAT 2: copy answers from the result screen into a new quiz
missed = res["missed_items"]
if missed:
    known = [{"item_id": m["item_id"], "selected_option": m["correct_option"]} for m in missed]
    new = c.get("/api/quiz/items?per_level=1", **H).get_json()
    r = c.post("/api/attempts", json={"mode": "fixed", "quiz_token": new["quiz_token"], "responses": known}, headers=h, **H)
    show("6. Cheat: reuse correct answers from the result screen", r.status_code == 422,
         f"HTTP {r.status_code}: {r.get_json()['error']['message']}")
else:
    print("     (step 6 skipped: every answer was right by luck - run the script again)")

# 7. CHEAT 3: send a made-up score
new = c.get("/api/quiz/items?per_level=1", **H).get_json()
fake = {"mode": "fixed", "quiz_token": new["quiz_token"], "correct_items": 999, "cefr_estimate": "C2",
        "responses": [{"item_id": it["item_id"], "selected_option": "A"} for it in new["items"]]}
r = c.post("/api/attempts", json=fake, headers=h, **H).get_json()
show("7. Cheat: send a fake score (999, C2)", r["correct"] != 999, f"server ignored it, real score {r['correct']}/{r['total']}")

# 8. Another user cannot see this user's results
c2 = api.test_client()
c2.post("/api/auth/register", json={"email": "other@example.com", "password": "Second!Pass#77", "privacy_ack": True}, **H)
r = c2.get(f"/api/attempts/{res['quiz_attempt_id']}", **H)
show("8. Another user opens this user's result", r.status_code == 404, f"HTTP {r.status_code} (not found)")

# 9. Lockout after 5 wrong passwords
codes = [api.test_client().post("/api/auth/login", json={"email": "other@example.com", "password": "wrong-Pass#1"}, **H).status_code
         for _ in range(5)]
r = api.test_client().post("/api/auth/login", json={"email": "other@example.com", "password": "Second!Pass#77"}, **H)
show("9. 5 wrong passwords, then the right one", r.status_code == 429, f"wrong: {codes}, right one: HTTP {r.status_code} (locked)")

# 10. Logout really ends the session
r = c.post("/api/auth/logout", headers=h, **H).status_code
after = c.get("/api/attempts", **H).status_code
show("10. Log out, then try to read history", r == 200 and after == 401, f"logout {r}, history afterwards {after}")
