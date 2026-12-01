/* Team 3 browser end-to-end test: every Team 3 page in real Chrome (17 checks).
   Optional - needs Node.js. One-time setup in this folder:
       npm install playwright
       npx playwright install chromium
   Run (two windows, both inside 1_Code_and_Tests):
       window 1:  python app.py > server.log 2>&1        (server must start with an EMPTY database: delete cefr_quiz.db first)
       window 2:  node browser_test/e2e_browser_test.js
   Screenshots and results.json are written to e2e_screenshots/.
   The reset test reads the e-mail that dev mode prints into server.log. */
const LOG = process.env.SERVER_LOG || 'server.log';
const { chromium } = require('playwright');
const fs = require('fs');
const B = 'http://127.0.0.1:5000/';
const R = [];
fs.mkdirSync('e2e_screenshots', { recursive: true });
const ok = (id, name, pass, detail) => { R.push({ id, name, pass: !!pass, detail }); console.log(`${pass ? 'PASS' : 'FAIL'} ${id} ${name} -> ${detail}`); };
const text = async (p, sel) => ((await p.locator(sel).first().textContent()) || '').trim();
(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await b.newContext({ viewport: { width: 1200, height: 860 }, acceptDownloads: true });
  const p = await ctx.newPage();
  const problems = [];
  p.on('console', m => { if (m.type() === 'error' && !/fonts\.g|ERR_|Failed to load resource/.test(m.text())) problems.push(m.text()); if (/Content Security Policy|Refused/.test(m.text())) problems.push(m.text()); });
  p.on('pageerror', e => problems.push('JS error: ' + e.message));
  const EMAIL = 'learner.one@example.com', PW = 'Tree!Lamp#4521', PW2 = 'River!Stone#77';

  // E2E-01 register: empty form shows a message per field
  await p.goto(B + 'register.html');
  await p.click('button[type=submit]');
  await p.waitForSelector('#form-msg:not([hidden])');
  const errs = { email: await text(p, '#email-error'), password: await text(p, '#password-error'), privacy: await text(p, '#privacy-error') };
  await p.screenshot({ path: 'e2e_screenshots/01_register_errors.png' });
  ok('E2E-01', 'Register with empty form shows a message under each field', errs.email && errs.password && errs.privacy, JSON.stringify(errs));

  // E2E-02 weak password + mismatch
  await p.fill('#email', EMAIL); await p.fill('#password', 'short1'); await p.fill('#confirm', 'other1'); await p.check('#privacy');
  await p.click('button[type=submit]'); await p.waitForTimeout(400);
  ok('E2E-02', 'Short password and mismatched confirmation are explained', (await text(p, '#password-error')).includes('10') && (await text(p, '#confirm-error')).includes('match'),
     `${await text(p, '#password-error')} | ${await text(p, '#confirm-error')}`);

  // E2E-03 valid registration -> dashboard, greeting, email in header
  await p.fill('#password', PW); await p.fill('#confirm', PW);
  await Promise.all([p.waitForURL('**/dashboard.html'), p.click('button[type=submit]')]);
  await p.waitForSelector('.user-name');
  ok('E2E-03', 'Valid registration opens the dashboard; header shows the email', (await text(p, '.user-name')) === EMAIL,
     `${await text(p, '#hello')} | header: ${await text(p, '.user-name')}`);

  // E2E-04 duplicate email
  const p2 = await (await b.newContext()).newPage();
  await p2.goto(B + 'register.html');
  await p2.fill('#email', EMAIL.toUpperCase()); await p2.fill('#password', PW); await p2.fill('#confirm', PW); await p2.check('#privacy');
  await p2.click('button[type=submit]'); await p2.waitForSelector('#form-msg:not([hidden])');
  ok('E2E-04', 'Registering the same email again is refused', (await text(p2, '#form-msg')).includes('already exists'), await text(p2, '#form-msg'));

  // E2E-05 a finished quiz (Teams 4/5 flow simulated through Api.quiz) shows on dashboard and ladder
  await p.evaluate(async () => {
    const q = await Api.quiz.start(1); const w = await Api.quiz.words(1);
    const s = Api.quiz.get();
    s.responses = s.items.map(i => ({ item_id: i.item_id, selected_option: 'A' }));
    s.pronunciation = w.map(x => ({ item_id: x.item_id, recognized_text: x.word }));
    Api.quiz.set(s); await Api.quiz.save();
  });
  await p.reload(); await p.waitForSelector('#recent .attempt');
  await p.screenshot({ path: 'e2e_screenshots/05_dashboard.png' });
  ok('E2E-05', 'Saved attempt appears in Recent attempts and the latest level is shown', (await p.locator('#recent .attempt').count()) === 1 && (await text(p, '.hero ol.ladder + p')).startsWith('Your latest level'),
     `rows=${await p.locator('#recent .attempt').count()}; ladder caption: ${await text(p, '.hero ol.ladder + p')}`);

  // E2E-06 history page lists it
  await p.click('nav a[href="history.html"]'); await p.waitForSelector('#list .attempt');
  await p.screenshot({ path: 'e2e_screenshots/06_history.png', fullPage: true });
  ok('E2E-06', 'History lists the saved attempt with date, level and scores', (await p.locator('#list .attempt').count()) === 1, (await text(p, '#list .attempt')).replace(/\s+/g, ' '));

  // E2E-07 CSV download
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('#export')]);
  const csv = fs.readFileSync(await dl.path(), 'utf8').split('\n');
  ok('E2E-07', 'Download my results (CSV) gives a file with a header and one row', csv[0].startsWith('date,mode') && csv.filter(l => l.trim()).length === 2, `${dl.suggestedFilename()}: ${csv[0]}`);

  // E2E-08 log out from header, then protected page is closed
  await Promise.all([p.waitForURL('**/login.html?loggedout=1'), p.click('.site-header a.btn')]);
  const outMsg = await text(p, '#form-msg');
  await p.goto(B + 'history.html'); await p.waitForURL('**/login.html?expired=1');
  ok('E2E-08', 'Log out ends the session; History then sends you to login', outMsg.includes('logged out'), `${outMsg} | after: ${p.url().replace(B, '')}`);

  // E2E-09 Teams 4/5 pages are closed when logged out
  await p.goto(B + 'quiz.html'); await p.waitForURL('**/login.html?expired=1');
  ok('E2E-09', 'Quiz page sends a logged-out visitor to login', p.url().includes('login.html'), p.url().replace(B, ''));

  // E2E-10 wrong password message
  await p.fill('#email', EMAIL); await p.fill('#password', 'Wrong!Pass#11');
  await p.click('button[type=submit]'); await p.waitForTimeout(500);
  ok('E2E-10', 'Wrong password shows a general error and clears the password box', (await text(p, '#form-msg')) === 'Invalid email or password.' && (await p.inputValue('#password')) === '', await text(p, '#form-msg'));

  // E2E-11 correct login
  await p.fill('#password', PW);
  await Promise.all([p.waitForURL('**/dashboard.html'), p.click('button[type=submit]')]);
  ok('E2E-11', 'Correct password logs in', p.url().endsWith('dashboard.html'), p.url().replace(B, ''));

  // E2E-12 lockout message (separate account)
  const p3 = await (await b.newContext()).newPage();
  await p3.goto(B + 'register.html');
  await p3.fill('#email', 'locked.user@example.com'); await p3.fill('#password', PW); await p3.fill('#confirm', PW); await p3.check('#privacy');
  await Promise.all([p3.waitForURL('**/dashboard.html'), p3.click('button[type=submit]')]);
  await Promise.all([p3.waitForURL('**/login.html?loggedout=1'), p3.click('.site-header a.btn')]);
  for (let i = 0; i < 5; i++) { await p3.fill('#email', 'locked.user@example.com'); await p3.fill('#password', 'Bad!Guess#' + i); await p3.click('button[type=submit]'); await p3.waitForTimeout(300); }
  await p3.fill('#email', 'locked.user@example.com'); await p3.fill('#password', PW); await p3.click('button[type=submit]'); await p3.waitForTimeout(500);
  await p3.screenshot({ path: 'e2e_screenshots/12_lockout.png' });
  ok('E2E-12', 'After 5 wrong passwords, even the right one is blocked for 15 minutes', (await text(p3, '#form-msg')).includes('Too many failed attempts'), await text(p3, '#form-msg'));

  // E2E-13 reset password: request, open printed link, set new password, log in
  const p4 = await (await b.newContext()).newPage();
  await p4.goto(B + 'reset-password.html');
  await p4.fill('#email', EMAIL); await p4.click('button[type=submit]'); await p4.waitForSelector('#form-msg:not([hidden])');
  const reqMsg = await text(p4, '#form-msg');
  await p4.waitForTimeout(300);
  const log = fs.readFileSync(LOG, 'utf8');
  const link = [...log.matchAll(/http:\/\/127\.0\.0\.1:5000\/reset-password\.html\?token=[\w-]+/g)].pop()[0];
  await p4.goto(link);
  const title = await text(p4, '#reset-title');
  await p4.fill('#new-password', PW2); await p4.fill('#new-confirm', PW2);
  await p4.screenshot({ path: 'e2e_screenshots/13_reset_new_password.png' });
  await Promise.all([p4.waitForURL('**/login.html?reset=1'), p4.click('#confirm-form button[type=submit]')]);
  const resetNote = await text(p4, '#form-msg');
  const oldSession = await p.evaluate(async () => (await fetch('/api/auth/me')).status);
  await p4.fill('#email', EMAIL); await p4.fill('#password', PW2);
  await Promise.all([p4.waitForURL('**/dashboard.html'), p4.click('button[type=submit]')]);
  ok('E2E-13', 'Reset: request, open e-mailed link, set new password, log in with it; old session ended',
     reqMsg.includes('If an account exists') && title === 'Choose a new password' && resetNote.includes('Password updated') && oldSession === 401,
     `request: "${reqMsg.slice(0, 60)}…" | page: ${title} | ${resetNote} | old session /me=${oldSession}`);

  // E2E-14 used/invalid link
  await p4.goto(link); await p4.fill('#new-password', 'Another!Pw#88'); await p4.fill('#new-confirm', 'Another!Pw#88');
  await p4.click('#confirm-form button[type=submit]'); await p4.waitForSelector('#form-msg:not([hidden])');
  ok('E2E-14', 'Using the same reset link twice is refused', (await text(p4, '#form-msg')).includes('invalid or has expired'), await text(p4, '#form-msg'));

  // E2E-15 delete account: wrong password, then correct
  await p4.goto(B + 'history.html'); await p4.waitForSelector('#list .attempt');
  await p4.fill('#del-password', 'nope'); await p4.check('#del-sure'); await p4.click('#delete-form button[type=submit]');
  await p4.waitForSelector('#delete-msg:not([hidden])');
  const wrongDel = await text(p4, '#delete-msg');
  await p4.fill('#del-password', PW2);
  await Promise.all([p4.waitForURL('**/login.html?deleted=1'), p4.click('#delete-form button[type=submit]')]);
  const delNote = await text(p4, '#form-msg');
  await p4.fill('#email', EMAIL); await p4.fill('#password', PW2); await p4.click('button[type=submit]'); await p4.waitForTimeout(500);
  ok('E2E-15', 'Delete account: wrong password refused; correct password deletes; login no longer works',
     wrongDel.includes('incorrect') && delNote.includes('deleted') && (await text(p4, '#form-msg')) === 'Invalid email or password.',
     `${wrongDel} | ${delNote} | login after: ${await text(p4, '#form-msg')}`);

  // E2E-16 privacy notice + answers file not reachable
  await p4.goto(B + 'privacy.html');
  const priv = await text(p4, 'h1');
  const dataStatus = await p4.evaluate(async () => (await fetch('/data/A1.json')).status);
  ok('E2E-16', 'Privacy notice page opens; word-bank answers file is not reachable', priv === 'Privacy notice' && dataStatus === 404, `${priv} | /data/A1.json -> ${dataStatus}`);

  // E2E-17 no JS errors or CSP blocks on any page
  ok('E2E-17', 'No JavaScript errors or Content-Security-Policy blocks on any page', problems.length === 0, problems.length ? problems.slice(0, 3).join(' | ') : 'none');

  fs.writeFileSync('e2e_screenshots/results.json', JSON.stringify(R, null, 1));
  console.log(`\n${R.filter(r => r.pass).length}/${R.length} browser checks passed`);
  await b.close();
})().catch(e => { console.error('SCRIPT ERROR', e); process.exit(1); });
