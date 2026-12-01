/* reset-password.html – FR8: step 1 asks for the email, step 2 (link with ?token=) sets the new password (Team 3) */
(() => {
  const token = new URLSearchParams(location.search).get("token");
  const msg = document.getElementById("form-msg");
  const req = document.getElementById("request-form");
  const conf = document.getElementById("confirm-form");

  if (token) {
    req.hidden = true;
    conf.hidden = false;
    document.getElementById("reset-title").textContent = "Choose a new password";
    document.getElementById("reset-intro").textContent =
      "At least 10 characters, using 3 of: lowercase, uppercase, number, symbol.";
  }

  req.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    Api.form.clear(req);
    const email = req.email.value.trim();
    if (!email) { Api.form.field("email", "Enter your email."); return req.email.focus(); }
    Api.form.busy(req, true);
    try {
      const d = await Api.call("/api/auth/password-reset/request", "POST", { email });
      Api.form.message(msg, d.message + " The link works for 30 minutes.", "ok");
      req.hidden = true;
    } catch (e) {
      Api.form.message(msg, e.message);
    } finally {
      Api.form.busy(req, false);
    }
  });

  conf.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    Api.form.clear(conf);
    const pw = conf["new-password"].value, again = conf["new-confirm"].value;
    if (pw !== again) { Api.form.field("new-confirm", "Passwords do not match."); return conf["new-confirm"].focus(); }
    Api.form.busy(conf, true);
    try {
      await Api.call("/api/auth/password-reset/confirm", "POST", { token, new_password: pw });
      location.replace("login.html?reset=1");
    } catch (e) {
      if (e.fields && e.fields.new_password) Api.form.field("new-password", e.fields.new_password);
      Api.form.message(msg, e.message);       // e.g. "This reset link is invalid or has expired. Request a new one."
    } finally {
      Api.form.busy(conf, false);
    }
  });
})();
