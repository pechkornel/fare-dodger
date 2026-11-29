// Pure model for the objective tracker row (#tracker). No DOM, so Node can test it.
// `tags` is the snapshot block, `runners` is s.runners ({total, caught}), `role` is
// "dodger" or "hunter" (kept for the call sites; both sides see the same row).
import { spotStyle } from "./tags-core.js";

const clamp01 = (x) => Math.min(1, Math.max(0, x));

// Pure: the ring of one spot as { ring: 0..1 | null, ringKind: "tag" | "wet" | null }.
function ringOf(spot, wetS) {
  switch (spot.state) {
    case "tagging":
      return { ring: clamp01(spot.progress ?? 0), ringKind: "tag" };
    case "wet":
    case "scrubbing":
      return wetS > 0
        ? { ring: clamp01((spot.wet_left_s ?? 0) / wetS), ringKind: "wet" }
        : { ring: null, ringKind: null };
    case "dry":
      return { ring: 1, ringKind: null };
    default:
      return { ring: null, ringKind: null };
  }
}

// Pure: the goal text, "2 to win" before the first dry spot, then "1 of 2 dried".
export function goalText(dried, toWin) {
  return dried > 0 ? `${dried} of ${toWin} dried` : `${toWin} to win`;
}

export function trackerModel(tags, runners, role) {
  const toWin = tags?.to_win ?? 2;
  const wetS = tags?.wet_s ?? 0;
  const spots = (tags?.spots ?? []).map((s) => {
    const style = spotStyle(s);
    const near = s.near ? `, near ${s.near}` : "";
    return {
      letter: s.letter,
      state: s.state,
      ...ringOf(s, wetS),
      icon: style.icon,
      pulse: style.pulse,
      title: `${s.letter}: ${s.name ?? `Spot ${s.letter}`}${near}`,
    };
  });
  const total = runners?.total ?? 0;
  const caught = runners?.caught ?? 0;
  return {
    spots,
    goal: goalText(tags?.dried ?? 0, toWin),
    dodgers: { free: Math.max(0, total - caught), caught },
    hunters: tags?.hunters ?? 0,
  };
}
