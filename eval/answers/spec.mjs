// Which messages go into the prompt of every test question, as places in the data and not as text:
//   node eval/answers/spec.mjs longmemeval_s_cleaned.json spec.json [part/parts]
// The arms are explained in README.md. A line is [session, turn, "full" or "kept", number of letters or null].
import { readFileSync, writeFileSync } from 'node:fs'; import { createRequire } from 'node:module';
const at = f => new URL(f, import.meta.url), M = createRequire(import.meta.url)('../../web/src/core.js'), practice = new Set(JSON.parse(readFileSync(at('../what_to_store_practice.json'), 'utf8')));
const [file, out, share = '1/1'] = process.argv.slice(2), [part, parts] = share.split('/').map(Number), spec = {};
const questions = JSON.parse(readFileSync(file, 'utf8')).filter(q => !practice.has(q.question_id) && q.haystack_sessions.some(s => s.some(t => t.has_answer))).filter((_, i) => i % parts === part - 1);
/* The usual way: whole entries with their full replies, from the best match on. The last one is cut to fit. */
function usual(mem, hits, budget) {
  const found = []; let left = budget;
  for (const hit of hits) {
    const lines = []; left -= 6; // date and title
    for (const x of hit.at) { const m = mem.chats[hit.chat].messages[x], text = m.kept.slice(0, Math.max(0, left - 1) * 4); if (text) { lines.push({ m, x, text }); left -= 1 + M.tokens(text); } }
    if (lines.length) found.push({ hit, lines }); if (left < 10) break;
  }
  return found;
}
for (const q of questions) {
  const make = () => q.haystack_sessions.map((s, i) => ({ id: String(i), title: '', at: null, messages: s.map(t => ({ role: t.role, text: M.clean(t.content), at: null })) }));
  const chats = make(), all = M.build(chats, Object.fromEntries(chats.flatMap(c => c.messages.map((m, i) => [c.id + ':' + i, 'full'])))), rule = M.build(make()), arms = spec[q.question_id] = {};
  const order = q.haystack_dates.map((d, i) => [d, i]).sort((a, b) => a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1]).reduce((o, [, i], n) => (o[i] = n, o), {});
  const places = found => found.flatMap(f => f.lines.filter(l => l.text).map(l => {
    const full = l.m.text.startsWith(l.text), whole = full ? l.m.text : l.m.kept; return [f.hit.chat, l.x, full ? 'full' : 'kept', l.text.length < whole.length ? l.text.length : null]; })).sort((a, b) => order[a[0]] - order[b[0]] || a[1] - b[1]);
  const role = (h, x) => all.chats[h.chat].messages[x].role, some = (hits, ok) => hits.map(h => ({ ...h, at: h.at.filter(x => ok(h, x)) })).filter(h => h.at.length);
  const hits = M.search(all, q.question), few = M.search(rule, q.question), open = M.asksForReply(q.question);
  for (const b of [1000, 4000]) { arms['all_' + b] = places(M.pack(all, hits, b, open)); arms['rule_' + b] = places(M.pack(rule, few, b, open)); arms['memory_' + b] = places(M.pack(rule, few, b)); arms['usual_' + b] = places(usual(all, hits, b)); }
  arms.mine_1000 = places(usual(all, some(hits, (h, x) => role(h, x) === 'user'), 1000));
  arms.late_1000 = places(M.pack(rule, some(hits, (h, x) => rule.chats[h.chat].messages[x].how !== 'skip'), 1000, open));
  arms.usual_top5 = places(usual(all, hits.slice(0, 5), 1e9));
}
writeFileSync(out, JSON.stringify(spec)); console.log(Object.keys(spec).length, 'questions');
