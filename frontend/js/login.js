/* login.html – FR4 login, FR6 lockout message (Team 3) */
(() => {
  const f = document.getElementById("login-form");
  const msg = document.getElementById("form-msg");
  const q = new URLSearchParams(location.search);
  const notes = {
    reset: "Password updated. Log in with your new password.",
    deleted: "Your account and all its data have been deleted.",
    loggedout: "You have been logged out.",
    expired: "Please log in to continue.",
  };
  for (const k in notes) if (q.has(k)) Api.form.message(msg, notes[k], k === "expired" ? "warn" : "ok");

  // Already logged in? Go straight to the dashboard.
  if (!q.has("loggedout") && !q.has("deleted")) {
    Api.call("/api/auth/me").then(() => location.replace("dashboard.html")).catch(() => {});
  }

  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    Api.form.clear(f);
    const email = f.email.value.trim(), password = f.password.value;
    if (!email) Api.form.field("email", "Enter your email.");
    if (!password) Api.form.field("password", "Enter your password.");
    if (!email || !password) return Api.form.focusFirstError(f);
    Api.form.busy(f, true);
    try {
      await Api.call("/api/auth/login", "POST", { email, password });
      location.replace("dashboard.html");
    } catch (e) {
      Api.form.message(msg, e.message);         // "Invalid email or password." or the 15-minute lockout
      f.password.value = "";
      f.password.focus();
    } finally {
      Api.form.busy(f, false);
    }
  });
})();
