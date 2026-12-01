/* LexiLevel – quiz item selection (FR12, FR13) – Teams 4/5, sub-team A (Members 2 and 3).
   Pure logic with no page code, so it can be unit-tested in Node (see ../../test_frontend_logic.js).
   The browser never sees the correct answers: the server issues the questions and grades them (FR16). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.QuizEngine = factory();
})(this, function () {
  const LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"];
  const FIXED_PER_LEVEL = 6;       // 6 x 6 levels = 36 questions (the brief asks for 30-60)
  const ADAPTIVE_POOL_PER_LEVEL = 8; // questions fetched per level so the adaptive rule always has something to choose
  const ADAPTIVE = { start: "B1", max: 30, minBeforeStop: 10, stableWindow: 5, up: 2, down: 2 };

  function shuffle(a, rnd = Math.random) {
    const x = a.slice();
    for (let i = x.length - 1; i > 0; i--) {
      const j = Math.floor(rnd() * (i + 1));
      [x[i], x[j]] = [x[j], x[i]];
    }
    return x;
  }

  function byLevel(items) {
    const m = {};
    LEVELS.forEach((l) => (m[l] = []));
    items.forEach((it) => { if (m[it.level]) m[it.level].push(it); });
    return m;
  }

  /* FR12 (browser side): which levels have fewer than `need` questions in what the server sent. */
  function levelsWithTooFew(items, need) {
    const m = byLevel(items);
    return LEVELS.filter((l) => m[l].length < need);
  }

  /* FR13 fixed mode: `perLevel` random questions from every level, no repeats, easiest level first. */
  function getFixedQuiz(items, perLevel = FIXED_PER_LEVEL, rnd = Math.random) {
    const short = levelsWithTooFew(items, perLevel);
    if (short.length) throw new Error("Not enough questions for level(s) " + short.join(", ") + ".");
    const m = byLevel(items);
    const seen = new Set();
    const out = [];
    LEVELS.forEach((l) => {
      shuffle(m[l], rnd).slice(0, perLevel).forEach((it) => {
        if (!seen.has(it.item_id)) { seen.add(it.item_id); out.push(it); }
      });
    });
    return out;
  }

  /* FR13 adaptive mode (Member 3). Start at B1.
       2 correct in a row -> one level up; 2 wrong (or "I don't know") in a row -> one level down.
       Stop after 30 questions, or when the last 5 questions were all at the same level (the result is stable),
       but never before 10 questions, so that a few lucky answers cannot end the test early. */
  function newAdaptive(items, opts = {}, rnd = Math.random) {
    const cfg = { ...ADAPTIVE, ...opts };
    const m = byLevel(items);
    const pools = {};
    LEVELS.forEach((l) => (pools[l] = shuffle(m[l], rnd)));
    return { cfg, pools, level: LEVELS.indexOf(cfg.start), ok: 0, bad: 0, asked: [], current: null };
  }

  function stable(st) {
    const w = st.cfg.stableWindow;
    if (st.asked.length < Math.max(w, st.cfg.minBeforeStop)) return false;
    const last = st.asked.slice(-w);
    return last.every((a) => a.level === last[0].level);
  }

  function isAdaptiveDone(st) {
    if (st.asked.length >= st.cfg.max) return true;
    if (stable(st)) return true;
    return !LEVELS.some((l) => st.pools[l].length > 0);
  }

  /* Next question for the current level; if that level has none left, the nearest level that still has some. */
  function getNextAdaptiveQuestion(st) {
    if (isAdaptiveDone(st)) return null;
    for (let d = 0; d < LEVELS.length; d++) {
      for (const i of d === 0 ? [st.level] : [st.level + d, st.level - d]) {
        const l = LEVELS[i];
        if (l && st.pools[l].length) {
          const item = st.pools[l].pop();
          st.current = item;
          return item;
        }
      }
    }
    return null;
  }

  /* Tell the engine whether the question it just gave was answered correctly. Returns the new level. */
  function recordAdaptive(st, isCorrect) {
    const item = st.current;
    st.asked.push({ item_id: item.item_id, level: item.level, correct: !!isCorrect });
    if (isCorrect) { st.ok++; st.bad = 0; } else { st.bad++; st.ok = 0; }
    if (st.ok >= st.cfg.up) { st.level = Math.min(LEVELS.length - 1, st.level + 1); st.ok = 0; }
    else if (st.bad >= st.cfg.down) { st.level = Math.max(0, st.level - 1); st.bad = 0; }
    st.current = null;
    return LEVELS[st.level];
  }

  return { LEVELS, FIXED_PER_LEVEL, ADAPTIVE_POOL_PER_LEVEL, ADAPTIVE, shuffle, levelsWithTooFew, getFixedQuiz,
           newAdaptive, getNextAdaptiveQuestion, recordAdaptive, isAdaptiveDone };
});
