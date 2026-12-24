/* The memory itself: read an export, decide what to store, search it, build a short prompt.
   No page code in here, so the tests and the measurement run exactly this file. */
(function (root) {
'use strict';
const WORD = /[\p{L}\p{N}\p{M}]+/gu;
const words = t => t.toLowerCase().match(WORD) || [];
const count = t => (t.match(WORD) || []).length;
const tokens = t => Math.ceil(t.length / 4);
/* Letters, not UTF-16 parts: some letters, such as those in formulas, take two */
const letters = w => /[\ud800-\udbff]/.test(w) ? [...w].length : w.length;
const STEMS = new Map();
const stem = w => { let s = STEMS.get(w); if (s === undefined) STEMS.set(w, s = cut(w)); return s; };
const cut = w => { for (const s of ['ingly', 'edly', 'ing', 'ed', 'es', 's', 'ly']) if (w.endsWith(s) && w.length - s.length >= 3) return w.slice(0, -s.length); return w; };

/* ---------- 1. Read an export ---------- */
const when = v => { if (v == null) return null; const d = new Date(typeof v === 'number' ? v * 1000 : v); return isNaN(d) ? null : d.toISOString(); };
function textOf(m) {
  const c = m.content || {};
  if (!['text', 'multimodal_text', undefined].includes(c.content_type)) return '';
  return clean((c.parts || []).map(p => typeof p === 'string' ? p : p && typeof p.text === 'string' ? p.text : '').join('\n'));
}
/* Takes out what is only decoration: bold marks and the hidden signs of web sources */
const clean = t => t.replace(/\ue200[^\ue201]*\ue201/g, '').replace(/【[^】\n]*†[^】\n]*】/g, '').replace(/\*\*/g, '').trim();
/* ChatGPT keeps every edited or repeated version. We follow only the version you saw last. */
function fromChatGPT(c) {
  const map = c.mapping || {}, path = [], seen = new Set();
  let id = c.current_node in map ? c.current_node : null;
  if (!id) { id = Object.keys(map).find(k => !(map[k].parent in map)); for (let kids; id && (kids = (map[id].children || []).filter(k => k in map && !seen.has(k))).length;) { seen.add(id); id = kids[kids.length - 1]; } seen.clear(); }
  for (; id in map && !seen.has(id); id = map[id].parent) { seen.add(id); path.push(map[id].message); }
  const messages = path.reverse().filter(m => m && ['user', 'assistant'].includes(m.author && m.author.role) && !(m.metadata && m.metadata.is_visually_hidden_from_conversation) && (!m.recipient || m.recipient === 'all'))
    .map(m => ({ role: m.author.role, text: textOf(m), at: when(m.create_time) }));
  return { id: String(c.conversation_id || c.id), title: c.title || 'No title', at: when(c.create_time), messages };
}
function fromClaude(c) {
  return { id: String(c.uuid), title: c.name || 'No title', at: when(c.created_at), messages: c.chat_messages.map(m => ({
    role: m.sender === 'human' ? 'user' : 'assistant', at: when(m.created_at),
    text: clean((m.content || []).filter(p => p.type === 'text').map(p => p.text).join('\n') || m.text || '') })) };
}
/* Accepts the parsed conversations.json of ChatGPT or Claude. One reply can come in several parts: join them. */
function readChats(json) {
  const list = Array.isArray(json) ? json : json && Array.isArray(json.conversations) ? json.conversations : null;
  if (!list) throw new Error('This file is not a list of chats.');
  const chats = [];
  for (const c of list) {
    const chat = c && c.mapping ? fromChatGPT(c) : c && Array.isArray(c.chat_messages) ? fromClaude(c) : null;
    if (!chat) continue;
    chat.messages = chat.messages.filter(m => m.text).reduce((out, m) => { const last = out[out.length - 1]; if (last && last.role === m.role && m.role === 'assistant') last.text += '\n' + m.text; else out.push(m); return out; }, []);
    if (chat.messages.length) chats.push(chat);
  }
  if (!chats.length) throw new Error('No chats found in this file. Is it a ChatGPT or Claude export?');
  return chats.sort((a, b) => (a.at || '') < (b.at || '') ? -1 : 1);
}

/* Reads only the files we need out of a ZIP, without loading the rest (pictures, voice) */
async function unzip(file, wanted, say = () => {}) {
  const view = async (from, to) => new DataView(await file.slice(from, to).arrayBuffer());
  const from = Math.max(0, file.size - 65600), tail = await view(from, file.size);
  let e = tail.byteLength - 22; while (e >= 0 && tail.getUint32(e, true) !== 0x06054b50) e--;
  if (e < 0) throw new Error('This ZIP file is not complete. Please download it again.');
  let size = tail.getUint32(e + 12, true), at = tail.getUint32(e + 16, true);
  const big = (v, o) => Number(v.getBigUint64(o, true));
  if ((size === 0xffffffff || at === 0xffffffff || tail.getUint16(e + 10, true) === 0xffff) && e >= 20 && tail.getUint32(e - 20, true) === 0x07064b50) {
    const p = big(tail, e - 12), z = await view(p, p + 56); size = big(z, 40); at = big(z, 48);
  }
  const dir = await view(at, at + size), names = new TextDecoder(), found = [];
  for (let o = 0; o + 46 <= dir.byteLength && dir.getUint32(o, true) === 0x02014b50;) {
    const n = dir.getUint16(o + 28, true), x = dir.getUint16(o + 30, true), name = names.decode(new Uint8Array(dir.buffer, o + 46, n));
    const f = { name, locked: dir.getUint16(o + 8, true) & 1, method: dir.getUint16(o + 10, true), packed: dir.getUint32(o + 20, true), size: dir.getUint32(o + 24, true), at: dir.getUint32(o + 42, true) };
    for (let p = o + 46 + n, end = p + x; p + 4 <= end; p += 4 + dir.getUint16(p + 2, true)) if (dir.getUint16(p, true) === 1) { let q = p + 4; for (const k of ['size', 'packed', 'at']) if (f[k] === 0xffffffff) { f[k] = big(dir, q); q += 8; } }
    if (wanted.test(name)) found.push(f);
    o += 46 + n + x + dir.getUint16(o + 32, true);
  }
  const all = found.reduce((s, f) => s + f.size, 0), texts = []; let done = 0;
  for (const f of found.sort((a, b) => a.name < b.name ? -1 : 1)) {
    if (f.locked) throw new Error('This ZIP file has a password. Please unpack it first and open conversations.json.');
    if (f.method !== 0 && f.method !== 8) throw new Error('This ZIP file is packed in an unusual way. Please unpack it first and open conversations.json.');
    if (f.size > 5e8) throw new Error('This export is too big for a browser (more than 500 MB of text).');
    const h = await view(f.at, f.at + 30), start = f.at + 30 + h.getUint16(26, true) + h.getUint16(28, true), part = file.slice(start, start + f.packed);
    const read = (f.method ? part.stream().pipeThrough(new DecompressionStream('deflate-raw')) : part.stream()).getReader(), text = new TextDecoder(); let out = '';
    for (let r; !(r = await read.read()).done;) { out += text.decode(r.value, { stream: true }); done += r.value.length; say(`Unpacking, ${Math.min(99, Math.round(100 * done / all))}%`); }
    texts.push(out + text.decode());
  }
  return texts;
}
async function readFiles(files, say = () => {}) {
  const list = [];
  for (const file of files) {
    const head = new Uint8Array(await file.slice(0, 4).arrayBuffer()), zip = head[0] === 0x50 && head[1] === 0x4b;
    const texts = zip ? await unzip(file, /(^|\/)conversations(-\d+)?\.json$/i, say) : [await file.text()];
    if (!texts.length) throw new Error('There is no conversations.json in this ZIP file. Please choose the file that ChatGPT or Claude sent you.');
    for (const text of texts) {
      say('Reading the chats'); let json;
      try { json = JSON.parse(text); } catch { throw new Error('This file is not an export. Please choose the ZIP file, or the conversations.json inside it.'); }
      list.push(...(Array.isArray(json) ? json : json && Array.isArray(json.conversations) ? json.conversations : [json]));
    }
  }
  return readChats(list);
}

/* ---------- 2. Decide what to store ---------- */
const FIRST = /(?<![\p{L}\p{N}])(?:i|i['’]m|i['’]ve|i['’]d|i['’]ll|my|me|mine|we|we['’]re|we['’]ve|our|us|myself|mera|meri|mere|mujhe|mujhko|hum|hamara|hamari|hamare|humein|मैं|मेरा|मेरी|मेरे|मुझे|हम|हमारा|हमारी|हमारे)(?![\p{L}\p{N}\p{M}])/iu;
/* Here "me" or "I" only makes a request. What is left after taking these out is about the person. */
const ASK = /\b(?:(?:can|could|would|will) (?:you|u)(?: please)? \w+ (?:me|us)|(?:please )?(?:help|give|tell|show|write|send|explain to|teach|provide|suggest|let|find|make|create|generate|recommend|get) (?:me|us)|i (?:want|need|would like|['’]d like) you to|i(?: would|['’]d) like (?:to know|to ask|some)|i want to know|(?:can|could|may|should|do|must|will|would) (?:i|we)|how (?:can|do|should|to|would|could) (?:i|we)|(?:what|which|where|when|why|if) (?:\w+ )?(?:i|we)|act as (?:my|a)|you are my|my (?:first|next) (?:request|question|prompt|sentence|command|suggestion request))\b/gi;
const EMPTY = new Set("ok okay k kk yes yeah yep yup no nope sure thanks thank you u thx ty great good nice cool perfect awesome wow hi hello hey continue go on ahead more next again done please pls plz so much very a lot that s it is the this got understood right correct exactly bye lol haha hmm welcome re".split(' '));
/* Small talk: a few words, and none of them says anything */
const small = t => { if (t.length > 90) return false; const w = words(t); return w.length > 0 && w.every(x => EMPTY.has(x)); };
const COMMON = new Set('a an the of to in on at for and or but is are was were be it its that this with as by from do does did has have had what which who when where how why can could would will about there they he she not no so if any some you your i my me we'.split(' '));
const personal = t => FIRST.test(t.replace(ASK, ' '));
const english = t => { const w = words(t); return !w.length || w.filter(x => COMMON.has(x)).length / w.length >= .15; };
const head = (t, n) => { const m = [...t.matchAll(/\S+/g)]; return m.length <= n ? t : t.slice(0, m[n - 1].index + m[n - 1][0].length); };
const LIST = /^(?:[-*•]|\d+[.)])\s+(.*)/;
/* The first sentence of a reply, then the first words of every list item and heading. Code is left out. */
function gist(t, item = 6, cap = Math.min(60, Math.max(15, Math.ceil(count(t) * .35)))) {
  const out = []; let first = true, code = false;
  for (const raw of t.split('\n')) {
    const line = raw.trim();
    if (line.startsWith('```')) { code = !code; continue; }
    if (!line || code) continue;
    const m = line.match(LIST);
    if (m) out.push(head(m[1], item));
    else if (first) { out.push(line.split(/(?<=[.!?])\s+/)[0]); first = false; }
    else if (line.endsWith(':') || line.startsWith('#')) out.push(head(line, item));
  }
  return head(out.join('\n'), cap);
}
/* full = keep the text, short = keep a small part, skip = keep nothing. before = the message that this one answers */
function decide(role, text, before = '') {
  if (small(text) || role !== 'user' && before && small(before) && count(text) <= 25) return { how: 'skip', why: 'small', kept: '' };
  if (role === 'user') {
    const mine = personal(text) || !english(text), kept = head(text, mine ? 400 : 25);
    return { how: kept.length < text.length ? 'short' : 'full', why: mine ? 'mine' : kept.length < text.length ? 'topic' : 'all', kept };
  }
  const kept = gist(text) || head(text, 25);
  return kept.length >= text.length ? { how: 'full', why: 'all', kept: text } : { how: 'short', why: 'gist', kept };
}

/* ---------- 3. Build the memory ---------- */
const REPLY = .5, KEYS = 25;
const stored = m => m.how === 'full' ? m.size : Math.min(m.size, m.kept.length + m.keys.join(' ').length);
/* Writes into the message what is stored of it. own is what the person decided: "full", "skip" or nothing. */
function mark(c, i, own, df, same = repeated(c, i), bag = words(c.messages[i].text)) {
  const m = c.messages[i], before = i ? c.messages[i - 1] : null;
  const d = own === 'skip' ? { how: 'skip', why: 'you', kept: '' } : own === 'full' ? { how: 'full', why: 'you', kept: m.text } : same ? { how: 'skip', why: 'again', kept: '' } : decide(m.role, m.text, before && before.role === 'user' ? before.text : '');
  m.how = d.how; m.why = d.why; m.kept = d.kept; m.keys = []; m.size = m.text.length;
  if (d.how !== 'short') return;
  /* Rare words of the part that is left out: they cost little and make it possible to find the message. */
  const has = new Set(words(d.kept).map(stem));
  m.keys = [...new Set(bag)].filter(w => letters(w) > 2 && !has.has(stem(w))).sort((a, b) => df.get(a) - df.get(b) || letters(b) - letters(a) || (a < b ? -1 : 1)).slice(0, Math.min(KEYS, Math.ceil((bag.length - count(d.kept)) / 4)));
}
const repeated = (c, i) => c.messages[i].role === 'user' && c.messages.slice(0, i).some(m => m.role === 'user' && m.text === c.messages[i].text);
/* choice holds what the person decided: {"chat:number": "full" or "skip"} */
function sift(chats, choice = {}) {
  const df = new Map(), bags = []; let n = 0;
  for (const c of chats) for (const m of c.messages) { const w = words(m.text); bags.push(w); for (const x of new Set(w)) df.set(x, (df.get(x) || 0) + 1); }
  for (const c of chats) {
    const before = new Set();
    c.messages.forEach((m, i) => { mark(c, i, choice[c.id + ':' + i], df, m.role === 'user' && before.has(m.text), bags[n++]); if (m.role === 'user') before.add(m.text); });
  }
  return df;
}
function total(chats) {
  const sum = { chats: chats.length, messages: 0, all: 0, kept: 0, full: 0, short: 0, skip: 0, why: {} };
  for (const c of chats) for (const m of c.messages) {
    const size = stored(m), w = sum.why[m.why] ||= { n: 0, all: 0, kept: 0 };
    sum.messages++; sum[m.how]++; sum.all += m.size; sum.kept += size; w.n++; w.all += m.size; w.kept += size;
  }
  return sum;
}
/* A question and its reply are one entry. The title of the chat counts for each entry. */
function index(chats) {
  const docs = [], post = new Map(); let total = 0;
  chats.forEach((c, ci) => {
    for (let i = 0; i < c.messages.length; i++) {
      const pair = [i]; if (c.messages[i].role === 'user' && c.messages[i + 1] && c.messages[i + 1].role === 'assistant') pair.push(++i);
      const at = pair.filter(x => c.messages[x].how !== 'skip'); if (!at.length) continue;
      const tf = new Map(); let len = 0; const add = (w, v) => { const s = stem(w); tf.set(s, (tf.get(s) || 0) + v); len += v; };
      for (const x of at) { const m = c.messages[x], v = m.role === 'user' ? 1 : REPLY; for (const w of words(m.kept)) add(w, v); for (const w of m.keys) add(w, v); }
      if (c.title && c.title !== 'No title') for (const w of words(c.title)) add(w, 1);
      for (const [w, f] of tf) { let p = post.get(w); if (!p) post.set(w, p = []); p.push([docs.length, f]); }
      docs.push({ chat: ci, at, len }); total += len;
    }
  });
  return { docs, post, avg: total / (docs.length || 1) };
}
const build = (chats, choice) => { const df = sift(chats, choice); return { chats, df, sum: total(chats), ...index(chats) }; };

/* ---------- 4. Search, and fill a small prompt ---------- */
const WEAK = .3, STRONG = .6; // share of the best score: below the first a match is dropped, above the second it is shown first
const terms = q => { const all = words(q), real = all.filter(w => !COMMON.has(w)); return new Set((real.length ? real : all).map(stem)); };
function search(mem, question) {
  const score = new Map(), n = mem.docs.length;
  for (const w of terms(question)) {
    const p = mem.post.get(w); if (!p) continue;
    const idf = Math.log1p((n - p.length + .5) / (p.length + .5));
    for (const [i, f] of p) score.set(i, (score.get(i) || 0) + idf * f * 2.5 / (f + 1.5 * (.25 + .75 * mem.docs[i].len / mem.avg)));
  }
  let best = 0; for (const s of score.values()) best = Math.max(best, s);
  /* Entries that match much less than the best one only fill the prompt */
  return [...score].filter(x => x[1] >= WEAK * best).sort((a, b) => b[1] - a[1] || b[0] - a[0]).map(([i, s]) => ({ ...mem.docs[i], score: s }));
}
/* "What did you recommend?" asks for the words of the AI: then the prompt gets the original reply. */
const THEIRS = /\byour\s+(?:suggestion|recommendation|advice|answer|response|list)s?\b|\byou\s+(?:(?:previously|earlier)\s+)?(?:said|say|told|tell|mention(?:ed)?|recommend(?:ed)?|suggest(?:ed)?|gave|give|list(?:ed)?|provid(?:e|ed)|explain(?:ed)?)\b|\bremind me\b|\b(?:our|the|a) (?:previous|last|earlier|old|past) (?:\w+ )?(?:conversation|chat|discussion)s?\b|\bwe (?:finally |previously )?(?:discussed|talked|decided)\b/i;
const asksForReply = q => THEIRS.test(q.replace(/\b(?:can|could|would|will)\s+you\b/gi, ' '));
const theirs = l => l.m.role !== 'user', said = l => (theirs(l) ? 'AI: ' : 'Me: ') + l.text;
const label = (chat, m) => `[${(m.at || chat.at || 'no date').slice(0, 10)}, ${chat.title}]\n`;
/* What goes into the prompt, each from the best match to the weakest while there is space: first the best match, then what
   the person said, then the replies of the AI. The person's messages are short and hold most of the facts, and one long
   reply would push many of them out. open = the original replies of the three best matches go before all that. */
function pack(mem, hits, budget = 1000, open = false) {
  const all = hits.map(hit => { const chat = mem.chats[hit.chat]; return { hit, chat, lines: hit.at.map(x => { const m = chat.messages[x]; return { m, x, text: open && m.role !== 'user' && m.text ? m.text : m.kept }; }) }; });
  const taken = new Set(), used = new Set(); let left = budget;
  const add = (f, l, cut) => {
    if (left < 8 || taken.has(l)) return;
    const head = used.has(f) ? 0 : tokens(label(f.chat, f.lines[0].m)), room = left - head;
    if (tokens(said(l)) > room) { if (!cut || room < 20) return; l.text = l.text.slice(0, room * 4 - 4).replace(/[\ud800-\udbff]$/, ''); }
    left -= head + tokens(said(l)); taken.add(l); used.add(f);
  };
  for (const f of all.slice(0, 1)) for (const l of f.lines) if (open || !theirs(l) || tokens(l.text) <= budget / 3) add(f, l, true);
  if (open) for (const f of all.slice(1, 3)) for (const l of f.lines) if (theirs(l)) add(f, l);
  for (const f of all) for (const l of f.lines) if (!theirs(l)) add(f, l);
  for (const f of all) for (const l of f.lines) if (theirs(l)) add(f, l);
  if (!taken.size) for (const f of all.slice(0, 1)) for (const l of f.lines) add(f, l, true);
  return all.filter(f => used.has(f)).map(f => ({ ...f, lines: f.lines.filter(l => taken.has(l)) }));
}
function prompt(found, question) {
  const time = f => f.lines[0].m.at || f.chat.at || '', by = [...found].sort((a, b) => time(a) < time(b) ? -1 : 1);
  return 'These are parts of my earlier chats. Use them only if they help with my question.\n\n' + by.map(f => label(f.chat, f.lines[0].m) + f.lines.map(said).join('\n')).join('\n\n') + `\n\nMy question: ${question}`;
}
/* ---------- 5. What the page asks for ---------- */
/* Cuts a message into pieces: [text, 1 = stored, 2 = stored as a rare word, 0 = left out] */
function pieces(m) {
  if (m.text === undefined) return m.how === 'skip' ? [] : [[m.kept, 1]];
  if (m.how !== 'short') return [[m.text, m.how === 'full' ? 1 : 0]];
  const out = [], keys = new Set(m.keys); let at = 0; const push = (s, k) => { if (s) out.push([s, k]); };
  const rest = s => { let p = 0; for (const w of s.matchAll(WORD)) if (keys.delete(w[0].toLowerCase())) { push(s.slice(p, w.index), 0); push(w[0], 2); p = w.index + w[0].length; } push(s.slice(p), 0); };
  for (const line of m.kept.split('\n')) { const i = m.text.indexOf(line, at); if (!line || i < 0) continue; rest(m.text.slice(at, i)); push(line, 1); at = i + line.length; }
  rest(m.text.slice(at)); return out;
}
/* Marks the words of the question in a text: [text, 1 = asked for] */
function lit(text, ask) {
  const out = []; let p = 0;
  for (const w of text.matchAll(WORD)) if (ask.has(stem(w[0].toLowerCase()))) { if (w.index > p) out.push([text.slice(p, w.index), 0]); out.push([w[0], 1]); p = w.index + w[0].length; }
  if (p < text.length) out.push([text.slice(p), 0]); return out;
}
function engine() {
  let mem, choice = {}, name = '', own = false, full = true;
  const load = (chats, n, o) => { name = n; own = o; full = true; mem = build(chats, o ? choice : {}); return view(); };
  const view = () => ({ name, own, full, sum: mem.sum, chats: mem.chats.map(c => ({ title: c.title, at: c.at, messages: c.messages.map(m => ({ me: m.role === 'user', how: m.how, size: m.size, stored: stored(m), at: m.at || c.at })) })) });
  return {
    sample: chats => { choice = {}; return load(structuredClone(chats), '', false); },
    async open(files, say = () => {}) { const chats = await readFiles(files, say); say(`Marking what to store in ${chats.length} chats`); return load(chats, files.map(f => f.name).join(', '), true); },
    /* What stays in the browser: only what is stored, not the export */
    save: () => ({ v: 1, name, choice, chats: mem.chats.map(c => [c.id, c.title, c.at, c.messages.map(m => [m.role === 'user' ? 1 : 0, m.at, m.how, m.why, m.size, m.kept, m.keys])]) }),
    restore(r) {
      const chats = r.chats.map(([id, title, at, ms]) => ({ id, title, at, messages: ms.map(([me, at, how, why, size, kept, keys]) => ({ role: me ? 'user' : 'assistant', at, how, why, size, kept, keys })) }));
      choice = r.choice || {}; name = r.name; own = true; full = false; mem = { chats, sum: total(chats), ...index(chats) }; return view();
    },
    chat: i => ({ title: mem.chats[i].title, at: mem.chats[i].at, full, messages: mem.chats[i].messages.map(m => ({ me: m.role === 'user', how: m.how, why: m.why, size: m.size, stored: stored(m), parts: pieces(m) })) }),
    set(i, j, how) {
      const c = mem.chats[i], key = c.id + ':' + j; if (how) choice[key] = how; else delete choice[key];
      mark(c, j, how, mem.df); mem = { ...mem, sum: total(mem.chats), ...index(mem.chats) }; return view();
    },
    ask(q, budget = 1000) {
      const hits = search(mem, q), asked = asksForReply(q), found = pack(mem, hits, budget, asked && full), text = found.length ? prompt(found, q) : '', ask = terms(q);
      let left = budget, whole = 0; for (const f of found) { left -= f.hit.at.reduce((s, x) => s + Math.ceil(f.chat.messages[x].size / 4), 0); if (left < 0) break; whole++; }
      return { q, budget, theirs: asked, full, hits: hits.length, whole, prompt: text, tokens: tokens(text), found: found.map(f => ({ weak: f.hit.score < STRONG * hits[0].score, chat: f.hit.chat, title: f.chat.title, at: f.lines[0].m.at || f.chat.at, lines: f.lines.map(l => ({ x: l.x, me: l.m.role === 'user', cut: l.text.length < l.m.size, parts: lit(l.text, ask) })) })) };
    },
  };
}
const api = { words, stem, count, tokens, clean, unzip, readFiles, readChats, decide, gist, personal, build, search, pack, prompt, asksForReply, pieces, engine };
if (typeof module !== 'undefined') module.exports = api; else root.Memory = api;
})(this);
