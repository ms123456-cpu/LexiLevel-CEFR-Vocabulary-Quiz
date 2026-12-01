# CEFR Vocabulary Quiz – Team 3 backend (FR1–FR10) + Teams 4/5 quiz, scoring, speaking and results (FR11–FR27)

Flask + SQLite backend for the CEFR Vocabulary Quiz: registration, login, logout, server-side sessions,
rate limiting, password reset, per-user results, history, CSV export, account deletion, HTTPS enforcement.

## Verify in 2 minutes (word bank is included in this ZIP)
```
pip install -r requirements.txt
python test_team3.py          # 46 functional + security tests -> prints 46/46 passed, writes test_results.json
python app.py                 # dev server: open http://127.0.0.1:5000/ (front-end pages + API, HTTPS check off in dev)
```
`test_output.txt` is the log of the last run. Needs Python 3.10 or newer.

## Front end (Team 2 design, Team 3 pages connected)
The `frontend` folder holds Team 2's LexiLevel pages. The backend serves them at the same address as the API,
which the login cookie needs. Open http://127.0.0.1:5000/ after `python app.py`.
- Done by Team 3 (separate files in `frontend/js`, Team 2's CSS and common.js unchanged): register, privacy notice,
  login, password reset (both steps), log out, dashboard, history with CSV download and account deletion,
  and a login check on the quiz, speaking and results pages.
- Done by Teams 4/5 (see the section below): quiz, speaking and results pages.
- Password reset in development: the e-mail is printed in the server window (SMTP_HOST not set); copy the link into the browser.
- Do **not** copy Team 2's `data/*.json` into `frontend`: they contain the answers (the server refuses to serve `data/` anyway).
- Keep scripts in .js files (no inline `<script>` or `onclick=`); insert server text with `textContent` or `App.esc()`.

## Teams 4/5: quiz, scoring, speaking test and results (FR11–FR27)
Full method description: **SCORING.md** (scoring rule, CEFR mapping, worked examples, adaptive procedure, pronunciation method and limits).

**Pages and scripts (all in `frontend/`)**
- `quiz.html` + `js/quiz.js` – start screen (FR11), fixed or adaptive mode, one question at a time with progress bar, "I don't know", keyboard keys, Listen / Slow / IPA / US-UK accent (FR14, FR17, FR18)
- `js/quiz-engine.js` – fixed sampling (6 per level) and the adaptive rule: start B1, 2 right = up, 2 wrong = down, stop at 30 or when stable (FR12, FR13)
- `speaking.html` + `js/speaking.js` – microphone explanation and permission, recording indicator with level meter, silence / noise / timeout handling, instant feedback, 2 retries per word, skip route (FR19–FR23)
- `js/pronunciation.js` – instant pronunciation check; the server grades again with the same rule
- `js/audio.js` – Listen / slow play with a speech-synthesis fallback
- `results.html` + `js/results.js` + `js/suggestions.js` – level, vocabulary and pronunciation scores (separate), per-level bars, missed words with answers, pronunciation per word and level, recommendation, print button (FR24–FR27)
- `css/quiz-extra.css` – extra styles (Team 2's `styles.css` is untouched)

**Backend changes**
- `scoring.py` (new) – weighted score with guessing correction and the CEFR mapping; `estimate_level()` in `app.py` now calls it (FR15, FR16)
- `POST /api/quiz/answer` (new) – adaptive mode: locks one answer and returns only right/wrong
- `grade_pronunciation()` – close = 80% similarity, 3-letter words need an exact match, homophones count as correct
- `/api/quiz/items` refuses to start when a level has fewer than 15 items (FR12)
- `/api/attempts` and `/api/attempts/<id>` also return a `scoring` block (score, maximum, per-level accuracy, validity note)
- `js/api.js` – `Api.quiz.start(perLevel, mode)` now remembers the mode
- `test_team3.py` – TC-40 updated for the new pronunciation rule

**Run the tests**
```
python test_team3.py              # 46 tests, Team 3 backend
python test_team45.py             # 27 tests, quiz / scoring / pronunciation on the server
python test_scoring.py            # 21 tests, scoring rule
node test_frontend_logic.js       # 27 tests, quiz engine, pronunciation, suggestions (needs Node.js)
node browser_test/e2e_team45.js   # 26 browser checks with a fake microphone (needs Playwright, server running on an empty database)
```

## Optional browser test (needs Node.js)
`browser_test/e2e_browser_test.js` drives Chrome through every Team 3 page (17 checks). Setup and run steps are at the top of the file.

## Endpoints for the other teams (full detail: Team3_API_Handover.docx)
- `GET /api/quiz/items?per_level=5` – starts a quiz: returns a `quiz_token` and the questions + options, no answers.
  Each question has `listen` (word, IPA, audio) only when the word is printed in the question; `null` for fill-in-the-blank.
- `GET /api/pronunciation/items?per_level=2&quiz_token=...` – word, IPA, audio for the spoken test of that quiz
- `POST /api/attempts` – send `quiz_token`, chosen options and speech transcripts; the server grades both and returns
  level, per-level counts, missed words with correct answers and per-word pronunciation results.
  Only questions issued for that quiz are accepted, and each quiz can be submitted once (anti-cheating).
  Send `client_request_id` so a retry after a network loss does not create a duplicate.

## Files
- `app.py` – the backend (all endpoints listed in sheet T3_API)
- `test_team3.py` – automated test suite (results in sheet T3_Test_Log)
- `CEFR_Word_Bank_All_Levels.xlsx` – word bank read by the backend (must stay next to app.py)
- `requirements.txt`, `test_output.txt`, `test_results.json`
- `gen_sample.py` – creates demo users and attempts by calling the real API
- `browser_test/e2e_browser_test.js` – optional browser test of the Team 3 pages
- `frontend/` – Team 2 pages plus Team 3 scripts (`js/api.js`, `login.js`, `register.js`, `reset-password.js`, `dashboard.js`, `history.js`, `attempts-view.js`, `guard.js`) and `privacy.html`
- `scoring.py`, `SCORING.md`, `test_scoring.py`, `test_team45.py`, `test_frontend_logic.js` – Teams 4/5 (see above)
- `check_myself.py` – 10 hands-on checks (register, hashing, no answers sent, three cheating attempts, privacy, lockout, logout)

## For Teams 4 & 5
Replace `estimate_level()` (FR15) and, if you want, tune `PRON_CORRECT_SIM` / `PRON_CLOSE_SIM` in `CFG`.
`POST /api/attempts` already grades answers and transcripts on the server and stores everything atomically.

## Security note for the front end (XSS)
The API returns JSON only and never HTML. The front end must insert user-supplied text (emails, recognised speech)
with `textContent`, never `innerHTML`, and keep scripts in .js files (the Content-Security-Policy blocks inline scripts).

## Deployment
Status: **not deployed yet**; the course demo runs locally. Planned hosting:
- A Linux web service (for example Render or Railway) running `gunicorn` behind the platform's HTTPS:
  `pip install gunicorn`, then `FORCE_HTTPS=1 TRUSTED_PROXY=1 gunicorn -w 2 "app:create_app()"`
- Environment variables: `FORCE_HTTPS=1`, `TRUSTED_PROXY=1`, `DB_PATH` (on a persistent disk), `APP_BASE_URL`
  (e.g. https://cefr-quiz.onrender.com), and for reset e-mails `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASS`,
  `MAIL_FROM` (Gmail app password, SendGrid, Brevo or Mailgun). If `SMTP_HOST` is empty, mails stay in a dev outbox.
- The database is a SQLite file, which is enough for the class. A larger deployment could move to PostgreSQL, which
  would need the database calls in app.py changed.

## Run notes
- Dev server (`python app.py`) uses plain HTTP. Chrome/Firefox accept the `__Host-` Secure cookie on `localhost`/`127.0.0.1`;
  Safari does not, so test login with Chrome.
- Behind a reverse proxy set `TRUSTED_PROXY=1` so the IP-based login limit sees the real client IP, not the proxy.

---

## Credits

This project was built by several teams of the Software Engineering course at Kinnaird College for Women.

| Team | Contribution |
|---|---|
| Team 1 | Vocabulary word bank: the CEFR word list (`CEFR_Word_Bank_All_Levels.xlsx`) used for the quiz questions |
| Team 2 | Front-end design: the LexiLevel pages, styles and layout |
| Team 3 | Backend (registration, login, sessions, password reset, history, security) and the connected pages (register, login, dashboard, history) |
| Teams 4 and 5 | Quiz engine, scoring and level mapping, speaking test, results page |