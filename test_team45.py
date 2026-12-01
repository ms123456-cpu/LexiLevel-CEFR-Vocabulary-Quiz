"""Integration tests for the Team 4/5 parts of the backend (FR12-FR16, FR22, FR25-FR27).
Run: python test_team45.py   (needs Node.js only for the browser/server parity check, which is skipped without it)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as T

DB = os.path.join(tempfile.mkdtemp(), "t45.db")
app = T.create_app(DB_PATH=DB, WORDBANK_XLSX=os.environ.get("WORDBANK_XLSX", "CEFR_Word_Bank_All_Levels.xlsx"), FORCE_HTTPS=True)
app.testing = True
H = {"base_url": "https://localhost"}
passed = failed = 0


def check(name, cond, info=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}  {info}")


def new_user(email):
    c = app.test_client()
    r = c.post("/api/auth/register", json={"email": email, "password": "Str0ng!Pass#1", "privacy_ack": True}, **H)
    assert r.status_code == 201, r.get_json()
    return c, {"X-CSRF-Token": r.get_json()["csrf_token"]}


def answer_for(item, right):
    """Option letter that is right (or wrong) for an issued question - test side only, the browser never sees it."""
    ans = T.WORDBANK[item["item_id"]]["answer"]
    return ans if right else next(x for x in "ABCD" if x != ans)


# ---------------- FR12: server delivers questions, validates the word bank ----------------
c, h = new_user("a@t45.example.com")
r = c.get("/api/quiz/items?per_level=6", **H).get_json()
check("T01 36 questions issued for per_level=6", r["count"] == 36 and len(r["items"]) == 36)
check("T02 questions carry no answer field (only id, level, type, question, options, listen)",
      all(set(i) == {"item_id", "level", "question_type", "question", "options", "listen"} for i in r["items"]))
check("T03 the questions cover every level evenly",
      all(sum(1 for i in r["items"] if i["level"] == l) == 6 for l in T.LEVELS))
check("T04 word bank report: every level >= 15 items", all(n >= 15 for n in T.wordbank_report().values()), T.wordbank_report())
T.CFG["MIN_ITEMS_PER_LEVEL"] = 100000
r2 = c.get("/api/quiz/items?per_level=6", **H)
T.CFG["MIN_ITEMS_PER_LEVEL"] = 15
check("T05 a level with too few items stops the quiz with a clear error", r2.status_code == 500 and r2.get_json()["error"]["code"] == "wordbank_short")
check("T06 anonymous user cannot start a quiz or lock answers",
      app.test_client().get("/api/quiz/items", **H).status_code == 401
      and app.test_client().post("/api/quiz/answer", json={}, **H).status_code == 401)

# ---------------- FR15/FR16: server-side scoring, fixed mode ----------------
tok, items = r["quiz_token"], r["items"]
# a "medium" learner: all of A1-B1 right, half of B2, nothing above
plan = {"A1": 6, "A2": 6, "B1": 6, "B2": 3, "C1": 0, "C2": 0}
seen = {l: 0 for l in T.LEVELS}
resp = []
for it in items:
    right = seen[it["level"]] < plan[it["level"]]
    seen[it["level"]] += 1
    resp.append({"item_id": it["item_id"], "selected_option": answer_for(it, right), "response_ms": 1500})
s = c.post("/api/attempts", json={"mode": "fixed", "quiz_token": tok, "responses": resp, "pronunciation": []}, headers=h, **H)
d = s.get_json()
check("T07 attempt saved (201)", s.status_code == 201, d)
check("T08 estimate computed on the server: 21 correct -> B1 (B2 is only 50% raw = 33% corrected)",
      d["correct"] == 21 and d["cefr_estimate"] == "B1", (d["correct"], d["cefr_estimate"]))
sc = d["scoring"]
check("T09 weighted, guessing-corrected score is returned",
      sc["adjusted_score"] == round(6 * 1 + 6 * 2 + 6 * 3 + 4 * (3 - 3 / 3), 2) and sc["max_score"] == 126, sc)
check("T10 per-level corrected accuracy and a validity note are returned",
      sc["level_accuracy"]["B2"] == 33 and sc["level_accuracy"]["C1"] == 0 and "approximate" in sc["validity_note"], sc)
check("T11 no speaking test -> pronunciation_score is null (separate from the level, FR25)", d["pronunciation_score"] is None)
check("T12 missed words come with the correct answers (FR26)",
      len(d["missed_items"]) == 15 and all(m["correct_answer"] for m in d["missed_items"]))
det = c.get(f"/api/attempts/{d['quiz_attempt_id']}", **H).get_json()
check("T13 saved attempt (history, FR27) returns the same scoring", det["scoring"] == sc and det["cefr_estimate"] == "B1" and det["mode"] == "fixed")
tamper = c.get("/api/quiz/items?per_level=6", **H).get_json()
fake = [{"item_id": i["item_id"], "selected_option": "A", "is_correct": 1, "response_ms": 1} for i in tamper["items"]]
t = c.post("/api/attempts", json={"mode": "fixed", "quiz_token": tamper["quiz_token"], "responses": fake, "cefr_estimate": "C2", "correct": 36}, headers=h, **H).get_json()
check("T14 browser cannot claim a score: grading and level come from the server", t["correct"] <= 18 and t["cefr_estimate"] != "C2", t["cefr_estimate"])

# ---------------- FR13 adaptive: answers locked on the server ----------------
c2, h2 = new_user("b@t45.example.com")
r = c2.get("/api/quiz/items?per_level=8", **H).get_json()
tok, items = r["quiz_token"], r["items"]
check("T15 adaptive pool: 48 questions issued (8 per level)", r["count"] == 48)
b1 = [i for i in items if i["level"] == "B1"]
a = c2.post("/api/quiz/answer", json={"quiz_token": tok, "item_id": b1[0]["item_id"], "selected_option": answer_for(b1[0], True)}, headers=h2, **H)
check("T16 /api/quiz/answer says right/wrong only", a.status_code == 200 and a.get_json() == {"item_id": b1[0]["item_id"], "is_correct": True}, a.get_json())
a = c2.post("/api/quiz/answer", json={"quiz_token": tok, "item_id": b1[1]["item_id"], "selected_option": answer_for(b1[1], False)}, headers=h2, **H)
check("T17 a wrong answer is reported as wrong", a.get_json()["is_correct"] is False)
a = c2.post("/api/quiz/answer", json={"quiz_token": tok, "item_id": b1[2]["item_id"], "selected_option": None}, headers=h2, **H)
check("T18 'I don't know' is accepted and counts as not correct", a.status_code == 200 and a.get_json()["is_correct"] is False)
a = c2.post("/api/quiz/answer", json={"quiz_token": tok, "item_id": b1[0]["item_id"], "selected_option": answer_for(b1[0], False)}, headers=h2, **H)
check("T19 the same question cannot be answered twice (409)", a.status_code == 409)
a = c2.post("/api/quiz/answer", json={"quiz_token": tok, "item_id": "A1-001" if "A1-001" not in {i["item_id"] for i in items} else "ZZ-999", "selected_option": "A"}, headers=h2, **H)
check("T20 a question that was not issued for this quiz is refused", a.status_code == 422)
a = c2.post("/api/quiz/answer", json={"quiz_token": "nope", "item_id": b1[3]["item_id"], "selected_option": "A"}, headers=h2, **H)
check("T21 an unknown quiz token is refused", a.status_code == 422)
a = c2.post("/api/quiz/answer", json={"quiz_token": tok, "item_id": b1[3]["item_id"], "selected_option": "Z"}, headers=h2, **H)
check("T22 an invalid option is refused", a.status_code == 422)
# at save time the browser tries to change the locked answers to all-correct: the locked answers win
resp = [{"item_id": b1[0]["item_id"], "selected_option": answer_for(b1[0], True)},
        {"item_id": b1[1]["item_id"], "selected_option": answer_for(b1[1], True)},     # was locked as wrong
        {"item_id": b1[2]["item_id"], "selected_option": answer_for(b1[2], True)}]     # was locked as "I don't know"
s = c2.post("/api/attempts", json={"mode": "adaptive", "quiz_token": tok, "responses": resp}, headers=h2, **H).get_json()
check("T23 locked answers cannot be changed when saving (1 correct, 1 wrong, 1 don't know)",
      s["correct"] == 1 and s["scoring"]["wrong"] == 1 and s["scoring"]["dont_know"] == 1, s["scoring"])

# ---------------- FR22/FR25: pronunciation ----------------
r = c.get("/api/quiz/items?per_level=1", **H).get_json()
words = c.get(f"/api/pronunciation/items?per_level=2&quiz_token={r['quiz_token']}", **H).get_json()["items"]
check("T24 12 words for the spoken test, 2 per level", len(words) == 12 and all(sum(1 for w in words if w["level"] == l) == 2 for l in T.LEVELS))
vocab = [{"item_id": i["item_id"], "selected_option": answer_for(i, False)} for i in r["items"]]   # every answer wrong
pron = [{"item_id": w["item_id"], "recognized_text": w["word"]} for w in words]                    # every word said right
s = c.post("/api/attempts", json={"mode": "fixed", "quiz_token": r["quiz_token"], "responses": vocab, "pronunciation": pron}, headers=h, **H).get_json()
check("T25 pronunciation score is separate: vocabulary 'Below A1' but speaking 100", s["cefr_estimate"] == "Below A1" and s["pronunciation_score"] == 100.0, (s["cefr_estimate"], s["pronunciation_score"]))
check("T26 server rule: exact = correct, >=80% = close, below = incorrect, 3-letter words exact only",
      T.grade_pronunciation("resilient", "resilient")[0] == "correct"
      and T.grade_pronunciation("admire", "admired")[0] == "close"
      and T.grade_pronunciation("ephemeral", "a female")[0] == "incorrect"
      and T.grade_pronunciation("eat", "eats")[0] == "incorrect"
      and T.grade_pronunciation("write", "right")[0] == "correct"
      and T.grade_pronunciation("eat", "")[0] == "no_speech")

# ---------------- browser and server give the same pronunciation grades ----------------
pairs = [["resilient", "resilient"], ["admire", "admired"], ["ephemeral", "a female"], ["eat", "eats"], ["write", "right"],
         ["meticulous", "meticulus"], ["reluctant", "reluctance"], ["borrow", "barrow"], ["achieve", "achieved"], ["eat", ""],
         ["don't", "dont"], ["comfortable", "comfortable"], ["hear", "here"], ["two", "too"], ["cat", "cut"], ["arouse", "a rouse"]]
if shutil.which("node"):
    out = subprocess.run(["node", "test_frontend_logic.js", "parity", json.dumps(pairs)], capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__)))
    js = json.loads(out.stdout)
    py = [T.grade_pronunciation(t, h_) for t, h_ in pairs]
    same = all(j["outcome"] == p[0] and abs(j["similarity"] - p[1]) < 0.011 for j, p in zip(js, py) if p[0] != "no_speech") \
        and all(j["outcome"] == p[0] for j, p in zip(js, py))
    check("T27 browser (pronunciation.js) and server (grade_pronunciation) agree on 16 word pairs", same, list(zip(pairs, js, py)))
else:
    print("SKIP  T27 (Node.js not installed)")

print(f"\n{passed}/{passed + failed} passed")
sys.exit(1 if failed else 0)
