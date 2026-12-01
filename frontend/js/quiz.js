/* LexiLevel – quiz screens (FR11, FR13, FR14, FR17, FR18) – Teams 4/5, sub-team A (Member 1).
   Flow: start screen -> questions one by one -> speaking.html.
   Fixed mode keeps every answer in the browser until the end; adaptive mode locks each answer on the server
   (POST /api/quiz/answer), which only says right/wrong, so the browser can choose the next level.
   All text from the server goes in with textContent (never innerHTML). */
(() => {
  const E = window.QuizEngine;
  const $ = (id) => document.getElementById(id);
  const LETTERS = ["A", "B", "C", "D"];

  let q = null;            // quiz state kept in sessionStorage by Api.quiz
  let mode = "fixed";
  let queue = [];          // fixed mode: the selected questions
  let pos = 0;             // fixed mode: index of the current question
  let ad = null;           // adaptive mode: engine state
  let item = null;         // current question
  let chosen = null;       // "A".."D"
  let t0 = 0;              // when the question appeared (response time)
  let busy = false;

  function showMsg(el, text) { el.textContent = text; el.hidden = false; }
  function hideMsg(el) { el.hidden = true; }

  /* ---------- start screen ---------- */
  async function start() {
    const btn = $("start-btn"), msg = $("start-msg");
    hideMsg(msg);
    mode = document.querySelector('input[name="mode"]:checked').value;
    btn.disabled = true;
    btn.textContent = "Loading…";
    try {
      // FR12: the server delivers the questions and refuses to start if a level has too few items
      const perLevel = mode === "fixed" ? E.FIXED_PER_LEVEL : E.ADAPTIVE_POOL_PER_LEVEL;
      q = await Api.quiz.start(perLevel, mode);
      const few = E.levelsWithTooFew(q.items, perLevel);
      if (few.length) throw new Error("The question bank is missing questions for level(s) " + few.join(", ") + ".");
      if (mode === "fixed") { queue = E.getFixedQuiz(q.items, perLevel); pos = 0; item = queue[0]; }
      else { ad = E.newAdaptive(q.items); item = E.getNextAdaptiveQuestion(ad); }
    } catch (e) {
      showMsg(msg, e.message || "Could not start the quiz. Please try again.");
      btn.disabled = false;
      btn.textContent = "Start quiz";
      return;
    }
    $("start").hidden = true;
    $("quiz-body").hidden = false;
    render();
  }

  /* ---------- one question ---------- */
  function total() { return mode === "fixed" ? queue.length : ad.cfg.max; }
  function number() { return mode === "fixed" ? pos + 1 : ad.asked.length + 1; }

  function render() {
    chosen = null;
    hideMsg($("q-msg"));
    const n = number(), tot = total();
    $("qCount").textContent = mode === "fixed" ? `Question ${n} of ${tot}` : `Question ${n} (up to ${tot})`;
    $("qLevel").textContent = "Level " + item.level;
    const bar = $("progress");
    bar.setAttribute("aria-valuemax", String(tot));
    bar.setAttribute("aria-valuenow", String(n));
    bar.firstElementChild.style.width = Math.round((100 * (n - 1)) / tot) + "%";
    $("qText").textContent = item.question;

    const box = $("options");
    box.replaceChildren();
    const legend = document.createElement("legend");
    legend.className = "sr-only";
    legend.textContent = "Choose one answer";
    box.append(legend);
    LETTERS.forEach((L, i) => {
      const text = item.options[L];
      if (text == null || text === "") return;
      const label = document.createElement("label");
      label.className = "option";
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "opt";
      input.value = L;
      input.addEventListener("change", () => select(L));
      const span = document.createElement("span");
      const b = document.createElement("b");
      b.setAttribute("aria-hidden", "true");
      b.textContent = L;
      span.append(b, document.createTextNode(text));
      label.append(input, span);
      box.append(label);
    });

    $("next").disabled = true;
    $("next").textContent = isLastFixed() ? "Finish" : "Next";
    $("dk").disabled = false;

    // FR17/FR18: Listen, IPA, slow play, accent. Only when the server sent the word (it is already in the question).
    const row = $("listen-row");
    if (item.listen) { row.hidden = false; showIpa(); } else { row.hidden = true; }
    t0 = performance.now();
  }

  function isLastFixed() { return mode === "fixed" && pos === queue.length - 1; }
  function showIpa() {
    const l = item.listen;
    $("ipa").textContent = ($("accent").value === "en-GB" ? l.ipa_uk : l.ipa_us) || "";
  }
  function listen(slow) {
    if (item && item.listen) WordAudio.play(item.listen, { accent: $("accent").value, slow });
  }

  function select(L) {
    chosen = L;
    $("next").disabled = false;
    const input = document.querySelector(`input[name="opt"][value="${L}"]`);
    if (input) input.checked = true;
  }

  /* sel = "A".."D" or null ("I don't know") */
  async function submit(sel) {
    if (busy) return;
    busy = true;
    $("next").disabled = true;
    $("dk").disabled = true;
    const ms = Math.max(0, Math.min(3600000, Math.round(performance.now() - t0)));
    try {
      let correct = false;
      if (mode === "adaptive") {
        const r = await Api.call("/api/quiz/answer", "POST",
          { quiz_token: q.quiz_token, item_id: item.item_id, selected_option: sel });
        correct = r.is_correct === true;
      }
      q.responses.push({ item_id: item.item_id, selected_option: sel, response_ms: ms });
      Api.quiz.set(q);
      WordAudio.stop();

      if (mode === "fixed") {
        pos++;
        item = pos < queue.length ? queue[pos] : null;
      } else {
        E.recordAdaptive(ad, correct);
        item = E.getNextAdaptiveQuestion(ad);
      }
      if (!item) { location.href = "speaking.html"; return; }
      render();
    } catch (e) {
      // network loss etc.: the same question stays on screen so the learner can press the button again
      showMsg($("q-msg"), e.status === 409
        ? "This question was already answered. Reload the page and start a new quiz."
        : (e.message || "Could not save your answer. Please try again."));
      $("dk").disabled = false;
      $("next").disabled = chosen == null;
    } finally {
      busy = false;
    }
  }

  /* ---------- wiring ---------- */
  $("start-btn").addEventListener("click", start);
  $("next").addEventListener("click", () => { if (chosen) submit(chosen); });
  $("dk").addEventListener("click", () => submit(null));
  $("listen").addEventListener("click", () => listen(false));
  $("slow").addEventListener("click", () => listen(true));
  $("accent").addEventListener("change", () => { if (item && item.listen) showIpa(); });

  document.addEventListener("keydown", (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey || $("quiz-body").hidden || busy) return;
    if (ev.target && ev.target.tagName === "SELECT") return;
    const k = ev.key.toLowerCase();
    if (k >= "1" && k <= "4") {
      const L = LETTERS[+k - 1];
      if (item.options[L]) { select(L); ev.preventDefault(); }
    } else if (k === "0") { submit(null); ev.preventDefault(); }
    else if (k === "l") { listen(false); ev.preventDefault(); }
    else if (k === "enter" && chosen && !(ev.target && ev.target.tagName === "BUTTON")) { submit(chosen); ev.preventDefault(); }
  });
})();
