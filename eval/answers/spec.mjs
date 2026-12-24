// Which messages go into the prompt of every test question, as places in the data and not as text:
//   node eval/answers/spec.mjs longmemeval_s_cleaned.json spec.json [part/parts]
// The arms use the same search (web/src/core.js):
//   all     every message stored in full        rule    the storing rule, full replies when the question asks for the AI's words
//   memory  the storing rule, nothing else      late    everything stored and searched, shortened only when the prompt is written
// A line is [session, turn, "full" or "kept", number of letters or null].
import { readFileSync, writeFileSync } from 'node:fs'; import { createRequire } from 'node:module';
const at = f => new URL(f, import.meta.url), M = createRequire(import.meta.url)('../../web/src/core.js'), practice = new Set(JSON.parse(readFileSync(at('../what_to_store_practice.json'), 'utf8')));
const [file, out, share = '1/1'] = process.argv.slice(2), [part, parts] = share.split('/').map(Number), spec = {};
const questions = JSON.parse(readFileSync(file, 'utf8')).filter(q => !practice.has(q.question_id) && q.haystack_sessions.some(s => s.some(t => t.has_answer))).filter((_, i) => i % parts === part - 1);
for (const q of questions) {
  const make = () => q.haystack_sessions.map((s, i) => ({ id: String(i), title: '', at: null, messages: s.map(t => ({ role: t.role, text: M.clean(t.content), at: null })) }));
  const chats = make(), all = M.build(chats, Object.fromEntries(chats.flatMap(c => c.messages.map((m, i) => [c.id + ':' + i, 'full'])))), rule = M.build(make()), arms = spec[q.question_id] = {};
  const order = q.haystack_dates.map((d, i) => [d, i]).sort((a, b) => a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1]).reduce((o, [, i], n) => (o[i] = n, o), {});
  const lines = (mem, hits, budget, open) => M.pack(mem, hits, budget, open).flatMap(p => p.lines.filter(l => l.text).map(l => {
    const base = l.text.length === l.m.text.length || l.text.length > l.m.kept.length ? 'full' : 'kept', whole = base === 'full' ? l.m.text : l.m.kept; return [p.hit.chat, l.x, base, l.text.length < whole.length ? l.text.length : null]; })).sort((a, b) => order[a[0]] - order[b[0]] || a[1] - b[1]);
  const hitsAll = M.search(all, q.question), hitsRule = M.search(rule, q.question), open = M.asksForReply(q.question);
  const late = hitsAll.map(h => ({ ...h, at: h.at.filter(x => rule.chats[h.chat].messages[x].how !== 'skip') })).filter(h => h.at.length);
  for (const b of [1000, 4000]) { arms['all_' + b] = lines(all, hitsAll, b); arms['rule_' + b] = lines(rule, hitsRule, b, open); arms['memory_' + b] = lines(rule, hitsRule, b); arms['late_' + b] = lines(rule, late, b); }
  arms.all_top5 = lines(all, hitsAll.slice(0, 5), 1e9);
}
writeFileSync(out, JSON.stringify(spec)); console.log(Object.keys(spec).length, 'questions');
