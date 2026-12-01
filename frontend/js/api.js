/* LexiLevel – connection to the Team 3 backend (written by Team 3).
   Load on every page AFTER common.js:  <script src="js/common.js"></script><script src="js/api.js"></script>

   Api.call(path, method, body)  -> JSON, or throws Error with .status, .code, .fields (field errors) and .message
   Api.requireLogin()           -> the logged-in user; sends the visitor to login.html if not logged in
   Api.logout()                 -> ends the session on the server and opens login.html
   Api.form                     -> helpers to show field errors and messages in Team 2's form styles
   Api.quiz                     -> keeps the quiz (quiz_token, answers, spoken words) between pages (Teams 4/5) */
(() => {
  let csrf = null;

  async function call(path, method = "GET", body) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (csrf && method !== "GET") headers["X-CSRF-Token"] = csrf;
    let r;
    try {
      r = await fetch(path, { method, headers, credentials: "same-origin",
                              body: body === undefined ? undefined : JSON.stringify(body) });
    } catch (e) {
      throw Object.assign(new Error("No connection to the server. Check your internet and try again."), { status: 0 });
    }
    const data = await r.json().catch(() => ({}));
    if (data && data.csrf_token) csrf = data.csrf_token;          // login, register and /me return it
    if (!r.ok) {
      const e = (data && data.error) || {};
      throw Object.assign(new Error(e.message || "Something went wrong. Please try again."),
                          { status: r.status, code: e.code, fields: e.fields || {} });
    }
    return data;
  }

  /* Header: show the email and make "Log out" end the session on the server (FR7). */
  function header(user) {
    const row = document.querySelector(".site-header .row");
    if (user && row && !row.querySelector(".user-name")) {
      const s = document.createElement("span");
      s.className = "user-name";
      s.textContent = user.email;
      row.insertBefore(s, row.firstChild);
    }
  }
  const out = document.querySelector('.site-header a.btn[href="login.html"]');
  if (out) {
    out.setAttribute("role", "button");
    out.addEventListener("click", (ev) => { ev.preventDefault(); logout(); });
  }

  async function requireLogin() {
    try {
      const user = (await call("/api/auth/me")).user;
      header(user);
      return user;
    } catch (e) {
      if (e.status === 401) location.replace("login.html?expired=1");
      throw e;
    }
  }

  async function logout() {
    try { await call("/api/auth/me"); await call("/api/auth/logout", "POST"); } catch (e) { /* already logged out */ }
    sessionStorage.clear();
    location.replace("login.html?loggedout=1");
  }

  /* Form helpers using Team 2's classes: .alert, .field-error, [aria-invalid] */
  const form = {
    clear(f) {
      f.querySelectorAll("[aria-invalid]").forEach((i) => i.removeAttribute("aria-invalid"));
      f.querySelectorAll(".field-error").forEach((p) => (p.textContent = ""));
      const m = f.querySelector(".alert");
      if (m) m.hidden = true;
    },
    field(inputId, msg) {
      const i = document.getElementById(inputId);
      const p = document.getElementById(inputId + "-error");
      if (i) { i.setAttribute("aria-invalid", "true"); i.setAttribute("aria-describedby", inputId + "-error"); }
      if (p) p.textContent = msg;
    },
    message(el, text, kind = "error") {
      el.className = "alert " + kind;
      el.textContent = text;
      el.hidden = false;
    },
    busy(f, on) {
      const b = f.querySelector('button[type="submit"]');
      if (b) b.disabled = on;
    },
    focusFirstError(f) {
      const i = f.querySelector('[aria-invalid="true"]');
      if (i) i.focus();
    },
  };

  /* Quiz state survives page changes (quiz.html -> speaking.html -> results.html) in sessionStorage. */
  const KEY = "lexilevel.quiz";
  const quiz = {
    get: () => JSON.parse(sessionStorage.getItem(KEY) || "null"),
    set: (q) => sessionStorage.setItem(KEY, JSON.stringify(q)),
    clear: () => sessionStorage.removeItem(KEY),
    async start(perLevel = 5, mode = "fixed") {
      const d = await call(`/api/quiz/items?per_level=${perLevel}`);
      const q = { quiz_token: d.quiz_token, items: d.items, mode, responses: [], pronunciation: [],
                  started_at: new Date().toISOString(),
                  client_request_id: "req-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10) };
      quiz.set(q);
      return q;
    },
    async words(perLevel = 1) {
      const q = quiz.get();
      const d = await call(`/api/pronunciation/items?per_level=${perLevel}&quiz_token=${encodeURIComponent(q.quiz_token)}`);
      q.words = d.items;
      quiz.set(q);
      return d.items;
    },
    async save(mode) {
      const q = quiz.get();
      mode = mode || q.mode || "fixed";
      const res = await call("/api/attempts", "POST", {
        mode, quiz_token: q.quiz_token, client_request_id: q.client_request_id, started_at: q.started_at,
        responses: q.responses, pronunciation: q.pronunciation });
      sessionStorage.setItem("lexilevel.result", JSON.stringify(res));
      quiz.clear();
      return res;
    },
  };

  window.Api = { call, requireLogin, logout, form, quiz };
})();
