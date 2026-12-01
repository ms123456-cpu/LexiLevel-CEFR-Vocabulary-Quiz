/* Shared by dashboard.html and history.html: one attempt row in Team 2's .attempt style (Team 3).
   All values go in with textContent, never innerHTML (XSS). */
window.AttemptView = (() => {
  const fmtDate = (s) => new Date(String(s).replace(" ", "T") + "Z")
    .toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const pct = (a, b) => (b ? Math.round((100 * a) / b) + "%" : "—");

  function row(a) {
    const div = document.createElement("div");
    div.className = "attempt";
    const lvl = document.createElement("div");
    lvl.className = "lvl";
    const level = a.cefr_estimate || "—";
    lvl.textContent = level === "Below A1" ? "<A1" : level;
    lvl.setAttribute("aria-label", "Level " + level);
    const mid = document.createElement("div");
    const d = document.createElement("strong");
    d.textContent = fmtDate(a.completed_at);
    const sub = document.createElement("div");
    sub.className = "muted";
    sub.textContent = `${a.total_items} vocabulary questions · ${a.mode === "adaptive" ? "adaptive" : "fixed"} mode`;
    mid.append(d, sub);
    const sc = document.createElement("div");
    sc.className = "scores";
    const v = document.createElement("strong");
    v.textContent = pct(a.correct_items, a.total_items);
    const s = document.createElement("strong");
    s.textContent = a.pronunciation_score == null ? "Skipped" : Math.round(a.pronunciation_score) + "%";
    sc.append("Vocabulary ", v, document.createElement("br"), "Speaking ", s);
    div.append(lvl, mid, sc);
    return div;
  }
  return { row, fmtDate };
})();
