// Small helpers that make export files for the tests.
import { deflateRawSync, crc32 } from 'node:zlib';
const u16 = n => { const b = Buffer.alloc(2); b.writeUInt16LE(n); return b; }, u32 = n => { const b = Buffer.alloc(4); b.writeUInt32LE(n >>> 0); return b; }, u64 = n => { const b = Buffer.alloc(8); b.writeBigUInt64LE(BigInt(n)); return b; };
/** files: { name: text }. big = write every size and place in the ZIP64 way, as for files above 4 GB. */
export function zip(files, { method = 8, flags = 0, big = false } = {}) {
  const parts = [], dir = []; let at = 0;
  for (const [name, text] of Object.entries(files)) {
    const raw = Buffer.from(text), data = method === 8 ? deflateRawSync(raw) : raw, n = Buffer.from(name), local = Buffer.from('local-extra!');
    const sizes = big ? [u32(0xffffffff), u32(0xffffffff)] : [u32(data.length), u32(raw.length)], extra = big ? Buffer.concat([u16(1), u16(24), u64(raw.length), u64(data.length), u64(at)]) : Buffer.alloc(0);
    const head = Buffer.concat([u32(0x04034b50), u16(20), u16(flags), u16(method), u32(0), u32(crc32(raw)), ...sizes, u16(n.length), u16(local.length), n, local]);
    dir.push(Buffer.concat([u32(0x02014b50), u16(20), u16(20), u16(flags), u16(method), u32(0), u32(crc32(raw)), ...sizes, u16(n.length), u16(extra.length), u16(0), u16(0), u16(0), u32(0), u32(big ? 0xffffffff : at), n, extra]));
    parts.push(head, data); at += head.length + data.length;
  }
  const list = Buffer.concat(dir), count = dir.length;
  if (big) parts.push(list, Buffer.concat([u32(0x06064b50), u64(44), u16(45), u16(45), u32(0), u32(0), u64(count), u64(count), u64(list.length), u64(at)]), Buffer.concat([u32(0x07064b50), u32(0), u64(at + list.length), u32(1)]), Buffer.concat([u32(0x06054b50), u16(0), u16(0), u16(0xffff), u16(0xffff), u32(0xffffffff), u32(0xffffffff), u16(0)]));
  else parts.push(list, Buffer.concat([u32(0x06054b50), u16(0), u16(0), u16(count), u16(count), u32(list.length), u32(at), u16(0)]));
  return Buffer.concat(parts);
}
/** turns: [role, text] pairs, in order. Adds the hidden nodes that a real export has. */
export function chatgpt(title, turns, day = '2026-02-03') {
  const t = Date.parse(day + 'T10:00:00Z') / 1000, mapping = { root: { id: 'root', parent: null, children: ['sys'], message: null }, sys: { id: 'sys', parent: 'root', children: ['m0'], message: { author: { role: 'system' }, create_time: null, content: { content_type: 'text', parts: [''] }, metadata: { is_visually_hidden_from_conversation: true } } } };
  turns.forEach(([role, text], i) => { mapping['m' + i] = { id: 'm' + i, parent: i ? 'm' + (i - 1) : 'sys', children: i + 1 < turns.length ? ['m' + (i + 1)] : [], message: { author: { role }, create_time: t + i * 60, content: { content_type: 'text', parts: [text] }, metadata: {}, recipient: 'all' } }; });
  return { id: 'id-' + title, conversation_id: 'id-' + title, title, create_time: t, update_time: t, current_node: 'm' + (turns.length - 1), mapping };
}
export const claude = (name, turns, day = '2026-02-05') => ({ uuid: 'u-' + name, name, created_at: day + 'T08:00:00.000Z', chat_messages: turns.map(([sender, text], i) => ({ uuid: i + name, sender, text, content: [{ type: 'text', text }], created_at: `${day}T08:0${i}:00.000Z` })) });
