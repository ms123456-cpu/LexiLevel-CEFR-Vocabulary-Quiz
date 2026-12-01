/* Tests for the browser logic that has no page code: quiz-engine.js, pronunciation.js, suggestions.js.
   Run: node test_frontend_logic.js
   Also prints JSON for test_team45.py, which checks that the browser and the server grade pronunciation the same way. */
const assert = require("assert");
const E = require("./frontend/js/quiz-engine.js");
const P = require("./frontend/js/pronunciation.js");
const S = require("./frontend/js/suggestions.js");

if (process.argv[2] === "parity") {                      // python test_team45.py calls this
  const pairs = JSON.parse(process.argv[3]);
  console.log(JSON.stringify(pairs.map(([t, h]) => P.grade(t, h))));
  process.exit(0);
}

let n = 0, bad = 0;
function t(name, fn) {
  try { fn(); n++; console.log("PASS  " + name); } catch (e) { bad++; console.log("FAIL  " + name + "  " + e.message); }
}
// deterministic random numbers so tests are repeatable
function rng(seed) { return () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296); }
const pool = (per) => E.LEVELS.flatMap((l) => Array.from({ length: per }, (_, i) => ({ item_id: `${l}-${i}`, level: l })));

/* ---- fixed mode (FR13) ---- */
t("E01 fixed: 6 questions from every level = 36, no repeats", () => {
  const q = E.getFixedQuiz(pool(10), 6, rng(1));
  assert.strictEqual(q.length, 36);
  assert.strictEqual(new Set(q.map((x) => x.item_id)).size, 36);
  E.LEVELS.forEach((l) => assert.strictEqual(q.filter((x) => x.level === l).length, 6));
});
t("E02 fixed: easiest level first", () => {
  const q = E.getFixedQuiz(pool(10), 6, rng(2));
  const idx = q.map((x) => E.LEVELS.indexOf(x.level));
  assert.deepStrictEqual(idx, [...idx].sort((a, b) => a - b));
});
t("E03 fixed: a level with too few questions is refused (FR12)", () => {
  const p = pool(10).filter((x) => !(x.level === "C2" && +x.item_id.split("-")[1] > 2));
  assert.throws(() => E.getFixedQuiz(p, 6), /C2/);
  assert.deepStrictEqual(E.levelsWithTooFew(p, 6), ["C2"]);
});
t("E04 fixed: different seeds give different questions", () => {
  const a = E.getFixedQuiz(pool(10), 6, rng(3)).map((x) => x.item_id).join();
  const b = E.getFixedQuiz(pool(10), 6, rng(4)).map((x) => x.item_id).join();
  assert.notStrictEqual(a, b);
});

/* ---- adaptive mode (FR13) ---- */
function play(answers, per = 8) {                         // answers: function(question) -> true/false
  const st = E.newAdaptive(pool(per), {}, rng(5));
  const seen = [];
  let q;
  while ((q = E.getNextAdaptiveQuestion(st))) { seen.push(q); E.recordAdaptive(st, answers(q)); }
  return { st, seen };
}
t("E05 adaptive: first question is B1", () => {
  const st = E.newAdaptive(pool(8), {}, rng(6));
  assert.strictEqual(E.getNextAdaptiveQuestion(st).level, "B1");
});
t("E06 adaptive: 2 correct in a row = one level up", () => {
  const st = E.newAdaptive(pool(8), {}, rng(7));
  E.getNextAdaptiveQuestion(st); E.recordAdaptive(st, true);
  assert.strictEqual(E.getNextAdaptiveQuestion(st).level, "B1");   // still B1 after one
  assert.strictEqual(E.recordAdaptive(st, true), "B2");
  assert.strictEqual(E.getNextAdaptiveQuestion(st).level, "B2");
});
t("E07 adaptive: 2 wrong in a row = one level down", () => {
  const st = E.newAdaptive(pool(8), {}, rng(8));
  E.getNextAdaptiveQuestion(st); E.recordAdaptive(st, false);
  E.getNextAdaptiveQuestion(st);
  assert.strictEqual(E.recordAdaptive(st, false), "A2");
});
t("E08 adaptive: one correct then one wrong does not move", () => {
  const st = E.newAdaptive(pool(8), {}, rng(9));
  E.getNextAdaptiveQuestion(st); E.recordAdaptive(st, true);
  E.getNextAdaptiveQuestion(st);
  assert.strictEqual(E.recordAdaptive(st, false), "B1");
});
t("E09 adaptive: strong learner climbs to C2, never above, stops by 30", () => {
  const { st, seen } = play(() => true);
  assert.ok(seen.length <= 30);
  assert.ok(E.LEVELS.indexOf(st.asked[st.asked.length - 1].level) >= 4);
  assert.ok(seen.every((q) => E.LEVELS.includes(q.level)));
});
t("E10 adaptive: weak learner sinks to A1 and stays there", () => {
  const { st } = play(() => false);
  assert.strictEqual(st.asked[st.asked.length - 1].level, "A1");
});
t("E11 adaptive: never asks the same question twice", () => {
  const { seen } = play((q) => q.item_id.length % 2 === 0);
  assert.strictEqual(new Set(seen.map((q) => q.item_id)).size, seen.length);
});
t("E12 adaptive: stops after at most 30 questions", () => {
  const { seen } = play((q) => Math.random() < 0.5, 15);
  assert.ok(seen.length <= 30);
});
t("E13 adaptive: stable result (last 5 at one level) ends the test, but not before 10 questions", () => {
  const st = E.newAdaptive(pool(15), {}, rng(10));
  for (let k = 0; k < 9; k++) { E.getNextAdaptiveQuestion(st); E.recordAdaptive(st, k % 2 === 0); }  // alternating = stays at B1
  assert.strictEqual(E.isAdaptiveDone(st), false);              // 9 questions: too early
  E.getNextAdaptiveQuestion(st); E.recordAdaptive(st, true);    // 10th
  assert.strictEqual(E.isAdaptiveDone(st), true);
});
t("E14 adaptive: uses the nearest level when a level runs out", () => {
  const p = pool(8).filter((x) => x.level !== "B1");
  const st = E.newAdaptive(p, {}, rng(11));
  const q = E.getNextAdaptiveQuestion(st);
  assert.ok(["B2", "A2"].includes(q.level));
});
t("E15 adaptive: ends when the pool is empty", () => {
  const st = E.newAdaptive([{ item_id: "x", level: "B1" }], {}, rng(12));
  assert.ok(E.getNextAdaptiveQuestion(st));
  E.recordAdaptive(st, true);
  assert.strictEqual(E.getNextAdaptiveQuestion(st), null);
});

/* ---- pronunciation (FR22) ---- */
t("P01 exact match = correct", () => assert.strictEqual(P.grade("resilient", "Resilient").outcome, "correct"));
t("P02 similarity >= 80% = close", () => {
  const g = P.grade("admire", "admired");
  assert.strictEqual(g.outcome, "close"); assert.ok(g.similarity >= 0.8);
});
t("P03 below 80% = incorrect", () => assert.strictEqual(P.grade("ephemeral", "a female").outcome, "incorrect"));
t("P04 empty = no_speech", () => assert.strictEqual(P.grade("eat", "  ").outcome, "no_speech"));
t("P05 homophone counts as correct", () => {
  assert.strictEqual(P.grade("write", "right").outcome, "correct");
  assert.strictEqual(P.grade("hear", "here").outcome, "correct");
});
t("P06 short word needs an exact match", () => assert.strictEqual(P.grade("eat", "eats").outcome, "incorrect"));
t("P07 punctuation and capitals are ignored", () => assert.strictEqual(P.grade("don't", "Dont.").outcome, "correct"));
t("P08 evaluate takes the best of several alternatives", () => {
  const r = P.evaluate("meticulous", [{ transcript: "medicules", confidence: 0.4 }, { transcript: "meticulous", confidence: 0.3 }]);
  assert.strictEqual(r.outcome, "correct"); assert.strictEqual(r.text, "meticulous");
});
t("P09 evaluate with nothing heard", () => assert.strictEqual(P.evaluate("eat", []).outcome, "no_speech"));

/* ---- suggestions (FR26) ---- */
t("G01 suggestion names the next level and the words to practise", () => {
  const out = S.getSuggestions({ cefr_estimate: "B1", scoring: { level_accuracy: { A1: 100, A2: 90, B1: 70, B2: 35, C1: 0, C2: 0 }, dont_know: 1 },
    pronunciation: [{ word: "reluctant", outcome: "close" }, { word: "ephemeral", outcome: "incorrect" }, { word: "eat", outcome: "correct" }] });
  const text = out.join(" ");
  assert.ok(text.includes("B2")); assert.ok(text.includes("reluctant, ephemeral")); assert.ok(text.includes("approximate"));
});
t("G02 skipped speaking test is explained", () => {
  assert.ok(S.getSuggestions({ cefr_estimate: "A2", scoring: { level_accuracy: {}, dont_know: 0 }, pronunciation: [] }).join(" ").includes("skipped"));
});
t("G03 top level and below A1 have their own advice", () => {
  assert.ok(S.getSuggestions({ cefr_estimate: "C2", scoring: { level_accuracy: {}, dont_know: 0 }, pronunciation: [] })[0].includes("top level"));
  assert.ok(S.getSuggestions({ cefr_estimate: "Below A1", scoring: { level_accuracy: {}, dont_know: 0 }, pronunciation: [] })[0].includes("A1"));
});

console.log(`\n${n}/${n + bad} passed`);
process.exit(bad ? 1 : 0);
