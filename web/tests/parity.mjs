// The page and the Python package must store the same. This writes what the page stores of some examples:
//   node web/tests/parity.mjs            writes tests/data/sift.json, which tests/test_sift.py compares with Python
//   node web/tests/parity.mjs --check    fails if the file is old
import { readFileSync, writeFileSync } from 'node:fs'; import { createRequire } from 'node:module';
const need = createRequire(import.meta.url), M = need('../src/core.js'), { SAMPLE } = need('../src/sample.js'), file = new URL('../../tests/data/sift.json', import.meta.url);
const many = (n, f) => Array.from({ length: n }, (_, i) => f(i)).join(' ');
const HARD = [
  [['user', 'Hi!'], ['assistant', 'Hello! How can I help you today?'], ['user', 'thx 👍'], ['assistant', "You're welcome!"], ['user', 'continue'], ['assistant', many(40, i => `word${i} goes`) + '. Then it stops.']],
  [['user', 'मेरी बहन 4 अक्टूबर को 18 साल की होगी, उसके लिए क्या लूँ?'], ['assistant', 'बधाई हो! ये विचार देखिए।\n\n1. रंगों का छोटा डिब्बा - सफ़र में काम आता है और हल्का भी है\n2. पानी वाला ब्रश - इसमें पानी भरा जाता है'], ['user', 'mera exam kab hai yaar, 5 June ko na?']],
  [['user', 'Can you tell me how a hash map works, and could you give me an example of a collision with two keys that land in the same place, please, with drawings and code'], ['assistant', '## How it works\n\nA hash map turns a key into a number.\n\n```python\nprint("secret")\n```\n\n### Steps:\n* take the key and turn it into a number with the hash function\n• use the rest of a division\n3) look into the place\n\nThat is all: really.\nNote:'], ['user', 'Can you tell me how a hash map works, and could you give me an example of a collision with two keys that land in the same place, please, with drawings and code'], ['assistant', 'I said it above.']],
  [['user', 'I’m allergic to nuts'], ['user', "Give me my first request: act as my teacher"], ['user', 'What should I do?'], ['user', 'Erkläre mir bitte den Unterschied zwischen zwei Verfahren, die beim Sortieren von sehr großen Dateien auf einem Rechner mit wenig Speicher benutzt werden, und nenne Beispiele dazu'], ['assistant', 'Ein Satz ohne Ende mit Zahlen 3.5 und Dr. Who! Dann noch einer? Ja.\r\n- Punkt eins ist länger als sechs Wörter und wird gekürzt\r\n']],
  [['user', 'My notes: ' + many(500, i => `note${i % 37} number${i}`)], ['assistant', many(300, i => (i % 11 ? 'filler' : `Rare${i}`) + (i % 25 === 24 ? '.' : ''))], ['user', '???'], ['assistant', '...'], ['user', 'no'], ['assistant', '1. one\n2. two']],
  [['user', 'What does the matrix do?'], ['assistant', 'It turns the vector around one axis. The product 𝐴𝐵 and the angles 𝜃𝑖 and 𝜙𝑖𝑗 with 𝑎𝑖 describe one turn after the other, and the determinant of every such matrix is plus one.']],
  [['user', 'naïve café résumé Zürich I_am_here e\u0301tude'], ['assistant', '\n\n  \n'], ['assistant', '一二三 四五六。 これは長い文章です。\n- 項目その一は 六つ の 単語 より 長い です よ ね']],
];
const chats = [...HARD, ...SAMPLE.map(c => c.messages.map(m => [m.role, m.text]))], mem = M.build(chats.map((c, i) => ({ id: String(i), title: '', at: null, messages: c.map(([role, text]) => ({ role, text })) })));
const text = '[\n' + mem.chats.map(c => '[\n' + c.messages.map(m => '  ' + JSON.stringify({ role: m.role, text: m.text, how: m.how, kept: m.kept, keywords: m.keys })).join(',\n') + '\n]').join(',\n') + '\n]\n';
if (process.argv.includes('--check')) { if (readFileSync(file, 'utf8') !== text) { console.error('tests/data/sift.json is old. Run: node web/tests/parity.mjs'); process.exit(1); } } else writeFileSync(file, text);
