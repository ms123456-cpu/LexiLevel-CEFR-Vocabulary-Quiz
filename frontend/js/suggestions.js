/* LexiLevel – study suggestions (FR26) – Teams 4/5, sub-team D (Member 12). Pure logic, tested in Node. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Suggestions = factory();
})(this, function () {
  const LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"];

  /* result = the server's answer to POST /api/attempts (cefr_estimate, scoring.level_accuracy, pronunciation[]).
     Returns a list of short sentences. */
  function getSuggestions(result) {
    const out = [];
    const est = result.cefr_estimate;
    const acc = (result.scoring && result.scoring.level_accuracy) || {};
    const idx = LEVELS.indexOf(est);                       // -1 for "Below A1"
    const focus = idx < LEVELS.length - 1 ? LEVELS[idx + 1] : null;   // the next level up

    if (est === "C2") {
      out.push("You reached the top level. Keep your vocabulary fresh by reading articles and books at C2 level.");
    } else if (est === "Below A1") {
      out.push("Start with the A1 core words (everyday verbs, food, family, numbers) and review them a little every day.");
    } else if (focus) {
      const a = acc[focus];
      out.push(`Focus on ${focus} vocabulary next` + (a == null ? "." : ` (your corrected accuracy there was ${a}%).`));
    }
    // a lower level where the learner still lost many points: gaps worth closing
    const gaps = LEVELS.slice(0, Math.max(idx, 0) + 1).filter((l) => acc[l] != null && acc[l] < 60);
    if (gaps.length) out.push(`Review the ${gaps.join(" and ")} words you missed (listed below); gaps at lower levels slow you down.`);

    const dk = result.scoring ? result.scoring.dont_know : 0;
    if (dk >= 5) out.push(`You answered "I don't know" ${dk} times. When you are 50% sure, a guess is still worth trying only if you can rule out two options.`);

    const pron = result.pronunciation || [];
    if (!pron.length) {
      out.push("You skipped the speaking test, so there is no pronunciation score this time. Try it when you have a microphone.");
    } else {
      const weak = pron.filter((p) => p.outcome !== "correct").map((p) => p.word);
      if (weak.length) out.push(`Practise saying these ${Math.min(weak.length, 5)} word${weak.length > 1 ? "s" : ""}: ${weak.slice(0, 5).join(", ")}. Use the Listen and slow-play buttons, then repeat.`);
      else out.push("Your pronunciation was clear on every word. Nice work.");
    }
    out.push("Remember that this is an approximate estimate (give or take one level). Take the test again in a few weeks to see your progress.");
    return out;
  }

  return { getSuggestions };
});
