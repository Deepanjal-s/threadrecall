/* The memory itself: read an export, decide what to store, search it, build a short prompt.
   No page code in here, so the tests and the measurement run exactly this file. */
(function (root) {
'use strict';
/* Accents and vowel signs belong to the word they stand in, the signs that only colour an emoji do not */
const WORD = /[\p{L}\p{N}](?:[\p{L}\p{N}]|(?=[\u0300-\u1fff\ua800-\uabff])\p{M})*/gu;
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
/* Takes out what is only decoration: bold marks and the hidden signs of web sources. Half an emoji cannot be saved. */
const clean = t => t.replace(/\p{Cs}/gu, '\ufffd').replace(/\ue200[^\ue201]*\ue201/g, '').replace(/【[^】\n]*†[^】\n]*】/g, '').replace(/\*\*/g, '').trim();
/* A photo or a file without a word keeps its place in the chat, otherwise the replies around it would look like one */
const named = list => (list || []).map(f => f && (f.name || f.file_name)).filter(Boolean).map(n => `[${n}]`).join(' ');
/* ChatGPT keeps every edited or repeated version. We follow only the version you saw last. */
function fromChatGPT(c) {
  const map = c.mapping || {}, path = [], seen = new Set();
  let id = c.current_node in map ? c.current_node : null;
  if (!id) { id = Object.keys(map).find(k => !(map[k].parent in map)); for (let kids; id && (kids = (map[id].children || []).filter(k => k in map && !seen.has(k))).length;) { seen.add(id); id = kids[kids.length - 1]; } seen.clear(); }
  for (; id in map && !seen.has(id); id = map[id].parent) { seen.add(id); path.push(map[id].message); }
  const messages = path.reverse().filter(m => m && ['user', 'assistant'].includes(m.author && m.author.role) && !(m.metadata && m.metadata.is_visually_hidden_from_conversation) && (!m.recipient || m.recipient === 'all'))
    .map(m => ({ role: m.author.role, at: when(m.create_time), text: textOf(m) || (m.author.role !== 'user' ? '' : named((m.metadata || {}).attachments) || ((m.content || {}).content_type === 'multimodal_text' ? '[image]' : '')) }));
  return { id: String(c.conversation_id || c.id), title: clean(c.title || '') || 'No title', at: when(c.create_time), messages };
}
function fromClaude(c) {
  /* Claude turns a long text that you paste into an attachment */
  const pasted = m => (m.attachments || []).map(a => a && a.extracted_content).filter(Boolean).join('\n');
  return { id: String(c.uuid), title: clean(c.name || '') || 'No title', at: when(c.created_at), messages: c.chat_messages.map(m => ({
    role: m.sender === 'human' ? 'user' : 'assistant', at: when(m.created_at),
    text: clean([(m.content || []).filter(p => p.type === 'text').map(p => p.text).join('\n') || m.text || '', pasted(m)].filter(Boolean).join('\n')) || (m.sender === 'human' ? named([...(m.attachments || []), ...(m.files || [])]) : '') })) };
}
const old = (a, b) => (a.at || '') < (b.at || '') ? -1 : 1;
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
  return chats.sort(old);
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
/* What the person writes up to `mine` words, short replies up to `reply` words, long replies as an outline:
   `item` words of every list point, `most` words together, and up to `keys` rare words for the search.
   A short answer, up to `answer` words, is stored with the question of the AI: "yes" alone says nothing. */
const SET = { mine: 400, reply: 25, item: 6, share: .35, most: 60, keys: 25, answer: 10 };
const POLITE = new Set('thanks thank thx ty hi hello hey bye ok okay k kk great nice cool perfect awesome wow lol haha hmm welcome got understood'.split(' '));
const ORDER = new Set('yes yeah yep yup no nope sure continue go on ahead more next again please pls plz'.split(' '));
const FILL = new Set('you u good so much very a lot that s it is the this right correct exactly done re'.split(' '));
/* Small talk: a few words, and none of them says anything */
const small = t => { if (t.length > 90) return false; const w = words(t); return w.length > 0 && w.every(x => POLITE.has(x) || ORDER.has(x) || FILL.has(x)); };
/* "Thanks!" or "ok", but not "yes" or "continue": the reply to those can hold something new */
const polite = t => { const w = words(t); return small(t) && w.some(x => POLITE.has(x)) && !w.some(x => ORDER.has(x)); };
/* A question of the AI that offers something or only keeps the chat going. A yes to it says nothing about the person. */
const GO_ON = 'to (?:see|know|hear|try|start|begin|continue|proceed|explore|dive|read|add|discuss|talk|practi[cs]e|look|keep going|move on|do (?:it|this|that)|go (?:on|over|through|deeper|further)|learn (?:more|how|about))';
const NOT_WHICH = String.raw`^(?!.*\b(?:what|which|who|where|when|how)\b[^,]*\b(?:would you like|do you want)\b)`; // "Which one would you like?" asks for a fact
const OFFER = new RegExp([
  String.raw`^["“”']|\b(?:shall|should|can|could|may|might|did|do|have|am) (?:i|we)\b(?! (?:call you|ask|know)\b)|\b(?:if|rather) i\b`,
  String.raw`\b(?:like|want|need|prefer|let) (?:me|us)\b|\bhow about (?:i|we|an?|some)\b|\bwould (?:it|this|that|an?) (?:\w+ )*(?:help|helpful|useful)\b`,
  String.raw`\b(?:is there (?:any|some)thing|anything else|any (?:\w+ )?questions|(?:that|this|it) sound|sounds? good|make sense)\b`,
  String.raw`\bready(?: to go)?\?|\bready (?:${GO_ON}|for (?:the next|more|another|part|step))\b`,
  String.raw`${NOT_WHICH}.*(?:\bwould you (?:\w+ )?like\b|\bwould you be interested\b|(?:\bdo you (?:\w+ )?|^|[,;:] |\bor )(?:want (?:an?|the|this|that|it|these|some|any|more|another|help|examples|details|tips|ideas|${GO_ON})|need (?:more|another|help))\b)`].join('|'), 'i');
/* An offer without a question mark: after "Do you smoke? I can make a plan." a yes can mean the plan. But "If not, I can ..." depends
   on the answer, so a plain yes still belongs to the question. "Yes please" does not. */
const AFTER = /\b(?:i|we)(?: can| could| will| would|[’']ll|[’']d)\b|\blet me\b|\bif you(?:[’']d| would)? (?:like|want|wish|prefer)\b|\bwant me\b|\bwould you like\b/i, CONDITION = /^if (?!you(?:[’']d| would)? (?:like|want|wish|prefer)\b)/i, YES_NO = /^(?:yes|yeah|yep|yup|no|nope|sure|ok|okay|please|pls|plz)\b/i, AGREES = /\b(?:please|pls|plz|sure|ok|okay)\b/i;
/* "Continue" and "next" ask for more and answer nothing */
const REQUEST = /^(?:please|pls|plz)\W*$|^(?:(?:yes|yeah|yep|yup|no|nope|sure|ok|okay|please|pls|plz|and|now)\W+)*(?:(?:continue|proceed|carry on|keep going|go ahead|(?:tell|show|give) me|explain)\b|(?:next(?: (?:one|question|step|part|topic|page|section|point))?|(?:some |once |one )?more(?: (?:details|examples|info|information))?|again|go (?:on|for it)|do (?:it|that|so))\W*(?:please|pls|plz|thanks|thank you)?\W*$)/i;
/* The last question of a reply and up to two before it, if a short answer can only belong to them */
function questions(reply, answer = '') {
  if (REQUEST.test(answer)) return '';
  const lines = reply.trim().split(/\s*\n\s*/).map(l => l.replace(LIST, '$1')), asked = [], after = []; let from = lines.length;
  for (let n = 0; from && n < 3;) if (!/^if\b(?!.*\?)/i.test(lines[--from])) n++; // the last three lines, and "If yes, ..." does not count
  for (const s of lines.slice(from).flatMap(l => l.split(/(?<=[.!?])\s+/)).reverse()) {
    if (!/[?？؟]/.test(s)) { if (!asked.length) after.push(s); continue; }
    if (asked.length === 3 || !s.endsWith('?') || count(s) > 30 || OFFER.test(s)) break; // what stands before this question is not what the person answers
    asked.unshift(s);
  }
  return YES_NO.test(answer) && after.some(s => AFTER.test(s) && (AGREES.test(answer) || !CONDITION.test(s))) ? '' : asked.join(' ');
}
const COMMON = new Set('a an the of to in on at for and or but is are was were be it its that this with as by from do does did has have had what which who when where how why can could would will about there they he she not no so if any some you your i my me we'.split(' '));
const head = (t, n) => { const m = [...t.matchAll(/\S+/g)]; return m.length <= n ? t : t.slice(0, m[n - 1].index + m[n - 1][0].length) + '…'; };
const LIST = /^(?:[-*•]|\d+[.)])\s+(.*)/;
/* The first sentence of a reply, then the first words of every list point, heading and piece of code */
function gist(t) {
  const out = []; let first = true, code = 0;
  for (const raw of t.split('\n')) {
    const line = raw.trim();
    if (line.startsWith('```')) { code = code ? 0 : 1; continue; }
    if (!line || code > 1) continue;
    if (code) { code = 2; out.push(head(line, SET.item)); continue; }
    const m = line.match(LIST);
    if (m) out.push(head(m[1], SET.item));
    else if (first) { out.push(line.split(/(?<=[.!?])\s+/)[0]); first = false; }
    else if (line.endsWith(':') || line.startsWith('#')) out.push(head(line, SET.item));
  }
  return head(out.join('\n'), Math.min(SET.most, Math.max(SET.reply, Math.ceil(count(t) * SET.share)))).replace(/……$/, '…');
}
/* full = keep the text, short = keep a part, skip = keep nothing. before = the message before this one */
function decide(role, text, before = null) {
  const full = why => ({ how: 'full', why, kept: text }), skip = { how: 'skip', why: 'small', kept: '' };
  if (role === 'user') {
    const q = before && before.role !== 'user' && !polite(text) && !text.endsWith('?') && count(text) <= SET.answer ? questions(before.text, text) : '';
    if (q) return { how: 'full', why: 'answer', kept: `(${q}) ${text}` };
    if (small(text)) return skip;
    const kept = head(text, SET.mine);
    return kept === text ? full('mine') : { how: 'short', why: 'mine', kept };
  }
  if (count(text) <= SET.reply) return (before && before.role === 'user' ? polite(before.text) : small(text)) ? skip : full('all');
  const kept = gist(text) || head(text, SET.reply);
  return kept.length >= text.length ? full('all') : { how: 'short', why: 'gist', kept };
}

/* ---------- 3. Build the memory ---------- */
const REPLY = .5;
const stored = m => m.how === 'skip' ? 0 : m.why === 'answer' ? m.kept.length : m.how === 'full' ? m.size : Math.min(m.size, m.kept.length + m.keys.join(' ').length);
/* Writes into the message what is stored of it. own is what the person decided: "full", "skip" or nothing. */
function mark(c, i, own, df, said = new Set(c.messages.slice(0, i).map((_, k) => line(c, k))), bag = words(c.messages[i].text)) {
  const m = c.messages[i], rule = decide(m.role, m.text, c.messages[i - 1]), says = line(c, i, rule);
  const d = own ? { how: own, why: 'you', kept: own === 'full' ? m.text : '' } : says && said.has(says) ? { how: 'skip', why: 'again', kept: '' } : rule;
  said.add(says);
  m.how = d.how; m.why = d.why; m.kept = d.kept; m.keys = []; m.size = m.text.length;
  if (d.how !== 'short') return;
  /* Rare words of the part that is left out: they cost little and make it possible to find the message. */
  const has = new Set(words(d.kept).map(stem));
  m.keys = [...new Set(bag)].filter(w => letters(w) > 2 && !has.has(stem(w))).sort((a, b) => df.get(a) - df.get(b) || letters(b) - letters(a) || (a < b ? -1 : 1)).slice(0, Math.min(SET.keys, Math.ceil((bag.length - count(d.kept)) / 4)));
}
/* What a message of the person says, to find one that was sent twice. "Yes" can answer two different questions. */
function line(c, i, rule) {
  const m = c.messages[i]; if (m.role !== 'user') return ''; const d = rule || decide(m.role, m.text, c.messages[i - 1]);
  return d.how === 'skip' ? '' : d.why === 'answer' ? d.kept : m.text;
}
/* A decision of the person belongs to a message and not to its place, because a chat can change in a later export */
function ident(c, i) {
  const { role, text } = c.messages[i], nth = c.messages.slice(0, i).filter(m => m.role === role && m.text === text).length;
  let a = 0xdeadbeef ^ nth, b = 0x41c6ce57 ^ nth; for (let k = 0; k < text.length; k++) { const x = text.charCodeAt(k); a = Math.imul(a ^ x, 2654435761); b = Math.imul(b ^ x, 1597334677); }
  return `${c.id}:${role[0]}${(a >>> 0).toString(36)}${(b >>> 0).toString(36)}`;
}
/* own(chat, number) tells what the person decided: "full", "skip" or nothing. A chat of an earlier visit has no text, it stays as it is. */
const bare = c => c.messages[0].text === undefined;
function sift(all, own = () => null) {
  const df = new Map(), bags = [], chats = all.filter(c => !bare(c)); let n = 0;
  for (const c of chats) for (const m of c.messages) { const w = words(m.text); bags.push(w); for (const x of new Set(w)) df.set(x, (df.get(x) || 0) + 1); }
  for (const c of chats) {
    const said = new Set();
    c.messages.forEach((m, i) => mark(c, i, own(c, i), df, said, bags[n++]));
  }
  return df;
}
function total(chats) {
  const sum = { chats: chats.length, messages: 0, all: 0, kept: 0, full: 0, short: 0, skip: 0, why: {} };
  for (const c of chats) for (const m of c.messages) {
    const size = stored(m), w = sum.why[m.why] ||= { n: 0, all: 0, kept: 0 };
    sum.messages++; sum[m.how]++; sum.all += m.size; sum.kept += size; w.n++; w.all += m.size; w.kept += Math.min(m.size, size);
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
const build = (chats, own) => { const df = sift(chats, own); return { chats, df, sum: total(chats), ...index(chats) }; };

/* ---------- 4. Search, and fill a small prompt ---------- */
const WEAK = .3, STRONG = .6; // share of the best score: below the first a match is dropped, above the second it is shown first
const terms = q => { const all = words(q), real = all.filter(w => !COMMON.has(w)); return new Set((real.length ? real : all).map(stem)); };
function search(mem, question) {
  const score = new Map(), idfs = new Map(), n = mem.docs.length;
  for (const w of terms(question)) {
    const p = mem.post.get(w); if (!p) continue;
    const idf = Math.log1p((n - p.length + .5) / (p.length + .5)); idfs.set(w, idf);
    for (const [i, f] of p) score.set(i, (score.get(i) || 0) + idf * f * 2.5 / (f + 1.5 * (.25 + .75 * mem.docs[i].len / mem.avg)));
  }
  let best = 0; for (const s of score.values()) best = Math.max(best, s);
  /* Entries that match much less than the best one only fill the prompt */
  const hits = [...score].filter(x => x[1] >= WEAK * best).sort((a, b) => b[1] - a[1] || b[0] - a[0]).map(([i, s]) => ({ ...mem.docs[i], score: s }));
  if (hits.length) hits[0].top = strongest(mem, hits[0], idfs);
  return hits;
}
/* The message of an entry that matches best, the one of the person if both do */
function strongest(mem, hit, idfs) {
  const points = x => {
    const m = mem.chats[hit.chat].messages[x], all = [...words(m.kept), ...m.keys].map(stem), long = 1.5 * (.25 + .75 * all.length / mem.avg); let sum = 0;
    for (const [w, idf] of idfs) { const f = all.filter(s => s === w).length; sum += idf * f * 2.5 / (f + long); }
    return sum;
  };
  return hit.at.map(x => [x, points(x)]).reduce((a, b) => b[1] > a[1] ? b : a)[0];
}
/* "What did you recommend?" asks for the words of the AI: then the prompt gets the original reply. */
const THEIRS = /\byour\s+(?:suggestion|recommendation|advice|answer|response|list)s?\b|\byou\s+(?:(?:previously|earlier)\s+)?(?:said|say|told|tell|mention(?:ed)?|recommend(?:ed)?|suggest(?:ed)?|gave|give|list(?:ed)?|provid(?:e|ed)|explain(?:ed)?)\b|\bremind me\b|\b(?:our|the|a) (?:previous|last|earlier|old|past) (?:\w+ )?(?:conversation|chat|discussion)s?\b|\bwe (?:finally |previously )?(?:discussed|talked|decided)\b/i;
const asksForReply = q => THEIRS.test(q.replace(/\b(?:can|could|would|will)\s+you\b/gi, ' '));
const theirs = l => l.m.role !== 'user', said = l => (theirs(l) ? 'AI: ' : 'Me: ') + l.text;
const label = (chat, m) => `[${(m.at || chat.at || 'no date').slice(0, 10)}, ${chat.title}]\n`;
/* What goes into the prompt, each from the best match to the weakest while there is space: first the best match, then what
   the person said, then the replies of the AI. The person's messages are short and hold most of the facts, and one long
   reply would push many of them out. If a long reply is itself the message that matches best, it gets at most half of the
   space. open = the original replies of the three best matches go before all that. */
function pack(mem, hits, budget = 1000, open = false) {
  const all = hits.map(hit => { const chat = mem.chats[hit.chat]; return { hit, chat, lines: hit.at.map(x => { const m = chat.messages[x]; return { m, x, text: open && m.role !== 'user' && m.text ? m.text : m.kept }; }) }; });
  const taken = new Set(), used = new Set(); let left = budget;
  const add = (f, l, most = 0) => { // most = the space for a text that may be cut
    if (left < 8 || taken.has(l)) return;
    const head = used.has(f) ? 0 : tokens(label(f.chat, f.lines[0].m)), room = (most ? Math.min(left, most) : left) - head;
    if (tokens(said(l)) > room) { if (!most || room < 20) return; l.text = l.text.slice(0, room * 4 - 5).replace(/[\ud800-\udbff]$/, '') + '…'; }
    left -= head + tokens(said(l)); taken.add(l); used.add(f);
  };
  for (const f of all.slice(0, 1)) {
    const long = l => !open && theirs(l) && tokens(l.text) > budget / 3, top = f.lines.find(l => l.x === f.hit.top && long(l));
    if (top) add(f, top, Math.floor(budget / 2));
    for (const l of f.lines) if (!long(l)) add(f, l, budget);
  }
  if (open) for (const f of all.slice(1, 3)) for (const l of f.lines) if (theirs(l)) add(f, l);
  for (const f of all) for (const l of f.lines) if (!theirs(l)) add(f, l);
  for (const f of all) for (const l of f.lines) if (theirs(l)) add(f, l);
  if (!taken.size) for (const f of all.slice(0, 1)) for (const l of f.lines) add(f, l, budget);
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
  for (const part of m.kept.split('\n')) { const line = part.replace(/…$/, ''), i = m.text.indexOf(line, at); if (!line || i < 0) continue; rest(m.text.slice(at, i)); push(line, 1); at = i + line.length; }
  rest(m.text.slice(at)); return out;
}
/* Marks the words of the question in a text: [text, 1 = asked for] */
function lit(text, ask) {
  const out = []; let p = 0;
  for (const w of text.matchAll(WORD)) if (ask.has(stem(w[0].toLowerCase()))) { if (w.index > p) out.push([text.slice(p, w.index), 0]); out.push([w[0], 1]); p = w.index + w[0].length; }
  if (p < text.length) out.push([text.slice(p), 0]); return out;
}
function engine() {
  let mem, choice = {}, changed = {}, file = '', own = false; // changed = decisions that are not saved yet, null = taken back
  const full = c => !bare(c), chosen = (c, i) => { for (const _ in choice) return choice[ident(c, i)]; };
  const view = () => ({ name: file, own, full: mem.chats.every(full), sum: mem.sum, chats: mem.chats.map(c => ({ title: c.title, at: c.at, messages: c.messages.map(m => ({ me: m.role === 'user', how: m.how, size: m.size, stored: Math.min(m.size, stored(m)), at: m.at || c.at })) })) });
  const last = c => c.messages.reduce((t, m) => m.at && m.at > t ? m.at : t, c.at || '');
  /* Is the chat here (a) better than the saved one (b)? If they are equally old, only when its text is here. */
  const better = (a, b) => last(a) > last(b) || last(a) === last(b) && full(a);
  /* Adds chats to those that are here */
  function join(fresh) {
    const all = new Map((own ? mem.chats : []).map(c => [c.id, c])), news = { added: 0, changed: 0 };
    for (const c of fresh) {
      const was = all.get(c.id); if (was && last(was) > last(c)) continue;
      if (!was) news.added++; else if (last(was) < last(c) || was.messages.length !== c.messages.length) news.changed++;
      all.set(c.id, c);
    }
    own = true; mem = build([...all.values()].sort(old), chosen); return { ...view(), news };
  }
  /* What stays in the browser: only what is stored, not the export */
  const write = (name, choice, chats) => ({ v: 2, name, choice, chats: chats.map(c => [c.id, c.title, c.at, c.messages.map(m => [m.role === 'user' ? 1 : 0, m.at, m.how, m.why, m.size, m.kept, m.keys])]) });
  const read = r => r.chats.map(([id, title, at, ms]) => ({ id, title, at, messages: ms.map(([me, at, how, why, size, kept, keys]) => ({ role: me ? 'user' : 'assistant', at, how, why: why === 'topic' ? 'mine' : why, size, kept, keys })) }));
  /* Another tab can have saved something since this one read it. Its chats and decisions join those that are here. */
  function add(saved) {
    const here = new Map((own ? mem.chats : []).map(c => [c.id, c]));
    choice = { ...(own ? choice : {}), ...saved.choice, ...changed };
    return join(read(saved).filter(c => !here.has(c.id) || !better(here.get(c.id), c)));
  }
  return {
    sample(chats) { choice = {}; changed = {}; own = false; file = ''; mem = build(structuredClone(chats)); return view(); },
    /* saved = what is saved in the browser now, if this will be saved too */
    async open(files, saved = null, say = () => {}) {
      const chats = await readFiles(files, say); say(`Marking what to store in ${chats.length} chats`); if (!own) { choice = {}; changed = {}; }; if (saved) add(saved);
      file = files.map(f => f.name).join(', '); return join(chats);
    },
    add,
    /* Everything that is here, or nothing if these are only the example chats */
    save() { if (!own) return null; changed = {}; return write(file, choice, mem.chats); },
    /* The saved memory with the decisions made here. It gets no chat that is not in it: the person can have deleted it in another tab. */
    update(saved) {
      if (!own) return null;
      const now = { ...saved.choice, ...changed }, news = Object.keys(now).some(k => (now[k] || null) !== (choice[k] || null)), here = new Map(mem.chats.map(c => [c.id, c]));
      choice = { ...choice, ...now }; changed = {}; if (news) mem = build(mem.chats, chosen);
      return write(saved.name, now, read(saved).map(c => here.has(c.id) && better(here.get(c.id), c) ? here.get(c.id) : c));
    },
    restore(r) { choice = r.choice || {}; changed = {}; file = r.name; own = true; mem = build(read(r), chosen); return view(); },
    chat: i => ({ title: mem.chats[i].title, at: mem.chats[i].at, full: full(mem.chats[i]), messages: mem.chats[i].messages.map(m => ({ me: m.role === 'user', how: m.how, why: m.why, size: m.size, stored: Math.min(m.size, stored(m)), parts: pieces(m) })) }),
    set(i, j, how) {
      const c = mem.chats[i]; if (bare(c)) return view(); const key = ident(c, j); choice[key] = changed[key] = how || null;
      mark(c, j, how, mem.df); mem = { ...mem, sum: total(mem.chats), ...index(mem.chats) }; return view();
    },
    ask(q, budget = 1000) {
      const hits = search(mem, q), asked = asksForReply(q), found = pack(mem, hits, budget, asked), text = found.length ? prompt(found, q) : '', ask = terms(q);
      let left = budget, whole = 0; for (const f of found) { left -= f.hit.at.reduce((s, x) => s + Math.ceil(f.chat.messages[x].size / 4), 0); if (left < 0) break; whole++; }
      return { q, budget, theirs: asked, full: found.every(f => full(f.chat)), hits: hits.length, whole, prompt: text, tokens: tokens(text), found: found.map(f => ({ weak: f.hit.score < STRONG * hits[0].score, chat: f.hit.chat, title: f.chat.title, at: f.lines[0].m.at || f.chat.at, lines: f.lines.map(l => ({ x: l.x, me: l.m.role === 'user', cut: l.text.length < l.m.size, parts: lit(l.text, ask) })) })) };
    },
  };
}
const api = { words, stem, count, tokens, clean, unzip, readFiles, readChats, decide, gist, SET, questions, small, polite, build, search, pack, prompt, asksForReply, pieces, engine };
if (typeof module !== 'undefined') module.exports = api; else root.Memory = api;
})(this);
