/* dashboard.html – greeting, latest level on the ladder, three most recent attempts (FR9, FR27) (Team 3) */
(async () => {
  const user = await Api.requireLogin().catch(() => null);
  if (!user) return;
  document.getElementById("hello").textContent = `Ready to find your level, ${user.email.split("@")[0]}?`;
  try {
    const { attempts } = await Api.call("/api/attempts");
    if (!attempts.length) return;                          // keep Team 2's empty-state text
    const box = document.getElementById("recent");
    box.replaceChildren(...attempts.slice(0, 3).map(AttemptView.row));
    const latest = attempts[0].cefr_estimate;
    const i = App.LEVELS.indexOf(latest);                  // -1 for "Below A1": ladder stays empty
    const ladder = document.querySelector(".hero ol.ladder");
    if (ladder) {
      if (i >= 0) App.ladder(ladder, i);
      const cap = ladder.nextElementSibling;
      if (cap && latest) cap.textContent = `Your latest level: ${latest}`;
    }
  } catch (e) {
    App.toast(e.message);
  }
})();
