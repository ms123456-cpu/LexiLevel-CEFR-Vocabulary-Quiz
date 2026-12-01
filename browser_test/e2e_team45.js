/* Team 4/5 browser end-to-end test: register -> quiz (fixed and adaptive) -> speaking -> results -> history, in real Chrome.
   Optional - needs Node.js and Playwright (see e2e_browser_test.js for setup). Run with the server started on an EMPTY database:
       window 1:  python app.py
       window 2:  node browser_test/e2e_team45.js
   The microphone and speech recogniser are replaced by a fake in the page, so no real voice is needed.
   Screenshots are written to e2e45_screenshots/. */
const { chromium } = require('playwright');
const fs = require('fs');
const B = process.env.BASE || 'http://127.0.0.1:5000/';
fs.mkdirSync('e2e45_screenshots', { recursive: true });
const R = [];
const ok = (id, name, pass, detail = '') => { R.push({ id, name, pass: !!pass }); console.log(`${pass ? 'PASS' : 'FAIL'} ${id} ${name}${detail ? ' -> ' + detail : ''}`); };
const text = async (p, sel) => ((await p.locator(sel).first().textContent()) || '').trim();

/* Fake microphone-driven speech recogniser. window.__say decides what it "hears" for the word on screen:
   'right' (the word), 'close' (word + "d"), 'wrong' (a different word), 'silent' (no speech). */
function fakeSpeech() {
  window.SpeechRecognition = window.webkitSpeechRecognition = class {
    start() {
      setTimeout(() => {
        const word = document.getElementById('word').textContent;
        const mode = window.__say || 'right';
        if (mode === 'silent') { this.onerror && this.onerror({ error: 'no-speech' }); }
        else {
          const heard = mode === 'right' ? word : mode === 'close' ? word + 'd' : 'banana split';
          this.onresult && this.onresult({ results: [[{ transcript: heard, confidence: 0.9 }]] });
        }
        this.onend && this.onend();
      }, 250);
    }
    stop() {}
  };
}

(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
  const ctx = await b.newContext({ viewport: { width: 1100, height: 900 }, permissions: ['microphone'] });
  await ctx.addInitScript(fakeSpeech);
  const p = await ctx.newPage();
  const problems = [];
  p.on('console', (m) => { if (/Content Security Policy|Refused to/.test(m.text())) problems.push(m.text()); });
  p.on('pageerror', (e) => problems.push('JS error: ' + e.message));

  /* register */
  await p.goto(B + 'register.html');
  await p.fill('#email', 'quiz.learner@example.com'); await p.fill('#password', 'Tree!Lamp#4521'); await p.fill('#confirm', 'Tree!Lamp#4521'); await p.check('#privacy');
  await Promise.all([p.waitForURL('**/dashboard.html'), p.click('button[type=submit]')]);

  /* ---------- FIXED MODE ---------- */
  await p.goto(B + 'quiz.html');
  ok('Q01', 'FR11 start screen shows instructions, duration and both modes',
    (await text(p, '#start')).includes('10 to 15 minutes') && (await p.locator('input[name=mode]').count()) === 2);
  await p.screenshot({ path: 'e2e45_screenshots/01_start.png' });
  await p.click('#start-btn');
  await p.waitForSelector('#quiz-body:not([hidden])');
  ok('Q02', 'FR14 first question: counter "Question 1 of 36", progress bar, 4 options',
    (await text(p, '#qCount')) === 'Question 1 of 36' && (await p.getAttribute('#progress', 'aria-valuemax')) === '36' && (await p.locator('#options input').count()) === 4);
  await p.screenshot({ path: 'e2e45_screenshots/02_question.png' });

  // keyboard: press 2, Enter -> next question
  await p.keyboard.press('2');
  ok('Q03', 'keyboard "2" selects option B and enables Next', (await p.locator('#options input:checked').getAttribute('value')) === 'B' && !(await p.isDisabled('#next')));
  await p.keyboard.press('Enter');
  await p.waitForFunction(() => document.getElementById('qCount').textContent.startsWith('Question 2 '));
  ok('Q04', 'Enter moves to question 2 and clears the selection', (await p.locator('#options input:checked').count()) === 0);

  // I don't know = key 0; then answer the rest alternating options; remember a Listen question
  await p.keyboard.press('0');
  await p.waitForFunction(() => document.getElementById('qCount').textContent.startsWith('Question 3 '));
  let listenSeen = false, ipaSeen = '';
  for (let n = 3; n <= 36; n++) {
    if (!listenSeen && !(await p.locator('#listen-row').isHidden())) { listenSeen = true; ipaSeen = await text(p, '#ipa'); await p.screenshot({ path: 'e2e45_screenshots/03_listen_question.png' }); }
    await p.keyboard.press(String(((n * 7) % 4) + 1));
    await p.keyboard.press('Enter');
    if (n < 36) await p.waitForFunction((k) => document.getElementById('qCount').textContent.startsWith('Question ' + (k + 1) + ' '), n);
  }
  ok('Q05', 'FR17/18 Listen button and IPA appear on word questions', listenSeen && /\//.test(ipaSeen), ipaSeen);
  await p.waitForURL('**/speaking.html');
  ok('Q06', 'after question 36 the speaking test opens', true);

  /* ---------- SPEAKING ---------- */
  ok('S01', 'FR19 microphone explanation and a no-microphone route are shown',
    (await text(p, '#intro')).includes('does not record or store your voice') && !(await p.isHidden('#skip-intro')));
  await p.screenshot({ path: 'e2e45_screenshots/04_speaking_intro.png' });
  await p.click('#allow');
  await p.waitForSelector('#test:not([hidden])');
  ok('S02', 'FR20 word and IPA are shown, 12 words in total', (await text(p, '#count')) === 'Word 1 of 12' && (await text(p, '#word')).length > 0 && (await text(p, '#ipa')).includes('/'));
  // word 1: silence -> message, no try used; then right
  await p.evaluate(() => (window.__say = 'silent'));
  await p.click('#mic');
  await p.waitForFunction(() => /No speech detected/.test(document.getElementById('status').textContent));
  ok('S03', 'FR21 silence shows "No speech detected, try again"', true);
  await p.evaluate(() => (window.__say = 'right'));
  await p.click('#mic');
  await p.waitForSelector('#feedback:not([hidden])');
  const fb1 = { label: await text(p, '#label'), score: await text(p, '#score'), target: await text(p, '#target'), said: await text(p, '#said') };
  ok('S04', 'FR22 correct word: Correct 100%, target and heard shown', fb1.label === 'Correct' && fb1.score === '100%' && fb1.target === fb1.said, JSON.stringify(fb1));
  await p.screenshot({ path: 'e2e45_screenshots/05_feedback_correct.png' });
  await p.click('#next');
  // word 2: wrong twice (retry allowed), third time wrong -> no more retries
  await p.evaluate(() => (window.__say = 'wrong'));
  await p.click('#mic'); await p.waitForSelector('#feedback:not([hidden])');
  ok('S05', 'FR22 wrong word: Incorrect, retry offered', (await text(p, '#label')) === 'Incorrect' && !(await p.isHidden('#retry')));
  await p.screenshot({ path: 'e2e45_screenshots/06_feedback_incorrect.png' });
  await p.click('#retry'); await p.click('#mic'); await p.waitForSelector('#feedback:not([hidden])');
  await p.click('#retry'); await p.click('#mic'); await p.waitForSelector('#feedback:not([hidden])');
  ok('S06', 'FR23 at most 2 retries: after the third try "Try again" is gone', (await p.isHidden('#retry')) && (await text(p, '#tries')).includes('last try'));
  await p.click('#next');
  // word 3: close
  await p.evaluate(() => (window.__say = 'close'));
  await p.click('#mic'); await p.waitForSelector('#feedback:not([hidden])');
  const closeLabel = await text(p, '#label');
  ok('S07', 'a near miss is labelled Close (or Incorrect for a short word)', ['Close', 'Incorrect'].includes(closeLabel), closeLabel);
  await p.click('#next');
  // words 4-12: say them right
  await p.evaluate(() => (window.__say = 'right'));
  for (let n = 4; n <= 12; n++) {
    await p.click('#mic'); await p.waitForSelector('#feedback:not([hidden])');
    await p.click('#next');
  }
  await p.waitForURL('**/results.html');

  /* ---------- RESULTS ---------- */
  await p.waitForSelector('#content:not([hidden])');
  const level = await text(p, '#level');
  const vocab = await text(p, '#vocab'), speak = await text(p, '#speak');
  ok('R01', 'FR26 level badge is one of A1..C2 / < A1', /^(< A1|A1|A2|B1|B2|C1|C2)$/.test(level), level);
  ok('R02', 'FR25 vocabulary score and pronunciation score are shown separately', /%$/.test(vocab) && /%$/.test(speak) && vocab !== undefined, `vocab ${vocab}, speaking ${speak}`);
  ok('R03', 'FR26 six per-level rows with counts', (await p.locator('#by-level .level-row').count()) === 6 && (await text(p, '#by-level')).includes('/6'));
  const missedRows = await p.locator('#missed tbody tr').count();
  ok('R04', 'FR26 missed words are listed with the correct answers', missedRows > 0 && (await p.locator('#missed tbody tr:first-child td.ok-text').textContent()).trim().length > 0, `${missedRows} rows`);
  ok('R05', 'FR24 pronunciation per level and per word, with practice words', (await p.locator('#say-list .pron-group').count()) === 6 && (await text(p, '#say-summary')).startsWith('Overall'));
  ok('R06', 'FR26 recommendation with next level and validity note', (await p.locator('#tips li').count()) >= 3 && (await text(p, '#validity')).includes('approximate'));
  await p.screenshot({ path: 'e2e45_screenshots/07_results.png', fullPage: true });

  /* ---------- HISTORY (FR27) ---------- */
  await p.click('nav a[href="history.html"]');
  await p.waitForSelector('#list .attempt');
  const row1 = await text(p, '#list .attempt');
  ok('H01', 'FR27 the attempt appears in history with mode and pronunciation score', row1.includes('fixed mode') && /Speaking \d+%/.test(row1.replace(/\s+/g, ' ')), row1.replace(/\s+/g, ' '));

  /* ---------- ADAPTIVE MODE, speaking skipped ---------- */
  await p.goto(B + 'quiz.html');
  await p.check('input[name=mode][value=adaptive]');
  await p.click('#start-btn');
  await p.waitForSelector('#quiz-body:not([hidden])');
  ok('A01', 'adaptive starts at level B1', (await text(p, '#qLevel')) === 'Level B1' && (await text(p, '#qCount')).includes('up to 30'));
  let asked = 0, levels = [];
  while (asked < 40) {
    if (p.url().includes('speaking.html')) break;
    levels.push((await text(p, '#qLevel')).replace('Level ', ''));
    await p.keyboard.press(asked % 3 === 0 ? '1' : '3');
    await p.keyboard.press('Enter');
    asked++;
    await p.waitForTimeout(150);
  }
  await p.waitForURL('**/speaking.html');
  ok('A02', 'adaptive stops by itself (10 to 30 questions)', asked >= 10 && asked <= 30, `${asked} questions, levels ${levels.join(' ')}`);
  await p.click('#skip-intro');
  await p.waitForURL('**/results.html');
  await p.waitForSelector('#content:not([hidden])');
  ok('A03', 'FR25 skipping the speaking test: "Skipped" and an explanation, level still shown',
    (await text(p, '#speak')) === 'Skipped' && (await text(p, '#say-summary')).includes('skipped') && /^(< A1|A1|A2|B1|B2|C1|C2)$/.test(await text(p, '#level')));
  await p.screenshot({ path: 'e2e45_screenshots/08_results_skipped.png', fullPage: true });

  /* ---------- no microphone / permission denied ---------- */
  const ctx2 = await b.newContext({ viewport: { width: 420, height: 800 }, permissions: [] });   // phone size, microphone NOT granted
  await ctx2.addInitScript(fakeSpeech);
  await ctx2.addInitScript(() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error('denied'), { name: 'NotAllowedError' })); });
  const p2 = await ctx2.newPage();
  await p2.goto(B + 'login.html');
  await p2.fill('#email', 'quiz.learner@example.com'); await p2.fill('#password', 'Tree!Lamp#4521');
  await Promise.all([p2.waitForURL('**/dashboard.html'), p2.click('button[type=submit]')]);
  await p2.goto(B + 'quiz.html'); await p2.click('#start-btn'); await p2.waitForSelector('#quiz-body:not([hidden])');
  await p2.screenshot({ path: 'e2e45_screenshots/09_phone_question.png' });
  for (let n = 0; n < 36; n++) { await p2.keyboard.press('1'); await p2.keyboard.press('Enter'); await p2.waitForTimeout(80); }
  await p2.waitForURL('**/speaking.html');
  await p2.click('#allow');
  await p2.waitForSelector('#intro-msg:not([hidden])');
  ok('D01', 'FR19 microphone denied: friendly message and the skip route still works', (await text(p2, '#intro-msg')).includes('blocked') && !(await p2.isHidden('#skip-intro')));
  await p2.screenshot({ path: 'e2e45_screenshots/10_phone_mic_denied.png' });
  await Promise.all([p2.waitForURL('**/results.html'), p2.click('#skip-intro')]);
  await p2.waitForSelector('#content:not([hidden])');
  await p2.screenshot({ path: 'e2e45_screenshots/11_phone_results.png', fullPage: true });
  ok('D02', 'phone layout: results page does not scroll sideways', await p2.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));

  ok('X01', 'no Content-Security-Policy violations or script errors on any page', problems.length === 0, problems.slice(0, 3).join(' | '));
  const failed = R.filter((r) => !r.pass).length;
  fs.writeFileSync('e2e45_screenshots/results.json', JSON.stringify(R, null, 2));
  console.log(`\n${R.length - failed}/${R.length} passed`);
  await b.close();
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error('TEST CRASHED', e); process.exit(2); });
