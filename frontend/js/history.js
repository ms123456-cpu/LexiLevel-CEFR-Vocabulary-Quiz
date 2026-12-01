/* history.html – own attempts (FR9, FR27), CSV export, delete account with password (FR9) (Team 3) */
(async () => {
  const user = await Api.requireLogin().catch(() => null);
  if (!user) return;
  const list = document.getElementById("list");
  try {
    const { attempts } = await Api.call("/api/attempts");
    if (attempts.length) {
      list.replaceChildren(...attempts.map(AttemptView.row));
    } else {
      const p = document.createElement("p");
      p.className = "empty";
      p.textContent = "No attempts yet. Take the test and your results will be saved here.";
      list.replaceChildren(p);
      document.getElementById("export").hidden = true;
    }
  } catch (e) {
    App.toast(e.message);
  }

  const f = document.getElementById("delete-form");
  const msg = document.getElementById("delete-msg");
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    Api.form.clear(f);
    const password = f["del-password"].value;
    if (!password) { Api.form.field("del-password", "Enter your password to confirm."); return f["del-password"].focus(); }
    if (!f["del-sure"].checked) { Api.form.field("del-sure", "Tick the box to confirm."); return f["del-sure"].focus(); }
    Api.form.busy(f, true);
    try {
      await Api.call("/api/account", "DELETE", { password });
      sessionStorage.clear();
      location.replace("login.html?deleted=1");
    } catch (e) {
      Api.form.message(msg, e.message);       // "Password is incorrect. Account was not deleted."
      f["del-password"].value = "";
    } finally {
      Api.form.busy(f, false);
    }
  });
})();
