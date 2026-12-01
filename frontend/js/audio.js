/* LexiLevel – "Listen" for one word (FR17, FR18) – Teams 4/5, sub-team C (Member 7).
   Uses the audio link from the word bank; if it cannot play, falls back to the browser's speech synthesis.
   WordAudio.play({ word, audio_us, audio_uk }, { accent: "en-US" | "en-GB", slow: true|false }) */
window.WordAudio = (() => {
  let current = null;

  function stop() {
    if (current) { current.pause(); current = null; }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  }

  function play(entry, { accent = "en-US", slow = false } = {}) {
    stop();
    return new Promise((resolve) => {
      const url = accent === "en-GB" ? entry.audio_uk : entry.audio_us;
      const fallback = () => App.speak(entry.word, { lang: accent, rate: slow ? 0.6 : 0.9 }).then(resolve);
      if (!url) return fallback();
      const a = new Audio(url);
      current = a;
      a.playbackRate = slow ? 0.75 : 1;           // slow play = 0.75x
      a.onended = () => resolve(true);
      a.onerror = fallback;
      a.play().catch(fallback);
    });
  }

  return { play, stop };
})();
