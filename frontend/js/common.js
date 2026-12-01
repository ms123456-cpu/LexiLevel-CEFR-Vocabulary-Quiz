/* LexiLevel – shared UI helpers */
(() => {
  const LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"];
  const page = document.body.dataset.page;

  /* Escape text before putting it into HTML */
  const esc = (s) =>
    String(s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[c]));

  /* Small pop-up message at the bottom of the screen */
  function toast(msg, ms = 3500) {
    let t = document.getElementById("toast");
    if (!t) {
      t = document.createElement("div");
      t.id = "toast";
      t.setAttribute("role", "status");
      document.body.append(t);
    }
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(t._h);
    t._h = setTimeout(() => (t.hidden = true), ms);
  }

  /* Text-to-speech: speak("eat", { lang: "en-GB", rate: 0.8 }) */
  function speak(text, { lang = "en-US", rate = 0.9 } = {}) {
    return new Promise((resolve) => {
      if (!("speechSynthesis" in window)) {
        toast("Audio isn't supported in this browser.");
        return resolve(false);
      }
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang;
      u.rate = rate;
      const v = speechSynthesis.getVoices().find((x) => x.lang.replace("_", "-") === lang);
      if (v) u.voice = v;
      u.onend = () => resolve(true);
      u.onerror = () => {
        toast("Couldn't play audio. Check your volume and try again.");
        resolve(false);
      };
      speechSynthesis.speak(u);
    });
  }

  /* A1–C2 step graphic: <ol data-ladder="0..5 | all | none"></ol> */
  function ladder(el, current, cls = "") {
    el.className = `ladder ${cls}`.trim();
    el.setAttribute("aria-hidden", "true");
    el.innerHTML = LEVELS.map(
      (l, i) =>
        `<li style="--i:${i}" class="${i < current ? "done" : i === current ? "current" : ""}">${l}</li>`
    ).join("");
  }

  /* Header shown on every page that has <div id="site-header"></div> */
  const host = document.getElementById("site-header");
  if (host) {
    const link = (id, href, label) =>
      `<a href="${href}"${page === id ? ' aria-current="page"' : ""}>${label}</a>`;

    host.outerHTML = `
      <header class="site-header">
        <div class="container bar">
          <a class="logo" href="dashboard.html">
            <span class="logo-mark" aria-hidden="true"></span>
            <span class="word">LexiLevel</span>
          </a>
          <div class="row">
            <nav class="main-nav" aria-label="Main">
              ${link("dashboard", "dashboard.html", "Dashboard")}
              ${link("history", "history.html", "History")}
            </nav>
            <a class="btn btn-ghost" href="login.html">Log out</a>
          </div>
        </div>
      </header>`;
  }

  /* Draw every ladder on the page */
  document.querySelectorAll("[data-ladder]").forEach((el) => {
    const v = el.dataset.ladder;
    ladder(el, v === "all" ? 5 : v === "none" ? -1 : +v, el.dataset.ladderClass || "");
  });

  window.App = { LEVELS, esc, toast, speak, ladder };
})();