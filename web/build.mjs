// Puts the parts into one file that works without a server and without the internet: node build.mjs
import { readFileSync, writeFileSync } from 'node:fs';
const at = f => new URL(f, import.meta.url), read = f => readFileSync(at(f), 'utf8');
const safe = s => s.replace(/<\/script/gi, '<\\/script');
const parts = { '/*CORE*/': safe(read('src/core.js')), '/*SAMPLE*/': safe(read('src/sample.js')), '/*TEST*/[]': JSON.stringify(JSON.parse(read('src/test-numbers.json')).rows) };
let page = read('src/page.html'); for (const [mark, text] of Object.entries(parts)) { if (page.split(mark).length !== 2) throw new Error('Missing: ' + mark); page = page.replace(mark, () => text); }
if (process.argv.includes('--check')) { if (read('index.html') !== page) { console.error('web/index.html is old. Run: node web/build.mjs'); process.exit(1); } } else writeFileSync(at('index.html'), page);
