/* register.html – FR1 register, FR2 validation messages, privacy consent (Team 3) */
(() => {
  const f = document.getElementById("register-form");
  const msg = document.getElementById("form-msg");
  const inputFor = { email: "email", password: "password", password_confirm: "confirm", privacy_ack: "privacy" };

  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    Api.form.clear(f);
    const body = {
      email: f.email.value.trim(),
      password: f.password.value,
      password_confirm: f.confirm.value,
      privacy_ack: f.privacy.checked,
    };
    Api.form.busy(f, true);
    try {
      await Api.call("/api/auth/register", "POST", body);
      location.replace("dashboard.html");
    } catch (e) {
      if (e.fields && Object.keys(e.fields).length) {
        for (const [name, text] of Object.entries(e.fields)) Api.form.field(inputFor[name] || name, text);
        Api.form.message(msg, e.message);
        Api.form.focusFirstError(f);
      } else {
        Api.form.message(msg, e.message);       // e.g. 409 "An account with this email already exists…"
        if (e.status === 409) Api.form.field("email", "Use another email, or log in.");
      }
    } finally {
      Api.form.busy(f, false);
    }
  });
})();
