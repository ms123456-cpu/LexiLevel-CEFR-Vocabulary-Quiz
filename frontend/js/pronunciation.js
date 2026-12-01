/* LexiLevel – pronunciation check (FR22, FR23) – Teams 4/5, sub-team C (Member 9).
   Gives the learner instant feedback. The SERVER grades again with the same rules when the attempt is saved
   (app.py grade_pronunciation), so a changed browser cannot change the saved score.
   This is an INTELLIGIBILITY check (did the speech recogniser understand the word?), not a phoneme-level assessment.

   Rules: exact match (or a homophone of the target) = correct; similarity >= 80% = close; otherwise incorrect.
          Words of 3 letters or fewer need an exact match (one wrong letter makes a different word).
          similarity = 1 - edit distance / length of the longer word, letters only. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Pron = factory();
})(this, function () {
  const CLOSE_SIM = 0.8;
  const HOMOPHONES = [
    ["write", "right", "rite"], ["hear", "here"], ["two", "to", "too"], ["there", "their", "theyre"],
    ["buy", "by", "bye"], ["know", "no"], ["son", "sun"], ["see", "sea"], ["week", "weak"], ["wait", "weight"],
    ["meet", "meat"], ["new", "knew"], ["one", "won"], ["pair", "pear", "pare"], ["piece", "peace"],
    ["plain", "plane"], ["road", "rode"], ["sale", "sail"], ["tale", "tail"], ["whole", "hole"],
    ["wear", "where", "ware"], ["which", "witch"], ["allowed", "aloud"], ["principal", "principle"],
    ["stationary", "stationery"], ["brake", "break"], ["cereal", "serial"], ["course", "coarse"],
    ["fair", "fare"], ["flour", "flower"], ["for", "four", "fore"], ["hair", "hare"], ["idle", "idol"],
    ["mail", "male"], ["missed", "mist"], ["sight", "site", "cite"], ["steal", "steel"], ["threw", "through"],
    ["waste", "waist"], ["cell", "sell"], ["die", "dye"], ["eye", "i"], ["made", "maid"], ["mind", "mined"],
  ];
  const RANK = { correct: 3, close: 2, incorrect: 1, no_speech: 0 };

  const norm = (t) => String(t || "").toLowerCase().replace(/[^a-z]/g, "");

  function levenshtein(a, b) {
    let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++) {
        cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] !== b[j - 1] ? 1 : 0)));
      }
      prev = cur;
    }
    return prev[b.length];
  }

  /* One recognised phrase against the target word -> { outcome, similarity } */
  function grade(target, heard) {
    const t = norm(target), h = norm(heard);
    if (!h) return { outcome: "no_speech", similarity: 0 };
    if (t === h || HOMOPHONES.some((g) => g.includes(t) && g.includes(h))) return { outcome: "correct", similarity: 1 };
    const sim = Math.round((1 - levenshtein(t, h) / Math.max(t.length, h.length)) * 100) / 100;
    if (t.length > 3 && sim >= CLOSE_SIM) return { outcome: "close", similarity: sim };
    return { outcome: "incorrect", similarity: sim };
  }

  /* The recogniser returns several guesses (alternatives). Take the one that matches the target best, which is
     fair to accents and noise: one good guess is enough to show the word was understood.
     alternatives: ["word", ...] or [{ transcript, confidence }, ...]   ->  { outcome, similarity, text } */
  function evaluate(target, alternatives) {
    let best = { outcome: "no_speech", similarity: 0, text: "" };
    (alternatives || []).forEach((a) => {
      const text = typeof a === "string" ? a : a && a.transcript;
      const g = grade(target, text);
      if (RANK[g.outcome] > RANK[best.outcome] || (g.outcome === best.outcome && g.similarity > best.similarity)) {
        best = { ...g, text: String(text || "").trim().slice(0, 64) };
      }
    });
    return best;
  }

  return { CLOSE_SIM, RANK, norm, levenshtein, grade, evaluate };
});
