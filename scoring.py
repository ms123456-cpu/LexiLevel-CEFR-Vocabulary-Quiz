"""
Scoring and CEFR level mapping (FR15, FR16) - Teams 4/5.

Runs on the SERVER only: the browser sends the chosen options, the server grades them and calls this module,
so the result cannot be edited in the browser.  No Flask or database code here, so it can be unit-tested alone.

Input everywhere is `per_level`:
    {"A1": {"total": n, "correct": c, "dont_know": d}, ...}      wrong answers = total - correct - dont_know

Rules (full explanation and worked examples in SCORING.md):
  1. Guessing correction (4 options): each wrong answer costs 1/3 of a right answer.
         adjusted = correct - wrong / 3        ("I don't know" = 0, no penalty)
     A learner who guesses blindly gets 25% right and 75% wrong -> 0.25 - 0.75/3 = 0 on average.
  2. Level weights for the total score: A1=1, A2=2, B1=3, B2=4, C1=5, C2=6 points per question.
  3. Level mapping: a level is "passed" when its corrected accuracy is at least 50% (PASS_ACC).
         corrected accuracy = max(0, correct - wrong / 3) / items asked at that level
     The estimate is the highest passed level, provided that every lower level with enough items (>= 3)
     has at least 40% corrected accuracy (FLOOR_ACC).  So a lucky streak on a hard level cannot lift a learner
     who clearly fails an easier one.
"""

LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"]
WEIGHT = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5, "C2": 6}
OPTIONS = 4                       # multiple choice with 4 options -> penalty 1/(OPTIONS-1)
PENALTY = 1 / (OPTIONS - 1)
PASS_ACC = 0.50                   # corrected accuracy needed to pass a level
FLOOR_ACC = 0.40                  # lower levels must stay at or above this ...
FLOOR_MIN_ITEMS = 3               # ... when they have at least this many items
PASS_MIN_ITEMS = 2                # a level with fewer items than this cannot be "passed"
VALIDITY_NOTE = ("This is an approximate estimate of your vocabulary level (give or take one level), "
                 "not an official CEFR certificate.")


def _wrong(d):
    return max(0, d["total"] - d["correct"] - d["dont_know"])


def adjusted_correct(d):
    """Guessing-corrected number of correct answers for one level (never below 0)."""
    return max(0.0, d["correct"] - _wrong(d) * PENALTY)


def level_accuracy(d):
    """Corrected accuracy 0..1 for one level, or None if no question of that level was asked."""
    if not d or d["total"] <= 0:
        return None
    return adjusted_correct(d) / d["total"]


def calculate_raw_score(per_level):
    """Weighted, guessing-corrected total score (FR15).  Returns (score, max_score)."""
    score = max_score = 0.0
    for lvl in LEVELS:
        d = per_level.get(lvl)
        if not d or d["total"] <= 0:
            continue
        score += WEIGHT[lvl] * adjusted_correct(d)
        max_score += WEIGHT[lvl] * d["total"]
    return round(score, 2), round(max_score, 2)


def estimate_level(per_level):
    """Convert per-level results to 'Below A1', 'A1' ... 'C2' (FR15)."""
    tested = [lvl for lvl in LEVELS if per_level.get(lvl) and per_level[lvl]["total"] > 0]
    est = "Below A1"
    for lvl in tested:
        d = per_level[lvl]
        acc = level_accuracy(d)
        if d["total"] < PASS_MIN_ITEMS or acc < PASS_ACC:
            continue
        weak_below = any(
            per_level[m]["total"] >= FLOOR_MIN_ITEMS and level_accuracy(per_level[m]) < FLOOR_ACC
            for m in tested[:tested.index(lvl)])
        if not weak_below:
            est = lvl
    return est


def summarize(per_level):
    """Everything the result screen needs about the vocabulary score (FR15, FR26)."""
    score, max_score = calculate_raw_score(per_level)
    total = sum(d["total"] for d in per_level.values())
    correct = sum(d["correct"] for d in per_level.values())
    dont_know = sum(d["dont_know"] for d in per_level.values())
    acc = {}
    for lvl in LEVELS:
        a = level_accuracy(per_level.get(lvl))
        acc[lvl] = None if a is None else round(a * 100)
    return {
        "cefr_estimate": estimate_level(per_level),
        "adjusted_score": score,
        "max_score": max_score,
        "score_percent": round(100 * score / max_score) if max_score else 0,
        "correct": correct, "wrong": total - correct - dont_know, "dont_know": dont_know, "total": total,
        "level_accuracy": acc,                       # guessing-corrected % per level (None = not asked)
        "validity_note": VALIDITY_NOTE,
    }
