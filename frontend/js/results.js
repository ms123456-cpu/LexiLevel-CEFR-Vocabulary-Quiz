/* LexiLevel – results screen (FR24, FR25, FR26) – Teams 4/5, sub-team D (Members 10, 11, 12).
   Data comes from the server's answer to POST /api/attempts (kept in sessionStorage by Api.quiz.save), or, when the
   page is opened later, from GET /api/attempts/<id> or the latest saved attempt (FR27).
   All text from the server goes in with textContent (never innerHTML). */
(() => {
  const $ = (id) => document.getElementById(id);
  const LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"];
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };

  async function load() {
    const saved = sessionStorage.getItem("lexilevel.result");
    if (saved) { try { return JSON.parse(saved); } catch (e) { /* fall through */ } }
    const id = new URLSearchParams(location.search).get("id");
    let aid = id && /^\d+$/.test(id) ? id : null;
    if (!aid) {
      const list = (await Api.call("/api/attempts")).attempts;
      if (!list.length) return null;
      aid = list[0].quiz_attempt_id;
    }
    const d = await Api.call("/api/attempts/" + aid);
    return { ...d, cefr_estimate: d.cefr_estimate, correct: d.correct_items, total: d.total_items, pronunciation_score: d.pronunciation_score };
  }

  function show(r) {
    const sc = r.scoring || {};
    const est = r.cefr_estimate;

    /* big level badge + ladder */
    $("level").textContent = est === "Below A1" ? "< A1" : est;
    $("level").setAttribute("aria-label", "Estimated level " + est);
    App.ladder($("ladder"), LEVELS.indexOf(est), "result");
    $("summary").textContent = `You answered ${r.correct} of ${r.total} vocabulary questions correctly` +
      (sc.dont_know ? ` (${sc.dont_know} marked "I don't know").` : ".");

    /* FR25: two separate scores */
    $("vocab").textContent = Math.round((100 * r.correct) / r.total) + "%";          // same figure as the history page
    $("vocab-sub").textContent = `Vocabulary (${r.correct} of ${r.total} correct)`;
    $("score-line").textContent = sc.max_score
      ? `Total score: ${sc.adjusted_score} of ${sc.max_score} points. Harder levels are worth more points, and each wrong answer (not "I don't know") takes away a third of a point to discourage guessing.`
      : "";
    $("speak").textContent = r.pronunciation_score == null ? "Skipped" : Math.round(r.pronunciation_score) + "%";
    $("validity").textContent = sc.validity_note || "This is an approximate estimate (give or take one level).";

    /* recommendation (FR26) */
    const tips = $("tips");
    tips.replaceChildren();
    Suggestions.getSuggestions(r).forEach((t) => tips.append(el("li", null, t)));

    /* per-level accuracy (FR26) */
    const box = $("by-level");
    box.replaceChildren();
    LEVELS.forEach((l) => {
      const d = (r.per_level || {})[l] || { total: 0, correct: 0 };
      const row = el("div", "level-row");
      row.append(el("b", null, l));
      const meter = el("div", "meter");
      meter.setAttribute("role", "img");
      const pct = d.total ? Math.round((100 * d.correct) / d.total) : 0;
      meter.setAttribute("aria-label", d.total ? `${l}: ${d.correct} of ${d.total} correct` : `${l}: not asked`);
      const bar = el("span");
      bar.style.width = pct + "%";
      meter.append(bar);
      row.append(meter, el("span", null, d.total ? `${d.correct}/${d.total}` : "–"));
      box.append(row);
    });

    /* missed words with answers (FR26) */
    const missed = r.missed_items || [];
    const tbl = $("missed");
    const body = tbl.querySelector("tbody");
    body.replaceChildren();
    $("missed-intro").textContent = missed.length
      ? `You missed ${missed.length} question${missed.length > 1 ? "s" : ""}. Here are the correct answers.`
      : "You answered every question correctly. Nothing to review.";
    tbl.hidden = !missed.length;
    missed.forEach((m) => {
      const tr = el("tr");
      tr.append(el("td", null, m.cefr_level));
      const q = el("td");
      q.append(el("strong", null, m.word || ""), el("div", "muted", m.question || ""));
      tr.append(q, el("td", m.your_answer ? "bad-text" : "muted", m.your_answer || "I don't know"), el("td", "ok-text", m.correct_answer || ""));
      body.append(tr);
    });

    /* pronunciation: overall + per level + words to practise (FR24) */
    const pron = r.pronunciation || [];
    const list = $("say-list");
    list.replaceChildren();
    if (!pron.length) {
      $("say-summary").textContent = "You skipped the speaking test, so there is no pronunciation score for this attempt.";
    } else {
      const ok = pron.filter((p) => p.outcome === "correct").length;
      const close = pron.filter((p) => p.outcome === "close").length;
      $("say-summary").textContent = `Overall ${Math.round(r.pronunciation_score)}%: ${ok} correct, ${close} close, ${pron.length - ok - close} to practise.`;
      LEVELS.forEach((l) => {
        const g = pron.filter((p) => p.cefr_level === l);
        if (!g.length) return;
        const score = Math.round((100 * g.reduce((s, p) => s + ({ correct: 1, close: 0.5 }[p.outcome] || 0), 0)) / g.length);
        const head = el("div", "level-row pron-group");
        head.style.gridTemplateColumns = "2.5rem 1fr 3.5rem";
        head.append(el("b", null, l), el("span", "muted", `${g.length} word${g.length > 1 ? "s" : ""}`), el("strong", null, score + "%"));
        list.append(head);
        g.forEach((p) => {
          const row = el("div", "level-row");
          row.style.gridTemplateColumns = "2.5rem 1fr 6rem";
          const label = { correct: "Correct", close: "Close", incorrect: "Practise", no_speech: "No speech" }[p.outcome] || p.outcome;
          const mid = el("span");
          mid.append(el("strong", null, p.word), el("span", "muted", p.outcome === "no_speech" ? "  skipped" : `  heard: ${p.recognized_text || "–"}`));
          row.append(el("span"), mid, el("span", p.outcome === "correct" ? "ok-text" : p.outcome === "close" ? "" : "bad-text", label));
          list.append(row);
        });
      });
    }
    $("content").hidden = false;
  }

  async function main() {
    try {
      const r = await load();
      if (!r) {
        const m = $("load-msg");
        m.textContent = "You have no saved results yet. Take the test first.";
        m.hidden = false;
        return;
      }
      show(r);
    } catch (e) {
      const m = $("load-msg");
      m.textContent = e.message || "Could not load your results.";
      m.hidden = false;
    }
  }

  $("print").addEventListener("click", () => window.print());
  main();
})();
