// Opens web/index.html in the installed Chrome and uses it like a person: node web/tests/page.mjs [folder for pictures]
import { spawn } from 'node:child_process'; import { mkdtempSync, rmSync, writeFileSync, readFileSync, existsSync } from 'node:fs'; import { createServer } from 'node:http'; import { tmpdir } from 'node:os'; import { join } from 'node:path';
import { zip, chatgpt } from './make.mjs';
const out = process.argv[2], part = process.argv[3] || 'all', tmp = mkdtempSync(join(tmpdir(), 'page-')), html = readFileSync(new URL('../index.html', import.meta.url));
const server = createServer((q, r) => { if (q.url !== '/') { r.writeHead(404); return r.end(); } r.writeHead(200, { 'content-type': 'text/html' }); r.end(html); }).listen(0, '127.0.0.1'); await new Promise(r => server.once('listening', r));
const url = `http://127.0.0.1:${server.address().port}/`, bin = process.env.CHROME || ['/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser'].find(existsSync);
const chrome = spawn(bin, ['--headless=new', '--remote-debugging-port=0', '--no-first-run', '--disable-extensions', '--disable-background-networking', '--user-data-dir=' + join(tmp, 'profile'), ...(process.env.CI ? ['--no-sandbox'] : []), 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
const ws = await new Promise((ok, no) => { let s = ''; chrome.stderr.on('data', d => { s += d; const m = s.match(/ws:\/\/\S+/); if (m) ok(m[0]); }); setTimeout(() => no(new Error('Chrome did not start')), 40000); });
const nap = ms => new Promise(r => setTimeout(r, ms)); let tab; for (let i = 0; i < 50 && !tab; i++) { tab = (await (await fetch(`http://127.0.0.1:${new URL(ws).port}/json`)).json()).find(t => t.type === 'page'); await nap(50); }
const sock = new WebSocket(tab.webSocketDebuggerUrl); await new Promise(r => sock.onopen = r);
let n = 0; const wait = new Map(), errors = [], asked = [];
sock.onmessage = m => { const d = JSON.parse(m.data); if (d.id) { wait.get(d.id)(d); wait.delete(d.id); } else if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); else if (d.method === 'Network.requestWillBeSent') asked.push(d.params.request.url); };
const cdp = (method, params = {}) => new Promise(r => { wait.set(++n, r); sock.send(JSON.stringify({ id: n, method, params })); });
const js = async e => { const r = await cdp('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true, userGesture: true }); if (r.result.exceptionDetails) errors.push('in the test: ' + e.slice(0, 90) + ' ' + r.result.exceptionDetails.exception?.description); return r.result.result?.value; };
const until = async (e, ms = 30000) => { for (const end = Date.now() + ms; Date.now() < end; await nap(60)) if (await js(e)) return true; errors.push('waited in vain for ' + e); return false; };
const size = (width, height) => cdp('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width < 500 }), theme = v => cdp('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: v }, { name: 'prefers-reduced-motion', value: 'reduce' }] });
const shot = async (name, full) => { if (!out) return; if (full) { const w = await js('innerWidth'); await size(w, await js('document.documentElement.scrollHeight')); await nap(300); } const r = await cdp('Page.captureScreenshot', { format: 'jpeg', quality: 80 }); writeFileSync(join(out, name + '.jpg'), Buffer.from(r.result.data, 'base64')); };
const go = async () => { await cdp('Page.navigate', { url }); await until("document.querySelectorAll('details.chat').length > 0"); };
const give = async (name, data) => { const f = join(tmp, name); writeFileSync(f, data); const { result: { result: { objectId } } } = await cdp('Runtime.evaluate', { expression: "document.getElementById('file')" }); await cdp('DOM.setFileInputFiles', { files: [f], objectId }); };
const T = id => `document.getElementById('${id}').textContent`, ask = async q => { await js(`(() => { const q = document.getElementById('q'); q.value = ${JSON.stringify(q)}; document.getElementById('form').requestSubmit(); })()`); await until(`${T('fh')}.includes(${JSON.stringify(q)})`); };
const results = [], ok = (name, pass, info = '') => { results.push([pass, name, info]); console.log(`${pass ? 'ok  ' : 'FAIL'} ${name}${info !== '' ? ' | ' + info : ''}`); };
const end = code => { sock.close(); chrome.kill(); server.close(); setTimeout(() => { rmSync(tmp, { recursive: true, force: true }); process.exit(code); }, 400); }; process.on('SIGTERM', () => { console.log('Stopped. Problems so far:\n' + errors.join('\n')); end(1); });
await cdp('Page.enable'); await cdp('Emulation.setScrollbarsHidden', { hidden: true }); await cdp('Emulation.setFocusEmulationEnabled', { enabled: true }); await cdp('Runtime.enable'); await cdp('Network.enable'); await cdp('DOM.enable'); await cdp('Browser.grantPermissions', { permissions: ['clipboardReadWrite', 'clipboardSanitizedWrite'], origin: url.slice(0, -1) });
const LONG = 'This is how you can plan it.\n\n1. Train - book early, because the seats to the coast are gone two months before the summer\n2. Room - ask the college house first, it is cheap and quiet\n\nHave a good time at the festival with everybody.';
const mine = [chatgpt('<img src=x onerror="window.bad=1">', [['user', 'My train to Kochi is on 14 March. </script><b>x</b>'], ['assistant', LONG]], '2026-02-20'), chatgpt('Small talk', [['user', 'thanks'], ['assistant', 'You are welcome.']], '2026-04-02')];
const parts = {
 async sample() {
  await size(1280, 800); await theme('light'); await go(); await until("document.querySelectorAll('#hits li').length > 0");
  ok('opens with example chats and an answered question', (await js(T('fh'))).includes('What did we choose for the search at work?') && (await js(T('hits'))).includes('We chose BM25'), await js(T('fh')));
  ok('says how much is stored', /^62 messages in 20 chats, \d\d% of the text is stored\.$/.test(await js(T('sum'))), await js(T('sum')));
  ok('the worker is used', await js("performance.now() > 0 && typeof Memory === 'object'") && asked.some(u => u.startsWith('blob:')));
  await shot('desktop'); await shot('desktop-full', true); await size(1280, 800);
  await ask('What did you suggest for Shimla?'); ok('gives the full reply when asked for it', (await js(T('prompt'))).includes('a good end before the way home'));
  await js("document.getElementById('b500').click()"); await until(`+${T('ptext')}.match(/[\\d,]+/)[0].replace(',', '') < 700`); ok('the size of the prompt can be changed', true, await js(T('ptext')));
  await js("document.getElementById('copy').click()"); await until(`${T('copy')}.startsWith('Copied')`); ok('copies the prompt', await js(`navigator.clipboard.readText().then(t => t === ${T('prompt')})`));
  await ask('zebra'); ok('says when nothing fits', (await js(T('fh'))).startsWith('Nothing') && await js("document.getElementById('ftwo').hidden"));
  const place = await js("(() => { scrollTo(0, 0); const r = document.getElementById('pic').getBoundingClientRect(); return [r.left, r.top]; })()"); await ask('hackathon'); await js('scrollTo(0,0)'); await nap(400);
  await cdp('Input.dispatchMouseEvent', { type: 'mouseMoved', x: place[0] + 20, y: place[1] + 43 }); ok('the picture says what is under the mouse', await until("!document.getElementById('tip').hidden", 5000), await js(T('tip'))); await shot('hackathon');
  await cdp('Input.dispatchMouseEvent', { type: 'mousePressed', x: place[0] + 20, y: place[1] + 43, button: 'left', clickCount: 1 }); await cdp('Input.dispatchMouseEvent', { type: 'mouseReleased', x: place[0] + 20, y: place[1] + 43, button: 'left', clickCount: 1 });
  ok('a click in the picture opens that chat', await until("document.querySelector('#c0[open] .msg') && document.activeElement.closest('#c0')"));
  for (const w of [320, 360, 390, 720, 900, 1280, 1700]) { await size(w, 800); await nap(250); const d = await js('document.documentElement.scrollWidth - innerWidth'); ok(`nothing is wider than a screen of ${w} px`, d <= 0, d > 0 ? d : ''); }
  ok('asks nothing from the internet', asked.every(u => u.startsWith(url) || u.startsWith('blob:') || u.startsWith('data:')), [...new Set(asked)].filter(u => !u.startsWith(url) && !u.startsWith('blob:')).join());
 },
 async looks() {
  for (const [name, w, h, t] of [['phone', 390, 844, 'light'], ['phone-dark', 390, 844, 'dark'], ['pane', 720, 900, 'light'], ['desktop-dark', 1280, 800, 'dark']]) { await size(w, h); await theme(t); await go(); await until("document.querySelectorAll('#hits li').length > 0"); await nap(200); await shot(name); if (name !== 'pane') await shot(name + '-full', true); }
  const bad = await js(`(() => { const lum = c => { const v = c.match(/[\\d.]+/g).slice(0, 3).map(x => { x /= c.startsWith('color(') ? 1 : 255; return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; }, back = e => { for (; e; e = e.parentElement) { const b = getComputedStyle(e).backgroundColor; if (!/, 0\\)$|transparent/.test(b)) return b; } return 'rgb(255,255,255)'; }; const out = []; for (const e of document.querySelectorAll('body *')) { if (!e.checkVisibility() || ![...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) continue; const a = lum(getComputedStyle(e).color), b = lum(back(e)), r = (Math.max(a, b) + .05) / (Math.min(a, b) + .05); if (r < 4.5) out.push(e.tagName + ' ' + e.textContent.slice(0, 30) + ' ' + r.toFixed(1)); } return out.slice(0, 5).join(' | '); })()`); ok('all text is easy to read in the dark', !bad, bad);
 },
 async own() {
  await size(1280, 800); await theme('light'); await go(); await give('broken.zip', 'PK nothing'); ok('explains a broken file', await until(`${T('say')}.includes('not complete')`));
  await give('export.zip', zip({ 'conversations.json': JSON.stringify(mine) })); ok('opens a ZIP file', await until(`${T('say')}.startsWith('Done.')`), await js(T('sum')));
  ok('a hostile title stays text', !(await js('window.bad')) && await js("!!document.querySelector('#c0 b').textContent.includes('<img')"));
  await ask('Kochi'); ok('answers from my chats', (await js(T('hits'))).includes('14 March') && !(await js('window.bad')));
  await ask('festival'); ok('finds a rare word of the part that was left out', (await js(T('hits'))).includes('This is how you can plan it.'));
  await js("document.getElementById('c0').open = true"); await until("document.querySelector('#c0 [data-set=full]')"); await js("document.querySelector('#c0 [data-set=full]').click()"); ok('a decision can be changed', await until("document.querySelector('#c0 .msg:nth-child(2) .y').textContent.startsWith('You decided')"));
  await nap(300); await go(); ok('the memory is there after a reload', await until(`${T('who')}.includes('last visit')`)); await ask('festival'); ok('and holds my decision', (await js(T('hits'))).includes('Have a good time at the festival')); await shot('restored');
  await js("document.getElementById('forget').click()"); ok('asks before it forgets', (await js(T('forget'))) === 'Yes, forget them'); await js("document.getElementById('forget').click()"); await until(`${T('say')}.startsWith('Forgotten')`); await go(); ok('forgets my chats', (await js(T('who'))).includes('invented'));
 },
 async old() {
  for (const [name, code] of [['throws', "window.Worker = class { constructor() { throw new Error('no'); } }"], ['fails later', "window.Worker = class { constructor() { setTimeout(() => this.onerror(new Event('error', { cancelable: true })), 30); } postMessage() {} }"]]) {
   const { result: { identifier } } = await cdp('Page.addScriptToEvaluateOnNewDocument', { source: code + "; Object.defineProperty(window, 'indexedDB', { get() { throw new Error('blocked'); } })" }); await go(); ok(`works when the worker ${name} and nothing can be saved`, await until("document.querySelectorAll('#hits li').length > 0"));
   await give('export.zip', zip({ 'conversations.json': JSON.stringify(mine) })); ok('and still opens a file', await until(`${T('say')}.includes('open the export again next time')`)); await cdp('Page.removeScriptToEvaluateOnNewDocument', { identifier });
  }
 },
 async big() {
  const w = 'river mountain library teacher festival bridge window garden market student battery signal compiler kernel thread memory station camera recipe village'.split(' '); let s = 7; const r = k => (s = (s * 48271) % 2147483647) % k, line = k => Array.from({ length: k }, () => w[r(w.length)] + (r(9) ? '' : r(5000))).join(' ');
  const many = Array.from({ length: 2500 }, (_, i) => chatgpt('Chat ' + i, Array.from({ length: 12 }, (_, j) => [j % 2 ? 'assistant' : 'user', j % 2 ? `${line(12)}.\n\n` + Array.from({ length: 6 }, () => '- ' + line(28)).join('\n') : (r(3) ? 'I think my ' : 'Explain ') + line(18)]), new Date(Date.UTC(2024, 0, 1 + Math.floor(i / 2.6))).toISOString().slice(0, 10)));
  const text = JSON.stringify(many); await size(1280, 800); await go(); const t0 = Date.now(); await give('big.zip', zip({ 'conversations.json': text })); await until(`${T('say')}.startsWith('Done.')`, 90000);
  ok('opens 2,500 chats with 30,000 messages', (await js(T('sum'))).startsWith('30,000 messages in 2,500 chats'), `${(text.length / 1e6).toFixed(0)} MB in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
  const t1 = Date.now(); await ask('battery station'); ok('and answers fast', Date.now() - t1 < 4000, `${Date.now() - t1} ms`); await js('scrollTo(0,0)'); await nap(300); await shot('big'); await size(390, 844); await nap(400); await shot('big-phone');
 },
};
try { for (const p of part === 'all' ? Object.keys(parts) : part.split(',')) await parts[p](); } catch (e) { errors.push(e.stack); }
console.log(errors.length ? 'PROBLEMS:\n' + [...new Set(errors)].join('\n') : 'no page errors');
end(errors.length || results.some(r => !r[0]) ? 1 : 0);
