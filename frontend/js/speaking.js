/* LexiLevel – spoken pronunciation test (FR17-FR23, FR25, FR27) – Teams 4/5, sub-team C (Members 7, 8, 9).
   Speech-to-text: the browser's Web Speech API (Chrome, Edge). Audio is NOT recorded or stored by LexiLevel; a
   microphone stream is used only to draw the level meter. Only the recognised text goes to the server.
   The pronunciation score is separate from the vocabulary level (FR25): the server stores it in its own column. */
(() => {
  const $ = (id) => document.getElementById(id);
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const MAX_TRIES = 3;          // first try + 2 retries per word (FR23)
  const MAX_MS = 5000;          // longest recording per attempt (FR21)
  const MIN_CONFIDENCE = 0.2;   // below this (and above 0) the recogniser says it did not hear clearly
  const MAX_SILENT = 3;         // after this many empty attempts in a row, suggest skipping the word

  let q = null, words = [], i = 0;
  let tries = 0, silent = 0, best = null;
  let stream = null, actx = null, analyser = null, raf = 0, rec = null, timer = 0, recording = false;

  const status = (t) => { $("status").textContent = t; };
  function note(el, text, kind) { el.className = "alert " + kind; el.textContent = text; el.hidden = false; }

  /* ---------- start: intro, consent, permission (FR19) ---------- */
  async function init() {
    q = Api.quiz.get();
    if (!q || !q.responses || !q.responses.length) {
      note($("intro-msg"), "Start the vocabulary quiz first.", "warn");
      $("allow").hidden = true;
      $("skip-intro").textContent = "Go to the quiz";
      $("skip-intro").onclick = () => (location.href = "quiz.html");
      return;
    }
    if (!SR) {
      note($("intro-msg"), "Speech recognition is not supported in this browser. Use Chrome or Edge for the speaking test, or skip it. Your vocabulary result is not affected.", "warn");
      $("allow").disabled = true;
    }
    $("allow").addEventListener("click", allowMic);
    $("skip-intro").addEventListener("click", () => finish());
  }

  async function allowMic() {
    $("allow").disabled = true;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      note($("intro-msg"), e && e.name === "NotFoundError"
        ? "No microphone was found. You can skip the speaking test and still see your vocabulary result."
        : "Microphone access was blocked. You can allow it in your browser's address bar and press the button again, or skip the speaking test.", "warn");
      $("allow").disabled = false;
      return;
    }
    try {
      words = q.words || (await Api.quiz.words(2));
      q.words = words;                       // keep the issued words with the quiz, so a reload shows the same ones
      Api.quiz.set(q);
    } catch (e) {
      note($("intro-msg"), e.code === "invalid_quiz"
        ? "This quiz can no longer be used. Please start a new quiz."
        : (e.message || "Could not load the words."), "warn");
      stopStream();
      $("allow").disabled = false;
      return;
    }
    if (!words.length) return finish();
    $("intro").hidden = true;
    $("test").hidden = false;
    i = (q.pronunciation || []).length;     // continue after a reload
    if (i >= words.length) return finish();
    showWord();
  }

  /* ---------- one word (FR20) ---------- */
  function showWord() {
    const w = words[i];
    tries = 0; silent = 0; best = null;
    $("count").textContent = `Word ${i + 1} of ${words.length}`;
    $("level").textContent = "Level " + w.level;
    const bar = $("progress");
    bar.setAttribute("aria-valuemax", String(words.length));
    bar.setAttribute("aria-valuenow", String(i + 1));
    bar.firstElementChild.style.width = Math.round((100 * i) / words.length) + "%";
    $("word").textContent = w.word;
    showIpa();
    $("feedback").hidden = true;
    $("retry").hidden = true;
    $("next").hidden = true;
    $("skip-word").hidden = false;
    $("mic").disabled = false;
    status("Press the microphone, then say the word.");
  }
  function showIpa() {
    const w = words[i];
    $("ipa").textContent = ($("accent").value === "en-GB" ? w.ipa_uk : w.ipa_us) || "";
  }
  const play = (slow) => WordAudio.play(words[i], { accent: $("accent").value, slow });

  /* ---------- recording (FR21) ---------- */
  function drawWave() {
    const c = $("wave"), g = c.getContext("2d");
    const data = new Uint8Array(analyser.fftSize);
    const tick = () => {
      analyser.getByteTimeDomainData(data);
      g.clearRect(0, 0, c.width, c.height);
      g.fillStyle = "#0b7a75";
      const bars = 40, step = Math.floor(data.length / bars);
      for (let b = 0; b < bars; b++) {
        const v = Math.abs(data[b * step] - 128) / 128;           // 0..1 loudness at this moment
        const h = Math.max(3, v * c.height * 1.6);
        g.fillRect(b * (c.width / bars) + 1, (c.height - h) / 2, c.width / bars - 3, h);
      }
      raf = requestAnimationFrame(tick);
    };
    tick();
  }

  function recordingUI(on) {
    recording = on;
    $("mic").classList.toggle("listening", on);
    $("mic").setAttribute("aria-label", on ? "Stop recording" : "Start recording");
    $("wave").hidden = !on;
    const r = $("rec");
    r.replaceChildren();
    if (on) {
      const dot = document.createElement("span");
      dot.className = "rec-dot";
      r.append(dot, document.createTextNode("Recording… say the word"));
    }
    if (on && stream && window.AudioContext) {
      actx = new AudioContext();
      analyser = actx.createAnalyser();
      analyser.fftSize = 512;
      actx.createMediaStreamSource(stream).connect(analyser);
      drawWave();
    } else {
      cancelAnimationFrame(raf);
      if (actx) { actx.close().catch(() => {}); actx = null; }
    }
  }

  function record() {
    if (recording) { try { rec.stop(); } catch (e) { /* already stopped */ } return; }
    WordAudio.stop();
    $("feedback").hidden = true;
    let heard = null, error = null;
    rec = new SR();
    rec.lang = $("accent").value;
    rec.interimResults = false;
    rec.continuous = false;
    rec.maxAlternatives = 5;
    rec.onresult = (e) => { heard = Array.from(e.results[0]).map((a) => ({ transcript: a.transcript, confidence: a.confidence })); };
    rec.onerror = (e) => { error = e.error; };
    rec.onend = () => { clearTimeout(timer); recordingUI(false); handle(heard, error); };
    try { rec.start(); } catch (e) { return status("Could not start recording. Please try again."); }
    recordingUI(true);
    status("");
    timer = setTimeout(() => { try { rec.stop(); } catch (e) { /* ignore */ } }, MAX_MS);
  }

  /* ---------- result of one attempt (FR22, FR23) ---------- */
  function handle(heard, error) {
    if (error === "aborted") return status("Recording cancelled.");
    if (error === "not-allowed" || error === "service-not-allowed") {
      return status("Microphone or speech recognition is blocked. Allow it in your browser, or skip this word.");
    }
    if (error === "audio-capture") return status("No microphone was found. Check that it is plugged in, or skip this word.");
    if (error === "network") return status("Speech recognition needs an internet connection. Check it and try again.");
    const top = heard && heard[0];
    if (!heard || !top || !String(top.transcript || "").trim() || error === "no-speech") {
      silent++;
      return status(silent >= MAX_SILENT
        ? "Still no speech detected. Check your microphone, or press \"Skip this word\"."
        : "No speech detected, try again. Speak close to the microphone.");
    }
    if (top.confidence > 0 && top.confidence < MIN_CONFIDENCE) {
      return status("That was not clear (too noisy?). Try again in a quieter place.");   // does not use up a try
    }
    silent = 0;
    tries++;
    const r = Pron.evaluate(words[i].word, heard);
    if (!best || Pron.RANK[r.outcome] > Pron.RANK[best.outcome] ||
        (r.outcome === best.outcome && r.similarity > best.similarity)) best = r;   // keep the best attempt for this word
    feedback(r);
  }

  function feedback(r) {
    $("feedback").hidden = false;
    $("target").textContent = words[i].word;
    $("said").textContent = r.text || "(nothing)";
    $("score").textContent = Math.round(r.similarity * 100) + "%";
    const label = $("label");
    label.className = "badge fb-label " + r.outcome;
    label.textContent = { correct: "Correct", close: "Close", incorrect: "Incorrect" }[r.outcome];
    $("meter").firstElementChild.style.width = Math.round(r.similarity * 100) + "%";
    const left = MAX_TRIES - tries;
    const canRetry = r.outcome !== "correct" && left > 0;
    $("retry").hidden = !canRetry;
    $("next").hidden = false;
    $("next").textContent = i === words.length - 1 ? "Finish" : "Next word";
    $("skip-word").hidden = true;
    $("tries").textContent = r.outcome === "correct" ? "Well done!"
      : left > 0 ? `You can try again (${left} ${left === 1 ? "try" : "tries"} left). Press Listen to hear the word again.`
      : "That was your last try for this word.";
    status("");
    $("next").focus();
  }

  function nextWord(skipped) {
    q.pronunciation.push({ item_id: words[i].item_id, recognized_text: skipped || !best ? "" : best.text, tries: Math.max(1, tries) });
    Api.quiz.set(q);
    i++;
    if (i >= words.length) return finish();
    showWord();
  }

  /* ---------- save the attempt (FR27) with retry after network loss ---------- */
  async function finish() {
    stopStream();
    WordAudio.stop();
    $("intro").hidden = true;
    $("test").hidden = true;
    $("saving").hidden = false;
    $("saving-h").textContent = "Saving your results…";
    $("saving-msg").hidden = true;
    $("saving-actions").hidden = true;
    let last = null;
    for (let attempt = 0; attempt < 4; attempt++) {
      try {
        await Api.quiz.save();                      // same client_request_id every time, so a retry never doubles the attempt
        location.replace("results.html");
        return;
      } catch (e) {
        last = e;
        if (e.status && e.status < 500) break;      // a rejected request will not succeed on retry
        await new Promise((r) => setTimeout(r, 800 * (attempt + 1)));
      }
    }
    $("saving-h").textContent = "Your results could not be saved";
    note($("saving-msg"), last && last.code === "invalid_quiz"
      ? "This quiz was already submitted or has expired. Start a new quiz."
      : ((last && last.message) || "Please check your connection.") + " Your answers are kept on this page, so you can try again.", "error");
    $("saving-actions").hidden = false;
    if (last && last.code === "invalid_quiz") $("save-retry").hidden = true;
  }

  function stopStream() {
    recordingUI(false);
    if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
  }

  /* ---------- wiring ---------- */
  $("mic").addEventListener("click", record);
  $("listen").addEventListener("click", () => play(false));
  $("slow").addEventListener("click", () => play(true));
  $("accent").addEventListener("change", () => words.length && showIpa());
  $("retry").addEventListener("click", () => { $("feedback").hidden = true; $("retry").hidden = true; $("next").hidden = true; $("skip-word").hidden = false; status("Press the microphone and say the word again."); });
  $("next").addEventListener("click", () => nextWord(false));
  $("skip-word").addEventListener("click", () => nextWord(true));
  $("skip-test").addEventListener("click", () => finish());
  $("save-retry").addEventListener("click", finish);
  init();
})();
