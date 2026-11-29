// Pure round-end recap helpers with no browser imports, so Node can test them (tests/js/).
// `recap` is the "recap" event data (docs/plans/03-first-minute.md, 3.9): { length_s,
// tracks: [{key, team, name, points: [[lat, lon]]}], events: [{at_s, kind, spot, pos, by}],
// spots: [{letter, pos, state}] }. Every field may be missing.

export const DODGER_COLOR = "#2fb36a";
export const HUNTER_COLOR = "#e5484d";
export const MARKS = {
  tag_done: { icon: "💧", word: "tagged" },
  tag_scrubbed: { icon: "🧽", word: "scrubbed" },
  tag_dried: { icon: "✓", word: "dried" },
  caught: { icon: "✖", word: "caught" },
};

// Pure: what to draw as { tracks, spots, marks }. Tracks carry a colour by team, a thicker
// width for your own (matched by name, drawn last) and are skipped with fewer than 2 points.
// `role` is kept for the call sites; both teams are shown to everyone after the round.
export function recapLayers(recap, role, myName) {
  const tracks = [];
  for (const t of recap?.tracks ?? []) {
    const points = (t.points ?? []).filter((p) => Array.isArray(p) && p.length >= 2);
    if (points.length < 2) continue;
    const mine = !!myName && t.name === myName;
    tracks.push({
      key: t.key,
      team: t.team,
      name: t.name,
      mine,
      color: t.team === "hunter" ? HUNTER_COLOR : DODGER_COLOR,
      width: mine ? 3 : 1.5,
      points,
    });
  }
  tracks.sort((a, b) => Number(a.mine) - Number(b.mine));
  const spots = (recap?.spots ?? []).filter((s) => s.pos)
    .map((s) => ({ letter: s.letter, pos: s.pos, state: s.state }));
  const marks = [];
  for (const e of recap?.events ?? []) {
    const m = MARKS[e.kind];
    if (!m || !e.pos) continue;
    marks.push({ kind: e.kind, icon: m.icon, pos: e.pos, at_s: e.at_s ?? 0,
      spot: e.spot ?? null });
  }
  return { tracks, spots, marks };
}

// Pure: "2 tags, 1 scrubbed, 1 dried, 1 catch", or "No tags this round" when nothing happened.
export function recapLine(recap) {
  const n = { tag_done: 0, tag_scrubbed: 0, tag_dried: 0, caught: 0 };
  for (const e of recap?.events ?? []) {
    if (e.kind in n) n[e.kind] += 1;
  }
  const parts = [];
  if (n.tag_done) parts.push(`${n.tag_done} ${n.tag_done === 1 ? "tag" : "tags"}`);
  if (n.tag_scrubbed) parts.push(`${n.tag_scrubbed} scrubbed`);
  if (n.tag_dried) parts.push(`${n.tag_dried} dried`);
  if (n.caught) parts.push(`${n.caught} ${n.caught === 1 ? "catch" : "catches"}`);
  return parts.length ? parts.join(", ") : "No tags this round";
}
