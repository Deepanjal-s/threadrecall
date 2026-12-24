// Measures the storing rule of web/src/core.js on LongMemEval_s. Needs Node 22 or later and the data file:
//   node eval/what_to_store.mjs longmemeval_s_cleaned.json             the 359 questions kept for the test
//   node eval/what_to_store.mjs longmemeval_s_cleaned.json practice    the 120 questions used to choose the settings
// All ways use the same search. An answer counts as found only if the needed messages are in the prompt and, where one
// was shortened, at least 80% of the words of the known answer that were in it are still there.
import { readFileSync, writeFileSync } from 'node:fs'; import { createRequire } from 'node:module'; import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads'; import { availableParallelism } from 'node:os'; import { usual } from './usual.mjs';
const at = f => new URL(f, import.meta.url), M = createRequire(import.meta.url)('../web/src/core.js'), BUDGETS = [500, 1000, 2000, 4000];
const WAYS = { usual: 'everything stored, best entries with full replies', all: 'everything stored, prompt filled like the page', rule: 'the rule, export at hand for original replies', memory: 'the rule alone', mine: 'only the messages of the person stored' };

if (!isMainThread) {
  const STOP = new Set('a an the of to in on at for and or but is are was were be been i my me you your it its that this with as by from do does did have has had what which who when where how why can could would will about there their they we our he she his her not no so if any some'.split(' '));
  const still = (full, kept, answer) => { const f = new Set(M.words(full)), a = [...new Set(M.words(answer))].filter(w => !STOP.has(w) && f.has(w)); if (!a.length) return kept.length >= .9 * full.length; const k = new Set(M.words(kept)); return a.filter(w => k.has(w)).length >= .8 * a.length; };
  const one = q => {
    const groups = new Map(), read = () => q.sessions.map((s, i) => ({ id: String(i), title: '', at: null, messages: s.map((t, j) => ({ role: t.role, text: M.clean(t.content), at: null, key: i + ':' + j, needed: !!t.has_answer })) })), chats = read();
    chats.forEach((c, i) => c.messages.forEach(m => { if (m.needed) groups.set(q.ids[i], [...(groups.get(q.ids[i]) || []), m.key]); }));
    const all = M.build(chats, () => 'full'), rule = M.build(read()), own = M.build(read(), (c, i) => c.messages[i].role === 'user' ? 'full' : 'skip'), open = M.asksForReply(q.question);
    /* one needed message of every session that holds a part of the answer */
    const found = lines => { const good = new Set(lines.filter(l => l.m.needed && (l.text.length === l.m.text.length || still(l.m.text, l.text, q.answer))).map(l => l.m.key)); return [...groups.values()].every(keys => keys.some(k => good.has(k))); };
    const hits = M.search(all, q.question), few = M.search(rule, q.question), less = M.search(own, q.question), row = { id: q.id, kind: q.kind, text: all.sum.all, stored: rule.sum.kept, mine_stored: own.sum.kept, kept: found(rule.chats.flatMap(c => c.messages.map(m => ({ m, text: m.kept })))) };
    const ways = { usual: b => usual(M, all, hits, b), all: b => M.pack(all, hits, b, open), rule: b => M.pack(rule, few, b, open), memory: b => M.pack(rule, few, b), mine: b => M.pack(own, less, b) };
    for (const w in ways) { row[w] = {}; for (const b of BUDGETS) row[w][b] = found(ways[w](b).flatMap(f => f.lines)); }
    return row;
  };
  for (const q of workerData) parentPort.postMessage(one(q));
} else {
  const [file, part = 'test'] = process.argv.slice(2), practice = new Set(JSON.parse(readFileSync(at('what_to_store_practice.json'), 'utf8')));
  const all = JSON.parse(readFileSync(file, 'utf8')).filter(q => q.haystack_sessions.some(s => s.some(t => t.has_answer)) && practice.has(q.question_id) === (part === 'practice'))
    .map(q => ({ id: q.question_id, kind: q.question_type, question: q.question, answer: String(q.answer), ids: q.haystack_session_ids, sessions: q.haystack_sessions }));
  const n = Math.max(1, Math.min(+process.env.WORKERS || 4, availableParallelism())), rows = [];
  await Promise.all(Array.from({ length: n }, (_, i) => new Promise((ok, bad) => { const w = new Worker(new URL(import.meta.url), { workerData: all.filter((_, j) => j % n === i) }); w.on('message', r => rows.push(r)); w.on('error', bad); w.on('exit', ok); })));
  if (rows.length !== all.length) throw new Error('some questions are missing');
  rows.sort((a, b) => a.id < b.id ? -1 : 1);
  const sum = (f, r = rows) => r.reduce((s, x) => s + f(x), 0), pct = (a, b = rows.length) => (100 * a / b).toFixed(1).padStart(6) + '%';
  console.log(`${rows.length} questions (${part})\nstored: ${pct(sum(r => r.stored), sum(r => r.text))} of the text, the answer is still in it for ${pct(sum(r => +r.kept))} of the questions\nonly the messages of the person: ${pct(sum(r => r.mine_stored), sum(r => r.text))} of the text\n\nall needed messages are in a prompt of ... tokens`.padEnd(54) + '\n' + ''.padEnd(52) + BUDGETS.map(b => String(b).padStart(7)).join(' ') + '   about the words of the AI, 1000');
  const ai = rows.filter(r => r.kind === 'single-session-assistant');
  for (const w in WAYS) console.log(WAYS[w].padEnd(52) + BUDGETS.map(b => pct(sum(r => +r[w][b]))).join(' ') + `   ${sum(r => +r[w][1000], ai)} of ${ai.length}`);
  for (const other of ['usual', 'all']) console.log(`1000 tokens, question by question: the rule is better than "${WAYS[other]}" on ${sum(r => +(r.rule[1000] && !r[other][1000]))} and worse on ${sum(r => +(!r.rule[1000] && r[other][1000]))}`);
  if (part === 'test') writeFileSync(at('results_what_to_store.json'), '[\n' + rows.map(r => JSON.stringify(r)).join(',\n') + '\n]\n');
}
