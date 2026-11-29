// Pure route helpers with no browser imports, so Node can test them (tests/js/). app.js uses
// them. `route` is the snapshot's tags.route block (docs/plans/03-first-minute.md, 3.1).

import { arrowTarget } from "./tags-core.js";

const MODE_WORDS = {
  metro: "Metro", tram: "Tram", trolleybus: "Trolley", bus: "Bus", suburban_rail: "HÉV",
  ferry: "Ferry",
};

// Pure: the word for a mode value ("trolleybus" gives "Trolley"). Unknown modes pass through.
export function modeWord(mode) {
  return MODE_WORDS[mode] ?? mode ?? "";
}

function wait(s) {
  return s < 60 ? `${s} s` : `${Math.round(s / 60)} min`;
}

// Pure: the one-line next step, or "" without a route. `touch` drops the "then walk" tail
// (the phone line is short).
export function routeLine(route, touch) {
  const next = route?.next;
  if (!next) return "";
  if (next.kind === "walk") return `Walk to ${next.to ?? route.spot} · ${next.metres} m`;
  if (next.riding) {
    if (!next.off_at) return "Stay on";
    const head = `Stay on until ${next.off_at}`;
    return touch ? head : `${head}, then walk to ${route.spot}`;
  }
  const name = `${modeWord(next.mode)} ${next.route}`;
  const s = Math.max(0, Math.round(next.leaves_in_s ?? 0));
  return s === 0 ? `${name} is leaving now` : `${name} leaves in ${wait(s)}`;
}

// Pure: a FeatureCollection with one LineString per leg ([lon, lat]; the route sends
// [lat, lon]). Legs with fewer than two points are skipped. With `start` ([lat, lon], the
// player) the first leg, when it is a walk, begins there: the line shortens as you walk.
export function routeGeoJSON(route, start = null) {
  const features = [];
  (route?.legs ?? []).forEach((leg, i) => {
    if (!leg.path || leg.path.length < 2) return;
    const path = start && i === 0 && leg.kind === "walk"
      ? [start, ...leg.path.slice(1)] : leg.path;
    features.push({
      type: "Feature",
      properties: { kind: leg.kind, mode: leg.mode },
      geometry: { type: "LineString", coordinates: path.map(([lat, lon]) => [lon, lat]) },
    });
  });
  return { type: "FeatureCollection", features };
}

function byDistance(a, b) {
  return (a.distance_m ?? Infinity) - (b.distance_m ?? Infinity);
}

// Pure: the spots that get an edge arrow, in order. The route's spot first; then, for hunters,
// wet and scrubbing spots (nearest first); for Dodgers, wet spots; then the other open spots
// by distance. Dry spots never. Touch shows two, desktop all. `route` may be null.
// The Dodger's open spots come from tags-core's arrowTarget, so both agree on "nearest".
export function arrowTargets(tags, role, route, touch) {
  if (!tags) return [];
  const spots = (tags.spots ?? []).filter((s) => s.state !== "dry");
  const out = [];
  const add = (s) => { if (s && !out.includes(s)) out.push(s); };
  add(spots.find((s) => s.letter === route?.spot));
  const hunter = role === "hunter";
  const urgent = hunter ? ["wet", "scrubbing"] : ["wet"];
  spots.filter((s) => urgent.includes(s.state)).sort(byDistance).forEach(add);
  if (hunter) {
    spots.filter((s) => s.state === "open" || s.state === "scrubbed").sort(byDistance)
      .forEach(add);
  } else {
    // Drain arrowTarget: it returns the nearest open or scrubbed spot not yet taken.
    let rest = { ...tags, spots: spots.filter((s) => !out.includes(s)) };
    for (let next = arrowTarget(rest, role); next; next = arrowTarget(rest, role)) {
      add(next);
      rest = { ...rest, spots: rest.spots.filter((s) => s !== next) };
    }
  }
  return touch ? out.slice(0, 2) : out;
}
