"""Unit tests for scoring.py (FR15) - Teams 4/5.  Run: python test_scoring.py"""
import sys
import scoring as S

passed = failed = 0


def check(name, cond, info=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}  {info}")


def pl(**kw):
    """pl(A1=(total, correct, dont_know), ...) -> per_level dict; missing levels = not asked."""
    out = {l: {"total": 0, "correct": 0, "dont_know": 0} for l in S.LEVELS}
    for l, (t, c, d) in kw.items():
        out[l] = {"total": t, "correct": c, "dont_know": d}
    return out


# ---- guessing correction ----
check("S01 correct=1.0 per question", S.adjusted_correct({"total": 6, "correct": 6, "dont_know": 0}) == 6)
check("S02 wrong costs 1/3", abs(S.adjusted_correct({"total": 6, "correct": 3, "dont_know": 0}) - 2.0) < 1e-9)
check("S03 I don't know costs nothing", S.adjusted_correct({"total": 6, "correct": 3, "dont_know": 3}) == 3)
check("S04 never below zero", S.adjusted_correct({"total": 6, "correct": 0, "dont_know": 0}) == 0)
check("S05 blind guessing (25% right) averages to 0",
      abs(S.adjusted_correct({"total": 100, "correct": 25, "dont_know": 0})) < 1e-9)

# ---- weighted total score ----
sc, mx = S.calculate_raw_score(pl(**{l: (6, 6, 0) for l in S.LEVELS}))
check("S06 perfect fixed test = 6*21 = 126 points", (sc, mx) == (126, 126), (sc, mx))
sc, mx = S.calculate_raw_score(pl(A1=(6, 6, 0), A2=(6, 3, 3)))
check("S07 weights: A1 6x1 + A2 3x2 = 12 of 18 max", (sc, mx) == (12, 18), (sc, mx))

# ---- CEFR mapping: three worked examples (weak, medium, strong), fixed mode with 6 per level ----
weak = pl(A1=(6, 5, 0), A2=(6, 3, 1), B1=(6, 1, 2), B2=(6, 1, 1), C1=(6, 0, 3), C2=(6, 1, 0))
check("S08 weak learner -> A1", S.estimate_level(weak) == "A1", S.estimate_level(weak))
medium = pl(A1=(6, 6, 0), A2=(6, 5, 0), B1=(6, 5, 0), B2=(6, 3, 1), C1=(6, 1, 2), C2=(6, 0, 4))
check("S09 medium learner -> B1", S.estimate_level(medium) == "B1", S.estimate_level(medium))
strong = pl(A1=(6, 6, 0), A2=(6, 6, 0), B1=(6, 6, 0), B2=(6, 5, 0), C1=(6, 5, 1), C2=(6, 4, 1))
check("S10 strong learner -> C2", S.estimate_level(strong) == "C2", S.estimate_level(strong))

# ---- edge cases ----
check("S11 all correct -> C2", S.estimate_level(pl(**{l: (6, 6, 0) for l in S.LEVELS})) == "C2")
check("S12 all wrong -> Below A1", S.estimate_level(pl(**{l: (6, 0, 0) for l in S.LEVELS})) == "Below A1")
check("S13 all 'I don't know' -> Below A1 and score 0",
      S.estimate_level(pl(**{l: (6, 0, 6) for l in S.LEVELS})) == "Below A1"
      and S.calculate_raw_score(pl(**{l: (6, 0, 6) for l in S.LEVELS}))[0] == 0)
check("S14 nothing asked -> Below A1", S.estimate_level(pl()) == "Below A1")
# a lucky streak on C2 must not lift someone who clearly fails B2 (a lower level)
lucky = pl(A1=(6, 6, 0), A2=(6, 6, 0), B1=(6, 5, 0), B2=(6, 1, 0), C1=(6, 1, 0), C2=(6, 5, 0))
check("S15 lucky C2 does not count when B2 is failed", S.estimate_level(lucky) == "B1", S.estimate_level(lucky))
# one noisy lower level (between 40% and 50%) does not block a higher level
noisy = pl(A1=(6, 6, 0), A2=(6, 4, 2), B1=(6, 4, 0), B2=(6, 5, 0))
check("S16 one slip at A2 (>=40%) does not block B2", S.estimate_level(noisy) == "B2", S.estimate_level(noisy))
check("S17 exactly at the pass line (50%) passes",
      S.estimate_level(pl(A1=(4, 3, 0), A2=(4, 3, 0))) in ("A1", "A2")
      and abs(S.level_accuracy({"total": 6, "correct": 4, "dont_know": 0}) - (4 - 2 / 3) / 6) < 1e-9)
# adaptive: levels that were never asked are skipped, not failed
adaptive = pl(A2=(2, 2, 0), B1=(8, 6, 0), B2=(7, 5, 1), C1=(4, 1, 1))
check("S18 adaptive with untested A1 and C2 -> B2", S.estimate_level(adaptive) == "B2", S.estimate_level(adaptive))
check("S19 one lucky answer at a level (1 item) cannot pass it",
      S.estimate_level(pl(A1=(6, 6, 0), A2=(6, 5, 0), B1=(1, 1, 0))) == "A2")
check("S20 summary has all result fields",
      {"cefr_estimate", "adjusted_score", "max_score", "score_percent", "level_accuracy", "validity_note"} <= set(S.summarize(medium)))
s = S.summarize(medium)
check("S21 summary numbers: medium learner", s["correct"] == 20 and s["dont_know"] == 7 and s["level_accuracy"]["B2"] == 39, s)

print(f"\n{passed}/{passed + failed} passed")
sys.exit(1 if failed else 0)
