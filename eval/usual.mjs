/* The usual way to fill a prompt: whole entries with their full replies, from the best match on. The last one is cut to fit. */
export function usual(M, mem, hits, budget) {
  const found = []; let left = budget;
  for (const hit of hits) {
    const lines = []; left -= 6; // date and title
    for (const x of hit.at) { const m = mem.chats[hit.chat].messages[x], text = m.kept.slice(0, Math.max(0, left - 1) * 4); if (text) { lines.push({ m, x, text }); left -= 1 + M.tokens(text); } }
    if (lines.length) found.push({ hit, lines }); if (left < 10) break;
  }
  return found;
}
