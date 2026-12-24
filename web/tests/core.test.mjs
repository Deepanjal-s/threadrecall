// node --test web/tests/core.test.mjs
import test from 'node:test'; import assert from 'node:assert/strict'; import { createRequire } from 'node:module'; import { zip, chatgpt, claude } from './make.mjs';
const need = createRequire(import.meta.url), M = need('../src/core.js'), { SAMPLE, SAMPLE_QUESTIONS } = need('../src/sample.js');
const file = (data, name = 'export.zip') => new File([data], name), texts = chats => chats.flatMap(c => c.messages.map(m => m.text));
const LONG = 'Here is a plan for your week.\n\n1. Monday - write the first page and send it to your friend before the evening\n2. Tuesday - read the chapter about graphs and solve three old exercises\n\nTake one free evening.';
const two = [chatgpt('Second', [['user', 'My dog is called Bruno.'], ['assistant', LONG]], '2026-03-01'), chatgpt('First', [['user', 'I live in Mysuru.'], ['assistant', 'Nice.']], '2026-01-01')];

test('reads a ChatGPT ZIP and sorts the chats by date', async () => {
  const c = await M.readFiles([file(zip({ 'chat.html': '<html>', 'conversations.json': JSON.stringify(two), 'user.json': '{}' }))]);
  assert.deepEqual(c.map(x => x.title), ['First', 'Second']); assert.equal(c[1].messages.length, 2); assert.equal(c[0].at, '2026-01-01T10:00:00.000Z');
});
test('reads numbered parts, parts in a folder, stored files and ZIP64', async () => {
  const parts = { 'x/conversations-000.json': JSON.stringify([two[0]]), 'x/conversations-001.json': JSON.stringify([two[1]]), 'x/shared_conversations.json': '[]' };
  for (const how of [{}, { method: 0 }, { big: true }, { big: true, method: 0 }]) assert.deepEqual((await M.readFiles([file(zip(parts, how))])).map(x => x.title), ['First', 'Second'], JSON.stringify(how));
});
test('says how far it is', async () => { const said = []; await M.readFiles([file(zip({ 'conversations.json': JSON.stringify(two) }))], t => said.push(t)); assert.match(said[0], /^Unpacking, \d+%$/); assert.equal(said.at(-1), 'Reading the chats'); });
test('reads a Claude export and a plain JSON file', async () => {
  const c = await M.readFiles([file(JSON.stringify([claude('Trip', [['human', 'We go to Munnar in May.'], ['assistant', 'Good idea.']])]), 'conversations.json')]);
  assert.deepEqual(c[0].messages.map(m => [m.role, m.text]), [['user', 'We go to Munnar in May.'], ['assistant', 'Good idea.']]);
});
test('follows only the version of the chat that was seen last', () => {
  const c = chatgpt('Edit', [['user', 'old question'], ['assistant', 'old reply']]);
  c.mapping.sys.children.push('n0'); c.mapping.n0 = { id: 'n0', parent: 'sys', children: ['n1'], message: { author: { role: 'user' }, content: { content_type: 'text', parts: ['new question'] }, metadata: {} } }; c.mapping.n1 = { id: 'n1', parent: 'n0', children: [], message: { author: { role: 'assistant' }, content: { content_type: 'text', parts: ['new reply'] }, metadata: {} } };
  c.current_node = 'n1'; assert.deepEqual(texts(M.readChats([c])), ['new question', 'new reply']);
  delete c.current_node; assert.deepEqual(texts(M.readChats([c])), ['new question', 'new reply']);
});
test('leaves out tools, code runs, thoughts and hidden messages, and joins a reply in parts', () => {
  const c = chatgpt('Tools', [['user', 'Plot it'], ['assistant', 'I start.'], ['tool', 'output'], ['assistant', 'import x'], ['assistant', 'hmm'], ['assistant', 'Done\ue200cite\ue202turn0search1\ue201, **see** above【3†source】.'], ['user', 'hidden']]);
  c.mapping.m3.message.recipient = 'python'; c.mapping.m4.message.content = { content_type: 'thoughts', thoughts: [] }; c.mapping.m6.message.metadata.is_visually_hidden_from_conversation = true;
  c.mapping.m0.message.content = { content_type: 'multimodal_text', parts: [{ content_type: 'image_asset_pointer' }, 'Plot it'] };
  assert.deepEqual(M.readChats([c])[0].messages.map(m => [m.role, m.text]), [['user', 'Plot it'], ['assistant', 'I start.\nDone, see above.']]);
});
test('a loop in the tree does not hang', () => { const c = chatgpt('Loop', [['user', 'a b c'], ['assistant', 'd e f']]); c.mapping.sys.parent = 'm1'; assert.equal(M.readChats([c]).length, 1); });
test('explains what is wrong with a file', async () => {
  const bad = async (f, why) => assert.rejects(M.readFiles([f]), why);
  await bad(file(zip({ 'photo.txt': 'x' })), /no conversations\.json/); await bad(file('hello', 'a.json'), /not an export/); await bad(file('[]', 'a.json'), /No chats found/); await bad(file('null', 'a.json'), /No chats found/);
  await bad(file(zip({ 'conversations.json': '[]' }).subarray(0, 40)), /not complete/); await bad(file(zip({ 'conversations.json': '[]' }, { flags: 1 })), /password/);
});
test('stores what is about the person and shortens the rest', () => {
  const how = (r, t) => M.decide(r, t).how, why = (r, t) => M.decide(r, t).why;
  assert.equal(why('user', 'My sister starts college in June, can you help me choose a laptop?'), 'mine'); assert.equal(why('user', 'mera exam 5 June ko hai'), 'mine'); assert.equal(why('user', 'मेरी बहन दिल्ली में रहती है'), 'mine');
  const general = 'Explain how a hash table works and what happens when two keys land in the same place, with a drawing, a table of the costs and three short examples in Python'; assert.equal(why('user', 'Can you tell me ' + general), 'topic'); assert.equal(M.count(M.decide('user', general).kept), 25);
  for (const t of ['ok', 'Thanks!', 'yes please', 'okay great, continue', '👍']) assert.equal(how('user', t), t === '👍' ? 'full' : 'skip', t);
  assert.equal(M.decide('assistant', "You're welcome! Tell me if you need more.", 'ok thanks!').how, 'skip'); assert.equal(M.decide('assistant', LONG, 'continue').how, 'short'); assert.equal(M.decide('assistant', 'The capital is Canberra.', 'What is the capital?').how, 'full');
  for (const t of ['ok, my exam is on Monday', 'thanks, Riya will come too', 'no, 25 seconds']) assert.equal(how('user', t), 'full', t);
  const g = M.decide('assistant', LONG); assert.equal(g.how, 'short'); assert.match(g.kept, /^Here is a plan for your week\.\nMonday - write/); assert.ok(g.kept.length < LONG.length / 2);
  assert.doesNotMatch(M.gist('Use this:\n```\nsecret_code()\n```\nDone:'), /secret_code/);
});
test('the pieces of a message give back the whole text', () => {
  for (const c of M.build(structuredClone(SAMPLE)).chats) for (const m of c.messages) { const p = M.pieces(m); assert.equal(p.map(x => x[0]).join(''), m.text); if (m.how === 'short') { const kept = p.filter(x => x[1] === 1).map(x => x[0]).join('\n'); assert.equal(kept, m.kept); assert.equal(p.filter(x => x[1] === 2).length, m.keys.length); } }
});
test('finds the right chat for every example question', () => {
  const E = M.engine(); E.sample(SAMPLE); const first = SAMPLE_QUESTIONS.map(q => E.ask(q).found[0].title);
  assert.deepEqual(first, ['Better search at work', 'Hackathon team and idea', 'Three days in Shimla', 'Present for my sister', 'Running without knee pain']);
  assert.equal(E.ask('zebra').found.length, 0); assert.equal(E.ask('zebra').prompt, ''); assert.equal(E.ask('???').found.length, 0);
});
test('opens the full reply only when the question asks for the words of the AI', () => {
  for (const q of ['What did you suggest for the trip?', 'Remind me of the name of that shop', 'what was your advice about shoes', 'In our last chat about birds, how many were there?']) assert.ok(M.asksForReply(q), q);
  for (const q of ['Can you tell me my shoe size?', 'When is my exam?', 'Could you give me the date of the trip?']) assert.ok(!M.asksForReply(q), q);
  const E = M.engine(); E.sample(SAMPLE); const a = E.ask('What did you suggest for Shimla?', 2000); assert.match(a.prompt, /Toy train to Kalka - slow and green, with more than a hundred tunnels, a good end before the way home/); assert.doesNotMatch(E.ask('Shimla trip', 2000).prompt, /a good end before the way home/);
});
test('keeps to the space in the prompt and always gives the best part', () => {
  const E = M.engine(); E.sample(SAMPLE); for (const b of [30, 100, 500, 4000]) { const a = E.ask('hackathon bus tracker app', b); assert.ok(a.found.length >= 1); const sum = a.found.reduce((s, f) => s + f.lines.reduce((x, l) => x + M.tokens(l.parts.map(p => p[0]).join('')), 0), 0); assert.ok(sum <= b + 1, `${sum} > ${b}`); }
});
test('decisions of the person count, survive a visit and can be taken back', async () => {
  const E = M.engine(), f = () => file(zip({ 'conversations.json': JSON.stringify(two) })); let v = await E.open([f()]); assert.equal(v.chats[1].messages[1].how, 'short'); const before = v.sum.kept;
  v = E.set(1, 1, 'full'); assert.equal(v.chats[1].messages[1].how, 'full'); assert.ok(v.sum.kept > before); assert.equal(v.sum.why.you.n, 1); assert.equal(E.ask('chapter about graphs').found.length, 1);
  v = E.set(1, 0, 'skip'); assert.equal(E.ask('Bruno').found.length, 0);
  const saved = structuredClone(E.save()), F = M.engine(); const r = F.restore(saved); assert.equal(r.full, false); assert.deepEqual(r.sum, v.sum); assert.equal(F.ask('Bruno').found.length, 0); assert.equal(F.ask('Mysuru').found[0].title, 'First');
  v = await F.open([f()]); assert.equal(v.chats[1].messages[0].how, 'skip'); assert.equal(v.chats[1].messages[1].how, 'full');
  F.set(1, 0, null); v = F.set(1, 1, null); assert.equal(v.sum.kept, before); assert.equal(v.sum.why.you, undefined);
});
test('what is saved does not hold the text that was left out', async () => { const E = M.engine(); await E.open([file(JSON.stringify(two), 'c.json')]); const s = JSON.stringify(E.save()); assert.match(s, /Bruno/); assert.doesNotMatch(s, /Take one free evening/); });
test('a message sent twice is stored once', () => { const c = M.build(M.readChats([chatgpt('Twice', [['user', 'My bus leaves at 7.'], ['assistant', 'I will remember it.'], ['user', 'My bus leaves at 7.'], ['assistant', 'It leaves soon.']])])); assert.deepEqual(c.chats[0].messages.map(m => m.why), ['mine', 'all', 'again', 'all']); });
const HILLS = 'The order is fine. ' + 'Green tea grows on hills and needs rain. '.repeat(40), TEA = M.build([1, 2, 3, 4].map(n => ({ id: 't' + n, title: 'Tea', at: '2026-01-0' + n, messages: [{ role: 'user', text: `My tea order number ${n} is late.` }, { role: 'assistant', text: HILLS }] })), Object.fromEntries([1, 2, 3, 4].flatMap(n => [['t' + n + ':0', 'full'], ['t' + n + ':1', 'full']])));
const roles = found => found.flatMap(f => f.lines.map(l => l.m.role[0])).join('');
test('my messages go into the prompt before long replies', () => {
  const hits = M.search(TEA, 'tea order');
  assert.equal(roles(M.pack(TEA, hits, 200)), 'uuuu'); assert.equal(roles(M.pack(TEA, hits, 1000)).match(/a/g).length, 2); assert.equal(roles(M.pack(TEA, hits, 4000)), 'uauauaua');
});
test('a question for the words of the AI gets its replies first', () => assert.match(roles(M.pack(TEA, M.search(TEA, 'what did you say about my tea order?'), 600, true)), /^ua/));
test('a prompt is never larger than asked for, and never empty', () => {
  for (const q of ['tea order', 'hills and rain']) for (const size of [20, 60, 200, 500, 1000]) { const found = M.pack(TEA, M.search(TEA, q), size), text = M.prompt(found, ''); assert.ok(roles(found)); assert.ok(M.tokens(text) - M.tokens(M.prompt([], '')) <= size + 2 * found.length, `${q} ${size} ${M.tokens(text)}`); }
});
