// Pure intro helpers with no browser imports, so Node can test them (tests/js/). app.js uses
// them: start banner and fly-over (3.6), guided first round (3.7) in
// docs/plans/03-first-minute.md. Storage helpers take the storage object as a parameter.

import { routeLine } from "./route-core.js";

export const TUTORIAL_KEY = "fare-dodger-tutorial";
export const FLY_SPOT_ZOOM = 16.8;
export const FLY_MIN_ZOOM = 12.5;
export const FLY_MAX_ZOOM = 16;
export const FLY_START_ZOOM = 17.2;
const FLY_SPOT_MS = 1400;
const FLY_EDGE_MS = 750;   // the overview step and the final step to the player
const M_PER_DEG = 111320;

// Pure: the plan banner as { title, line, round } for the role ("dodger" or "hunter"). The
// numbers come from the snapshot's tags block; missing fields fall back to the default rules.
export function startBanner(role, tags, round) {
  const n = tags?.spots?.length || 4;
  const hold = tags?.hold_s ?? 3;
  const wet = tags?.wet_s ?? 15;
  if (role === "hunter") {
    return {
      title: `Guard ${n} ${n === 1 ? "spot" : "spots"}`,
      line: `Scrub a wet tag within ${wet} s. Catch every Dodger.`,
      round,
    };
  }
  return {
    title: `Tag ${tags?.to_win ?? 2} of ${n} ${n === 1 ? "spot" : "spots"}`,
    line: `Hold ${hold} s on a spot, keep it wet ${wet} s. Stay away from the Bounty Hunters.`,
    round,
  };
}

// Pure: the round label for match `m` ({ round, regulation, overtime }). The tutorial has no
// rounds, so it says "Tutorial". `short` picks "Round 1/2" over "Round 1 of 2".
export function roundLabel(m, tutorial, short = false) {
  if (tutorial) return "Tutorial";
  if (short) return m.overtime ? `Overtime ${m.round}` : `Round ${m.round}/${m.regulation}`;
  return m.overtime ? `Overtime · round ${m.round}` : `Round ${m.round} of ${m.regulation}`;
}

// Pure: the small line over the plan banner. The tutorial skips the round number.
export function planKicker(tutorial, round, roleLabel, place) {
  const head = tutorial ? "Plan · Tutorial" : `Plan · round ${round}`;
  return `${head} · ${roleLabel} · ${place}`;
}

// Pure: the camera steps of the plan-phase fly-over. `spots` is [{pos: [lat, lon]}], `me` is
// [lat, lon], `planS` the plan length in seconds, `widthPx` the map width. Returns
// [{center: [lat, lon], zoom, bearing, ms}]: an overview, one step per spot, the player.
// The total stays under planS - 1 seconds.
export function flyPlan(spots, me, planS, widthPx) {
  const pts = (spots ?? []).map((s) => s.pos).filter(Boolean);
  const all = me ? [...pts, me] : pts;
  if (!all.length) return [];
  const lats = all.map((p) => p[0]);
  const lons = all.map((p) => p[1]);
  const minLat = Math.min(...lats), maxLat = Math.max(...lats);
  const minLon = Math.min(...lons), maxLon = Math.max(...lons);
  const lat = (minLat + maxLat) / 2;
  const cos = Math.cos((lat * Math.PI) / 180);
  const spanM = Math.max((maxLat - minLat) * M_PER_DEG,
    (maxLon - minLon) * M_PER_DEG * cos, 1);
  const raw = Math.log2((156543 * cos * (widthPx || 400)) / (spanM * 1.4));
  const zoom = Math.min(FLY_MAX_ZOOM, Math.max(FLY_MIN_ZOOM, raw));
  const n = pts.length;
  const spotMs = n
    ? Math.max(0, Math.min(FLY_SPOT_MS, (planS * 1000 - 1000 - 2 * FLY_EDGE_MS) / n))
    : 0;
  const steps = [{ center: [lat, (minLon + maxLon) / 2], zoom, bearing: 0, ms: FLY_EDGE_MS }];
  for (const p of pts) {
    steps.push({ center: [p[0], p[1]], zoom: FLY_SPOT_ZOOM, bearing: 0, ms: spotMs });
  }
  if (me) {
    steps.push({ center: [me[0], me[1]], zoom: FLY_START_ZOOM, bearing: 0, ms: FLY_EDGE_MS });
  }
  return steps;
}

// Pure: the tutorial coach prompt for the snapshot, or "" when there is nothing to say.
// `action` is the bestAction result (may be null); `touch` picks "button" or "Space" wording;
// `flying` is true while the plan-phase fly-over plays.
export function coachStep(s, action, touch, flying = false) {
  if (!s || s.mode !== "tags") return "";
  const tags = s.tags;
  if (s.status && s.status !== "running") {
    return s.won || s.status === "tagged"
      ? "You did it! That is Tags."
      : "Not this time. Play a real match to try again.";
  }
  if (s.plan && flying) return "This is spot A. Tag it to win the round.";
  const spotA = (tags?.spots ?? []).find((x) => x.letter === "A") ?? tags?.spots?.[0];
  const letter = spotA?.letter ?? "A";
  const wet = tags?.wet_s ?? 15;
  const hold = tags?.hold_s ?? 3;
  switch (spotA?.state) {
    case "tagging":
      return "Keep holding. Do not move.";
    case "wet":
    case "scrubbing":
      return `${letter} is wet. Keep it wet for ${wet} s. A Bounty Hunter may come to scrub it.`;
    case "scrubbed":
      return `The hunter scrubbed ${letter}. Tag it again!`;
    default:
  }
  if (action?.kind === "tag") {
    return `${touch ? "Hold the button" : "Hold Space"} for ${hold} s to tag ${letter}.`;
  }
  const route = tags?.route;
  const next = route?.next;
  if (action?.kind === "board" && next?.kind !== "walk") {
    return `${touch ? "Press the big button" : "Press Space"} to get on.`;
  }
  if (s.ride) {
    if (next && next.riding !== true) return "Get off now.";
    return next?.off_at ? `Stay on until ${next.off_at}.` : "Stay on.";
  }
  if (!next) return s.plan ? "Get ready. The round starts soon." : "";
  if (next.kind === "walk") return `Follow the dotted line to ${route.spot ?? letter}.`;
  const line = routeLine(route, touch);
  return line ? `Follow the dotted line. ${line}` : "Follow the dotted line.";
}

// Pure: has the tutorial been finished? Any storage error counts as "not done".
export function tutorialDone(storage) {
  try {
    return storage.getItem(TUTORIAL_KEY) === "done";
  } catch {
    return false;
  }
}

// Pure: remember the tutorial as done. True when saved, false on a storage error.
export function markTutorialDone(storage) {
  try {
    storage.setItem(TUTORIAL_KEY, "done");
    return true;
  } catch {
    return false;
  }
}
