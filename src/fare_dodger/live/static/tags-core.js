// Pure Tags helpers with no browser imports, so Node can test them (tests/js/). app.js and
// touch.js use them. `tags` is the snapshot block described in docs/plans/02-tags.md, 3.6.

export const STATES = ["open", "scrubbed", "tagging", "wet", "scrubbing", "dry"];

const STYLES = {
  open: { fill: "#ff2d95", ring: "#a10057", icon: "○", pulse: false },
  scrubbed: { fill: "#d5d9de", ring: "#aab1b9", icon: "◌", pulse: false },
  tagging: { fill: "#ffd84a", ring: "#e0a800", icon: "◐", pulse: true },
  wet: { fill: "#4aa8ff", ring: "#1f78d1", icon: "💧", pulse: false },
  scrubbing: { fill: "#8ccbff", ring: "#1f78d1", icon: "🧽", pulse: true },
  dry: { fill: "#2b2f3a", ring: "#11141b", icon: "✓", pulse: false },
};

// Pure: how a spot looks. Wet and scrubbing spots add the seconds left to the icon.
export function spotStyle(spot) {
  const base = STYLES[spot.state] ?? STYLES.open;
  if (spot.state === "wet" || spot.state === "scrubbing") {
    const left = Math.max(0, Math.ceil(spot.wet_left_s ?? 0));
    return { ...base, icon: `${base.icon}${left}` };
  }
  return { ...base };
}

// Pure: the one-line status, for example "dry 1/2 · A ○  B 💧12  C ✓  D ◌".
export function statusText(tags) {
  if (!tags) return "";
  const parts = tags.spots.map((s) => `${s.letter} ${spotStyle(s).icon}`);
  return `dry ${tags.dried}/${tags.to_win} · ${parts.join("  ")}`;
}

// Pure: the hint for the hold control, or null when holding would do nothing here.
// `here.action` already follows from the role, so `role` is only kept for the call sites.
export function holdHint(tags, role, touch) {
  const here = tags?.here;
  if (!here) return null;
  const tag = here.action === "tag";
  if (here.progress != null && here.progress > 0) {
    const pct = Math.round(here.progress * 100);
    return `${tag ? "Tagging" : "Scrubbing"} ${here.spot}… ${pct}%`;
  }
  return `${touch ? "Hold the button" : "Hold Q"} to ${tag ? "tag" : "scrub"} ${here.spot}`;
}

// Pure: must a held key or button be released? True while holding when the spot went away
// or changed since the last snapshot.
export function holdChanged(prevHere, here, holding) {
  if (!holding || !prevHere) return false;
  return !here || here.spot !== prevHere.spot;
}

// Pure: did a new round begin since the last snapshot? The server's hold belongs to the old
// round's game, so the client's hold state must be reset then.
export function roundStarted(prevRound, round) {
  return round != null && round !== prevRound;
}

// Pure: the seconds between ping reports. The round's own value (the snapshot) wins over the
// shared world view, which is cached per district and so cannot know the room's mode.
export function pingEvery(snap, worldView) {
  const own = snap?.ping_every_s;
  return typeof own === "number" && own > 0 ? own : worldView.ping_every_s;
}

// Pure: the mode the menu row remembers. Anything but "classic" means Tags (the default).
export function normalizeMode(value) {
  return value === "classic" ? "classic" : "tags";
}

// Pure: the bank line for the result screen, or "" outside Tags. `money` is Match view "money"
// ({bank, earned}); the server sends the round pay and tag bonus as one total, so no split here.
export function bankText(money) {
  if (!money) return "";
  const earned = money.earned == null ? ""
    : ` · ${money.earned >= 0 ? "+" : ""}${money.earned} this round`;
  return `Bank ${money.bank} Ft${earned}`;
}

// Pure: the small top banner during the Tags plan phase, with the goal of the role.
// `role` is the label shown to the player; `tags` is the snapshot block (may be missing).
export function planText(round, role, district, tags = null) {
  const head = `Plan · round ${round} · you are the ${role} · ${district}`;
  const spots = tags?.spots ?? [];
  const goal = /dodger/i.test(role)
    ? `Tag ${tags?.to_win ?? 2} spots and guard them until they dry`
    : spots.length > 1
      ? `Guard ${spots[0].letter} to ${spots[spots.length - 1].letter} and scrub wet tags`
      : "Guard the spots and scrub wet tags";
  return `${head} · ${goal}`;
}

// Pure: push dots apart so none is closer than `minDist` to another (the minimap letters).
// `points` is [{x, y}]; returns new points in the same order. A few relaxation passes keep each
// dot near its true place; dots on the exact same spot fan out along a fixed angle.
export function spreadPoints(points, minDist, passes = 12) {
  const out = points.map((p) => ({ x: p.x, y: p.y }));
  for (let pass = 0; pass < passes; pass++) {
    let moved = false;
    for (let i = 0; i < out.length; i++) {
      for (let j = i + 1; j < out.length; j++) {
        let dx = out[j].x - out[i].x;
        let dy = out[j].y - out[i].y;
        let d = Math.hypot(dx, dy);
        if (d >= minDist) continue;
        if (d < 1e-6) {
          const a = (j - i) * 2.4;   // fixed angle: stable for a pair
          dx = Math.cos(a); dy = Math.sin(a); d = 1;
        }
        const push = (minDist - d) / 2 + 0.01;
        const ux = dx / d;
        const uy = dy / d;
        out[i].x -= ux * push; out[i].y -= uy * push;
        out[j].x += ux * push; out[j].y += uy * push;
        moved = true;
      }
    }
    if (!moved) break;
  }
  return out;
}

// Pure: the spot an edge arrow points at. Dodgers want the nearest spot they can still tag
// (open or scrubbed), hunters the nearest wet one. Null when there is none. Uses the
// snapshot's distance_m; a spot without it counts as far away.
export function arrowTarget(tags, role) {
  if (!tags) return null;
  const wanted = role === "hunter" ? ["wet"] : ["open", "scrubbed"];
  let best = null;
  for (const s of tags.spots ?? []) {
    if (!wanted.includes(s.state)) continue;
    if (!best || (s.distance_m ?? Infinity) < (best.distance_m ?? Infinity)) best = s;
  }
  return best;
}
