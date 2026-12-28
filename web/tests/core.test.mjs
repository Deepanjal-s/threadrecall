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
const me = text => ({ role: 'user', text }), ai = text => ({ role: 'assistant', text });
test('stores what the person writes and shortens long replies', () => {
  const how = (r, t, b) => M.decide(r, t, b).how, pune = 'Should I take the offer in Pune with 9 lakh or stay in Chennai with 7 lakh? The home loan is 22 lakh, the wedding is on 12 February and mother needs dialysis twice a week in Chennai.';
  for (const t of ['mera exam 5 June ko hai', 'मेरी बहन दिल्ली में रहती है', pune, 'ok, my exam is on Monday', 'thanks, Riya will come too', 'no, 25 seconds', '👍']) assert.deepEqual(M.decide('user', t), { how: 'full', why: 'mine', kept: t });
  const long = M.decide('user', 'word '.repeat(500)); assert.equal(M.count(long.kept), 400); assert.ok(long.kept.endsWith('word…')); assert.equal(long.how, 'short');
  for (const t of ['ok', 'Thanks!', 'yes please', 'okay great, continue', 'Thanks ❤️']) assert.equal(how('user', t), 'skip', t);
  assert.equal(how('assistant', "You're welcome! Tell me if you need more.", me('ok thanks!')), 'skip'); assert.equal(how('assistant', LONG, me('continue')), 'short');
  for (const [t, b] of [['The capital is Canberra.', 'What is the capital?'], ['No.', 'Can I take both?'], ['Use this one: \\d+', 'yes'], ['It is \\d+', 'continue']]) assert.equal(how('assistant', t, me(b)), 'full', t);
  const g = M.decide('assistant', LONG); assert.equal(g.how, 'short'); assert.match(g.kept, /^Here is a plan for your week\.\nMonday - write the first page…\n/); assert.ok(g.kept.length < LONG.length / 2);
  assert.equal(M.gist('Use this:\n```js\n\nfind(1)\nsecret_code()\n```\nDone:'), 'Use this:\nfind(1)\nDone:');
});
test('a short answer is stored with its question', () => {
  const kept = (t, q) => M.decide('user', t, ai(q)).kept;
  assert.equal(kept('Yes', 'Often amoxicillin. Are you allergic to penicillin?'), '(Are you allergic to penicillin?) Yes'); assert.equal(kept('the right', 'Which knee hurts?'), '(Which knee hurts?) the right');
  assert.equal(kept('no, yes, no', 'Tell me:\n1. Do you smoke?\n2. Do you drink?\n3. Any allergies?'), '(Do you smoke? Do you drink? Any allergies?) no, yes, no');
  for (const [t, q] of [['yes please', 'Would you like a table?'], ['yes', 'Shall I go on?'], ['thanks', 'What do you like to eat?'], ['yes', 'That is right.']]) assert.equal(kept(t, q), '', q);
  assert.equal(kept('What is a mutex?', 'Which language do you use?'), 'What is a mutex?');
  const E = M.build([{ id: 'x', title: 'Medicine', at: null, messages: [me('What helps against an infection?'), ai('Often amoxicillin. Are you allergic to penicillin?'), me('Yes'), ai('Then do not take amoxicillin.')] }]);
  const top = M.pack(E, M.search(E, 'am I allergic to penicillin?'), 500)[0]; assert.deepEqual(top.lines.map(l => l.text), ['(Are you allergic to penicillin?) Yes', 'Then do not take amoxicillin.']);
  assert.equal(E.sum.kept, E.sum.all + '(Are you allergic to penicillin?) '.length);
  assert.deepEqual(M.build([{ id: 'x', title: '', at: null, messages: [ai('Do you smoke?'), me('no'), ai('Do you drink?'), me('no'), ai('Do you drink?'), me('no')] }]).chats[0].messages.map(m => m.why), ['all', 'answer', 'all', 'answer', 'all', 'again']);
});
test('a photo or a pasted text keeps its place between two replies', () => {
  const c = chatgpt('Skin', [['user', 'What cream helps?'], ['assistant', 'Use a plain cream.'], ['user', ''], ['assistant', 'This looks like ringworm.'], ['user', '']]);
  c.mapping.m2.message.content = { content_type: 'multimodal_text', parts: [{ content_type: 'image_asset_pointer' }] }; c.mapping.m4.message.metadata.attachments = [{ name: 'blood test.pdf' }];
  assert.deepEqual(texts(M.readChats([c])), ['What cream helps?', 'Use a plain cream.', '[image]', 'This looks like ringworm.', '[blood test.pdf]']);
  const d = claude('Skin', [['human', 'Check this'], ['assistant', 'Fine.'], ['human', ''], ['assistant', 'Better.'], ['human', '']]);
  d.chat_messages[0].attachments = [{ file_name: '', extracted_content: 'My name is Asha.' }]; d.chat_messages[2].attachments = [{ file_name: 'a.txt', extracted_content: 'I live in Kochi.' }]; d.chat_messages[4].files = [{ file_name: 'x.png' }];
  assert.deepEqual(texts(M.readChats([d])), ['Check this\nMy name is Asha.', 'Fine.', 'I live in Kochi.', 'Better.', '[x.png]']);
});
test('half an emoji does no harm', () => { const c = M.readChats([chatgpt('Bad \ud83d', [['user', 'Good \ud83d day \ud83d\ude00'], ['assistant', 'ok']])])[0]; assert.equal(c.title, 'Bad \ufffd'); assert.equal(c.messages[0].text, 'Good \ufffd day \ud83d\ude00'); });
test('the pieces of a message give back the whole text', () => {
  for (const c of M.build(structuredClone(SAMPLE)).chats) for (const m of c.messages) { const p = M.pieces(m); assert.equal(p.map(x => x[0]).join(''), m.text); if (m.how === 'short') { const kept = p.filter(x => x[1] === 1).map(x => x[0]).join('\n'); assert.equal(kept, m.kept.replace(/…$/gm, '')); assert.equal(p.filter(x => x[1] === 2).length, m.keys.length); } }
});
test('finds the right chat for every example question', () => {
  const E = M.engine(); E.sample(SAMPLE); const first = SAMPLE_QUESTIONS.map(q => E.ask(q).found[0].title);
  assert.deepEqual(first, ['First day at the internship', 'Hackathon team and idea', 'Three days in Shimla', 'Present for my sister', 'Running without knee pain']);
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
test('a decision belongs to the message, also when the chat changes', async () => {
  const E = M.engine(), open = (...c) => E.open([file(JSON.stringify(c), 'c.json')]), day = '2026-03-01', old = [['user', 'My budget is 9000 rupees.'], ['assistant', 'Good.'], ['user', 'My old phone is blue.']];
  await open(chatgpt('Money', old, day)); E.set(0, 2, 'skip');
  const v = await open(chatgpt('Money', [['user', 'My rent is 7000 rupees.'], ['assistant', 'Noted.'], ...old], day)); assert.deepEqual(v.chats[0].messages.map(m => m.how), ['full', 'full', 'full', 'full', 'skip']);
});
test('a second export adds its chats, and an older one removes nothing', async () => {
  const E = M.engine(), open = (...c) => E.open([file(JSON.stringify(c), 'c.json')]), long = chatgpt('Trip', [['user', 'We go to Munnar.'], ['assistant', 'Nice.'], ['user', 'The bus is at 7.'], ['assistant', 'Good.']]), short = chatgpt('Trip', [['user', 'We go to Munnar.'], ['assistant', 'Nice.']]);
  assert.deepEqual((await open(short, two[0])).news, { added: 2, changed: 0 }); assert.deepEqual((await open(long)).news, { added: 0, changed: 1 });
  let v = await open(short); assert.deepEqual(v.news, { added: 0, changed: 0 }); assert.equal(v.chats.find(c => c.title === 'Trip').messages.length, 4);
  const F = M.engine(); F.restore(structuredClone(E.save())); v = await F.open([file(JSON.stringify([claude('Run', [['human', 'I run 5 km.'], ['assistant', 'Well done.']])]), 'claude.json')]);
  assert.deepEqual(v.news, { added: 1, changed: 0 }); assert.equal(v.sum.chats, 3); assert.equal(v.full, false); assert.equal(F.ask('Munnar').found[0].title, 'Trip'); assert.equal(F.ask('Bruno').full, false); assert.equal(F.ask('run').full, true);
  assert.deepEqual(v.chats.map((c, i) => F.chat(i).full), v.chats.map(c => c.title === 'Run')); assert.deepEqual(F.set(v.chats.findIndex(c => c.title === 'Trip'), 0, 'skip').sum, v.sum);
  v = await F.open([file(JSON.stringify([long, two[0]]), 'c.json')]); assert.equal(v.full, true); assert.deepEqual(v.news, { added: 0, changed: 0 });
  F.sample(SAMPLE); assert.equal((await F.open([file(JSON.stringify(two), 'c.json')])).sum.chats, 2);
});
test('a second tab joins with what is saved now', async () => {
  const f = c => [file(JSON.stringify([c]), 'c.json')], A = M.engine(), B = M.engine(), titles = r => r.chats.map(c => c[1]), run = claude('Run', [['human', 'I run 5 km.'], ['assistant', LONG]]);
  A.sample(SAMPLE); B.sample(SAMPLE); assert.equal(A.save(), null); await A.open(f(two[1])); let saved = structuredClone(A.save());
  const v = await B.open(f(run), saved); assert.deepEqual(v.news, { added: 1, changed: 0 }); saved = structuredClone(B.save()); assert.deepEqual(titles(saved), ['First', 'Run']);
  A.set(0, 0, 'skip'); saved = structuredClone(A.update(saved)); assert.deepEqual(titles(saved), ['First', 'Run']); assert.equal(saved.chats[0][3][0][2], 'skip');
  B.set(1, 0, 'skip'); saved = structuredClone(B.update(saved)); assert.deepEqual(saved.chats.map(c => c[3][0][2]), ['skip', 'skip']);
  A.set(0, 0, null); saved = structuredClone(A.update(saved)); assert.deepEqual(saved.chats.map(c => c[3][0][2]), ['full', 'skip']); // taken back here, the other one stays
  /* The first chat was deleted in another tab: a decision here does not bring it back, a file does */
  const less = { ...saved, chats: saved.chats.slice(1) }; B.set(1, 0, null); assert.deepEqual(titles(B.update(less)), ['Run']);
});
test('what is saved does not hold the text that was left out', async () => { const E = M.engine(); await E.open([file(JSON.stringify(two), 'c.json')]); const s = JSON.stringify(E.save()); assert.match(s, /Bruno/); assert.doesNotMatch(s, /Take one free evening/); });
test('a message sent twice is stored once', () => { const c = M.build(M.readChats([chatgpt('Twice', [['user', 'My bus leaves at 7.'], ['assistant', 'I will remember it.'], ['user', 'My bus leaves at 7.'], ['assistant', 'It leaves soon.']])])); assert.deepEqual(c.chats[0].messages.map(m => m.why), ['mine', 'all', 'again', 'all']); });
const HILLS = 'The order is fine. ' + 'Green tea grows on hills and needs rain. '.repeat(40), TEA = M.build([1, 2, 3, 4].map(n => ({ id: 't' + n, title: 'Tea', at: '2026-01-0' + n, messages: [{ role: 'user', text: `My tea order number ${n} is late.` }, { role: 'assistant', text: HILLS }] })), () => 'full');
const roles = found => found.flatMap(f => f.lines.map(l => l.m.role[0])).join('');
test('my messages go into the prompt before long replies', () => {
  const hits = M.search(TEA, 'tea order');
  assert.equal(roles(M.pack(TEA, hits, 200)), 'uuuu'); assert.equal(roles(M.pack(TEA, hits, 1000)).match(/a/g).length, 2); assert.equal(roles(M.pack(TEA, hits, 4000)), 'uauauaua');
});
test('a question for the words of the AI gets its replies first', () => assert.match(roles(M.pack(TEA, M.search(TEA, 'what did you say about my tea order?'), 600, true)), /^ua/));
test('a prompt is never larger than asked for, and never empty', () => {
  for (const q of ['tea order', 'hills and rain']) for (const size of [20, 60, 200, 500, 1000]) { const found = M.pack(TEA, M.search(TEA, q), size), text = M.prompt(found, ''); assert.ok(roles(found)); assert.ok(M.tokens(text) - M.tokens(M.prompt([], '')) <= size + 2 * found.length, `${q} ${size} ${M.tokens(text)}`); }
});
test('a long reply that matches best gets at most half of the space', () => {
  const T = M.build([{ id: 'x', title: 'Garden', at: null, messages: [{ role: 'user', text: 'How do I start?' }, { role: 'assistant', text: 'Saffron grows from a bulb. ' + 'Water it once a week and wait. '.repeat(200) }] },
    ...[1, 2, 3].map(n => ({ id: 'y' + n, title: 'Food', at: null, messages: [{ role: 'user', text: `I bought saffron ${n} times and gave it to my mother and my sister for the wedding.` }, { role: 'assistant', text: 'Nice.' }] }))], () => 'full');
  const hits = M.search(T, 'saffron bulb'), found = M.pack(T, hits, 400), long = found[0].lines.find(l => l.m.role === 'assistant');
  assert.equal(found[0].chat.title, 'Garden'); assert.ok(long && long.text.startsWith('Saffron grows from a bulb.') && long.text.endsWith('…')); assert.ok(M.tokens(long.text) <= 200); assert.equal(roles(found).match(/u/g).length, 4);
});
