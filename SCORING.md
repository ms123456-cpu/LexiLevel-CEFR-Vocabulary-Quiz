# Scoring, Level-Mapping and Pronunciation-Evaluation Methods

Section 9 of the project (Teams 4 and 5). Code: `scoring.py` (level and score), `app.py` (`grade_pronunciation`,
`/api/quiz/answer`, `/api/attempts`), `frontend/js/quiz-engine.js` (item selection), `frontend/js/pronunciation.js`
(instant feedback).

> **Validity note (shown to the user on the result page).** This is an approximate estimate of vocabulary level,
> give or take one CEFR level. A short multiple-choice test cannot replace an official placement exam.

---

## 1. Vocabulary score (FR15)

Every question has 4 options, so a learner who guesses blindly is right 25% of the time.

| Answer | Points for a question at level L |
|---|---|
| Correct | `+w(L)` |
| Wrong | `-w(L) / 3` |
| "I don't know" (or skipped) | `0` |

Level weights: **A1 = 1, A2 = 2, B1 = 3, B2 = 4, C1 = 5, C2 = 6** points per question.

**Guessing correction.** With 4 options, a blind guesser gets 1 right and 3 wrong out of every 4 questions:
`1 - 3 x (1/3) = 0`, so guessing is worth nothing on average. "I don't know" scores 0 without penalty, so honest
learners are not punished for admitting they do not know.

Per level, the corrected number of right answers is `adjusted = max(0, correct - wrong / 3)`.
The **total score** is `sum( w(L) x adjusted(L) )`, shown with its maximum `sum( w(L) x questions(L) )`.
In fixed mode (6 questions per level) the maximum is 6 x 21 = **126 points**.

## 2. CEFR level mapping (FR15)

For every level that was asked: **corrected accuracy** = `adjusted / questions asked at that level`.

| Rule | Value |
|---|---|
| A level is **passed** when corrected accuracy is at least | **50%** (and at least 2 questions were asked) |
| A lower level with at least 3 questions must stay at or above | **40%** |
| Estimated level | the **highest passed level** for which the lower-level rule holds |
| Nothing passed | `Below A1` |
| Level never asked (adaptive mode) | skipped, neither passed nor failed |

Why these numbers: 50% corrected accuracy is about 63% right answers with the rest wrong, or 50% right with the
rest answered "I don't know". A blind guesser reaches 50% with only 6 questions in about 4% of cases (4 or more
right out of 6), and the 40% rule on the levels below removes most of those lucky cases: a learner who clearly fails
B2 cannot be placed at C1 because of a lucky streak on C1 or C2.

The "plus" idea (for example B1+) is not used: the result is always one of the seven labels so it can be stored,
compared and exported. The per-level percentages on the result page show the finer detail.

### Per-level thresholds in one table

| Level asked | Pass (corrected accuracy) | Floor when a higher level is claimed |
|---|---|---|
| A1, A2, B1, B2, C1, C2 | >= 50% | >= 40% (levels with 3 or more questions) |

## 3. Worked examples (fixed mode, 6 questions per level)

Format `correct / wrong / I don't know`. Corrected accuracy in brackets.

| | A1 | A2 | B1 | B2 | C1 | C2 | Total score | Estimate |
|---|---|---|---|---|---|---|---|---|
| **Weak** | 5/1/0 (78%) | 3/2/1 (39%) | 1/3/2 (0%) | 1/4/1 (0%) | 0/3/3 (0%) | 1/5/0 (0%) | 9.33 / 126 (7%) | **A1** |
| **Medium** | 6/0/0 (100%) | 5/1/0 (78%) | 5/1/0 (78%) | 3/2/1 (39%) | 1/3/2 (0%) | 0/2/4 (0%) | 38.67 / 126 (31%) | **B1** |
| **Strong** | 6/0/0 (100%) | 6/0/0 (100%) | 6/0/0 (100%) | 5/1/0 (78%) | 5/0/1 (83%) | 4/1/1 (61%) | 101.67 / 126 (81%) | **C2** |

Worked arithmetic for the medium learner:
B2 has 3 right, 2 wrong, 1 "don't know": `adjusted = 3 - 2/3 = 2.33`, accuracy `2.33 / 6 = 39%`, below 50%, so B2 is not passed.
B1 `5 - 1/3 = 4.67`, `78%`, passed. A2 78% and A1 100% are above the 40% floor, so the estimate is **B1**.
Total: `1x6 + 2x4.67 + 3x4.67 + 4x2.33 = 38.67`.

## 4. Edge cases

| Case | Result |
|---|---|
| All answers correct | C2, 126 / 126 |
| All answers wrong | Below A1, score 0 (it cannot go below 0 per level) |
| All "I don't know" | Below A1, score 0, no penalty |
| Pure blind guessing (25% right) | about 0 points, Below A1 or A1 |
| One lucky correct answer at a level (1 question) | cannot pass that level (needs at least 2 questions) |
| Lucky streak at C2 but B2 failed | estimate stays at the highest passed level below B2 |
| Adaptive: levels never asked | skipped; A1 and A2 are not "failed" because they were not shown |
| Adaptive: stopped early | allowed after at least 10 questions when the last 5 were all at one level |
| Retry of "save" after network loss | same `client_request_id`, the server returns the first result, no duplicate |

## 5. Question selection (FR12, FR13)

* **Server (FR12).** `/api/quiz/items` refuses to start (error `wordbank_short`) if any level has fewer than 15 items in
  the word bank. Questions are sent **without answers**; the Listen data (word, IPA, audio) is sent only when the word
  is already printed in the question, so a sentence-blank question never gives its answer away.
* **Fixed mode.** 6 random questions per level, no repeats, easiest level first: 36 questions (the brief asks for 30 to 60).
* **Adaptive mode.** The browser receives a pool of 8 questions per level.

```
start at B1
repeat
    show a question from the current level (random, never repeated)
    answer sent to the server  ->  right / wrong
    2 right in a row  -> level + 1   (max C2)
    2 wrong in a row  -> level - 1   (min A1)      "I don't know" counts as wrong for this rule
until 30 questions asked
   or (at least 10 asked AND the last 5 were all at the same level)   = stable result
   or no questions left
```

If a level has no questions left, the nearest level with questions is used.
The final estimate uses the same scoring rule as fixed mode (section 2), computed by the server on all answers.

## 6. Server-side verification (FR16, anti-cheating)

* The browser never receives correct answers. It sends `item_id` and the chosen option (`A` to `D`, or `null`).
* The server grades every answer, applies the scoring rule and stores the estimate. Any score, level or "correct" field
  sent by the browser is ignored (test T14).
* Only questions the server issued for that quiz, each once, are accepted.
* **Adaptive mode needs right/wrong after each answer.** `POST /api/quiz/answer` records the answer first and then
  returns only `is_correct`. The recorded answer is final: when the attempt is saved the server uses the recorded
  answer, so the browser cannot learn the result and then change its answer (test T23). The correct option itself is
  shown only after the attempt is saved.

## 7. Pronunciation evaluation (FR17 to FR23, FR25)

**Method chosen: the browser's Web Speech API (speech-to-text) plus string similarity.** It costs nothing and gives
feedback within about a second. Audio is not stored by LexiLevel.

### How an attempt is graded

1. The recogniser returns up to 5 alternative transcripts. The one closest to the target word is used (fair to accents
   and noise: one good guess is enough to show the word was understood).
2. Both words are lower-cased and reduced to letters a to z.
3. `similarity = 1 - edit_distance / length of the longer word` (Levenshtein distance).

| Outcome | Rule |
|---|---|
| **Correct** | exact match, or a homophone of the target (write / right, hear / here, ...) |
| **Close** | similarity >= 80% (words of 4 or more letters) |
| **Incorrect** | anything else |
| **No speech** | nothing recognised |

* **Short words.** Words of 3 letters or fewer need an exact match: one wrong letter already gives a different word
  (eat / ate), so a percentage would be meaningless.
* **Homophones.** The recogniser cannot tell them apart by sound, so either spelling counts as correct.
* **Noise and silence.** No speech, or a recogniser confidence below 0.2, shows a message and does **not** use up a try.
  After 3 empty attempts the learner is offered "Skip this word".
* **Retries (FR23).** A word can be tried up to 3 times (first try + 2 retries); the best attempt counts. The target word
  can be replayed at any time (Listen, Slow at 0.75x, US or UK accent where available).
* **Per-word score.** correct = 1, close = 0.5, incorrect = 0. The **pronunciation score** is the average x 100.
* **Separate from the level (FR25).** The pronunciation score is stored in its own column and is never used by
  `estimate_level`. The result page shows both and says so.
* **Same rule in two places.** The browser grades for instant feedback; the server grades again with the same rule when
  the attempt is saved and the server's result is the one stored (test T27 checks both agree).

### Limits (to be stated to the user)

* This is an **intelligibility check, not a phoneme-level assessment.** A correct transcript shows the word was
  understood, not that every sound was accurate.
* The Web Speech API works mainly in Chrome and Edge and may send audio to the browser vendor's servers. The privacy
  panel on the speaking page says this and asks for permission first. LexiLevel itself stores only the recognised text.
* The transcript comes from the browser, so a determined user could type the target word instead of speaking it.
  For a self-study tool this is accepted; for a graded exam a server-side speech service would be needed.
* The target is 12 words (2 per level), within the 10 to 20 the brief asks for.

## 8. Study suggestions (FR26)

`frontend/js/suggestions.js` builds a short recommendation: the next level to focus on, lower levels with corrected
accuracy under 60%, a note when "I don't know" was used 5 or more times, up to 5 words to practise, and the validity
note. If the speaking test was skipped it says so.

## 9. Test report

| Suite | Command | Result |
|---|---|---|
| Scoring unit tests (S01 to S21: guessing correction, weights, 3 worked examples, edge cases) | `python test_scoring.py` | 21 / 21 |
| Quiz engine, pronunciation, suggestions (E, P, G) | `node test_frontend_logic.js` | 27 / 27 |
| Server integration (T01 to T27: FR12, FR13, FR15, FR16, FR22, FR25, FR27, anti-tampering, browser/server parity) | `python test_team45.py` | 27 / 27 |
| Team 3 backend (updated TC-40 for the 80% / short-word rule) | `python test_team3.py` | 46 / 46 |
| Browser end-to-end in real Chrome with a fake microphone (quiz, adaptive, speaking, results, history, mic denied, phone width) | `node browser_test/e2e_team45.js` | 26 / 26 |

Not yet tested (needs real people, listed in the test plan): a pilot with real learners of known level (success
criterion: within one level), fluent speakers saying words correctly (target: 85% marked correct), and Firefox and
Safari (speaking test is not available there; the quiz is).
