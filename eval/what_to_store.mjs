// Measures the storing rule of web/src/core.js on LongMemEval_s. Needs Node 22 or later and the data file:
//   node eval/what_to_store.mjs longmemeval_s_cleaned.json             the 359 questions kept for the test
//   node eval/what_to_store.mjs longmemeval_s_cleaned.json practice    the 120 questions used to choose the settings
// "Store everything" and "the rule" use the same search. An answer counts as found only if the needed message is in the
// prompt and, where it was shortened, at least 80% of the words of the known answer that were in it are still there.
import { readFileSync, writeFileSync } from 'node:fs'; import { createRequire } from 'node:module'; import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads'; import { availableParallelism } from 'node:os';
const at = f => new URL(f, import.meta.url), M = createRequire(import.meta.url)('../web/src/core.js'), BUDGETS = [500, 1000, 2000, 4000];

if (!isMainThread) {
  const STOP = new Set('a an the of to in on at for and or but is are was were be been i my me you your it its that this with as by from do does did have has had what which who when where how why can could would will about there their they we our he she his her not no so if any some'.split(' '));
  const still = (full, kept, answer) => { const f = new Set(M.words(full)), a = [...new Set(M.words(answer))].filter(w => !STOP.has(w) && f.has(w)); if (!a.length) return kept.length >= .9 * full.length; const k = new Set(M.words(kept)); return a.filter(w => k.has(w)).length >= .8 * a.length; };
  const one = q => {
    const groups = new Map(), chats = q.sessions.map((s, i) => ({ id: String(i), title: '', at: null, messages: s.map((t, j) => { const key = i + ':' + j; if (t.has_answer) groups.set(q.ids[i], [...(groups.get(q.ids[i]) || []), key]); return { role: t.role, text: M.clean(t.content), at: null, key, needed: !!t.has_answer }; }) }));
    const row = { id: q.id, kind: q.kind, asksForReply: M.asksForReply(q.question) };
    for (const mode of ['everything', 'rule']) {
      const mem = M.build(chats, mode === 'rule' ? {} : Object.fromEntries(chats.flatMap(c => c.messages.map((m, i) => [c.id + ':' + i, 'full'])))), hits = M.search(mem, q.question);
      const cover = lines => { const good = new Set(lines.filter(l => l.m.needed && (l.text.length === l.m.text.length || still(l.m.text, l.text, q.answer))).map(l => l.m.key)), g = [...groups.values()].map(k => k.some(x => good.has(x))); return { one: g.some(Boolean), all: g.every(Boolean) }; };
      const lines = (b, open) => M.pack(mem, hits, b, open).flatMap(p => p.lines), out = row[mode] = { text: mem.sum.all, stored: mem.sum.kept, answerKept: cover(chats.flatMap(c => c.messages.map(m => ({ m, text: m.kept })))).all };
      for (const b of BUDGETS) { out[b] = cover(lines(b, false)); out[b].allOpen = cover(lines(b, row.asksForReply)).all; }
    }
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
  const sum = f => rows.reduce((s, r) => s + f(r), 0), pct = f => (100 * sum(f) / rows.length).toFixed(1).padStart(6) + '%', line = (t, f) => console.log(t.padEnd(66) + f('everything') + ' ' + f('rule'));
  console.log(`${rows.length} questions (${part})\n${''.padEnd(66)}  store    the\n${''.padEnd(66)}    all   rule`);
  line('text that is stored', m => (100 * sum(r => r[m].stored) / sum(r => r[m].text)).toFixed(1).padStart(6) + '%'); line('the answer is still in the memory', m => pct(r => r[m].answerKept));
  for (const b of BUDGETS) { line(`${b} tokens: at least one needed message`, m => pct(r => r[m][b].one)); line(`${b} tokens: all needed messages`, m => pct(r => r[m][b].all)); line(`${b} tokens: all needed, full replies if the question asks for them`, m => pct(r => r[m][b].allOpen)); }
  const better = sum(r => r.rule[1000].allOpen && !r.everything[1000].allOpen), worse = sum(r => !r.rule[1000].allOpen && r.everything[1000].allOpen); console.log(`1000 tokens, question by question: the rule is better on ${better} and worse on ${worse}`);
  const ai = rows.filter(r => r.kind === 'single-session-assistant'); console.log(`questions about the words of the AI: ${ai.length}, all needed in 1000 tokens: store all ${ai.filter(r => r.everything[1000].allOpen).length}, rule ${ai.filter(r => r.rule[1000].all).length}, rule with full replies ${ai.filter(r => r.rule[1000].allOpen).length}`);
  if (part === 'test') writeFileSync(at('results_what_to_store.json'), '[\n' + rows.map(r => JSON.stringify(r)).join(',\n') + '\n]\n');
}
