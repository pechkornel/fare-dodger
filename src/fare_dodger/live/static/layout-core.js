// Pure layout helpers with no browser imports, so Node can test them (tests/js/). app.js uses
// them for the alert banner, the edge arrows and the feed toasts.

// Pure: where the alert banner goes (px from the top of the page). Desktop: under the top bar
// or tracker. Touch: under the HUD strip too, which starts below the tracker there.
// `hudBottom` is null when the HUD is hidden.
export function alertTop({ touch, barBottom, hudBottom }) {
  const bottom = touch && hudBottom != null ? Math.max(barBottom, hudBottom) : barBottom;
  return Math.round(bottom + 8);
}

// Pure: is the projected point inside the whole map container, less a small margin?
export function inFrame(p, width, height, margin = 0) {
  return p.x >= margin && p.y >= margin && p.x <= width - margin && p.y <= height - margin;
}

// Pure: slide an arrow anchor along its screen edge until its box (half sizes hw, hh) clears
// every no-go rect ({left, top, right, bottom}, container pixels). `edge` is "h" for the top
// and bottom edges (slides in x within `range`), "v" for the sides (slides in y). The nearest
// free spot wins; with none the point is kept.
export function avoidRects(pt, edge, rects, hw, hh, range) {
  const horiz = edge !== "v";
  const hit = (x, y) => rects.some((r) =>
    x > r.left - hw && x < r.right + hw && y > r.top - hh && y < r.bottom + hh);
  if (!hit(pt.x, pt.y)) return { x: pt.x, y: pt.y };
  const [lo, hi] = range;
  const cands = [];
  for (const r of rects) {
    cands.push(horiz ? r.left - hw : r.top - hh, horiz ? r.right + hw : r.bottom + hh);
  }
  const at = (v) => (horiz ? { x: v, y: pt.y } : { x: pt.x, y: v });
  const cur = horiz ? pt.x : pt.y;
  const free = cands
    .filter((v) => v >= lo && v <= hi && !hit(at(v).x, at(v).y))
    .sort((a, b) => Math.abs(a - cur) - Math.abs(b - cur));
  return free.length ? at(free[0]) : { x: pt.x, y: pt.y };
}

const squash = (t) => String(t ?? "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

// Pure: the feed toast for an event is redundant when the alert banner says the same thing.
export function shouldToast(e, alert, touch = false) {
  if (!alert || !alert.text) return true;
  // A phone has no room for both: the banner is enough.
  if (touch) return false;
  return squash(e?.text) !== squash(alert.text);
}
