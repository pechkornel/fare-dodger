// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { arrowTarget } from "../../src/fare_dodger/live/static/tags-core.js";
import { arrowTargets, modeWord, routeGeoJSON, routeLine } from
  "../../src/fare_dodger/live/static/route-core.js";

function spot(letter, state, distance_m) {
  return { letter, state, distance_m, pos: [47.5, 19.05] };
}

function route(next, extra = {}) {
  return { spot: "C", key: "C:1:0", arrive_s: 95, next, legs: [], ...extra };
}

const ride = (extra = {}) => ({
  kind: "ride", mode: "tram", route: "4", headsign: "Szell Kalman ter", stop: "Oktogon",
  pos: [47.5, 19.06], trip: 1834, leaves_in_s: 20, riding: false, off_at: "Deák Ferenc tér",
  ...extra,
});

test("modeWord names every mode", () => {
  assert.equal(modeWord("metro"), "Metro");
  assert.equal(modeWord("tram"), "Tram");
  assert.equal(modeWord("trolleybus"), "Trolley");
  assert.equal(modeWord("bus"), "Bus");
  assert.equal(modeWord("suburban_rail"), "HÉV");
  assert.equal(modeWord("ferry"), "Ferry");
});

test("routeLine: a ride that leaves soon", () => {
  assert.equal(routeLine(route(ride()), false), "Tram 4 leaves in 20 s");
});

test("routeLine: a ride leaving now", () => {
  assert.equal(routeLine(route(ride({ leaves_in_s: 0 })), false), "Tram 4 is leaving now");
});

test("routeLine: a ride further away counts in minutes", () => {
  assert.equal(routeLine(route(ride({ leaves_in_s: 150 })), false), "Tram 4 leaves in 3 min");
});

test("routeLine: riding says where to get off", () => {
  const r = route(ride({ riding: true }));
  assert.equal(routeLine(r, false), "Stay on until Deák Ferenc tér, then walk to C");
  assert.equal(routeLine(r, true), "Stay on until Deák Ferenc tér");
});

test("routeLine: riding without a stop name", () => {
  assert.equal(routeLine(route(ride({ riding: true, off_at: null })), false), "Stay on");
});

test("routeLine: walking", () => {
  const r = route({ kind: "walk", to: "C", metres: 340 });
  assert.equal(routeLine(r, false), "Walk to C · 340 m");
});

test("routeLine: no route or no next gives an empty line", () => {
  assert.equal(routeLine(null, false), "");
  assert.equal(routeLine({ spot: "C", next: null }, false), "");
});

test("routeLine has no dashes", () => {
  for (const r of [route(ride()), route(ride({ riding: true })),
    route({ kind: "walk", to: "C", metres: 5 })]) {
    assert.doesNotMatch(routeLine(r, false), /[\u2013\u2014]/);
  }
});

test("routeGeoJSON swaps to lon, lat and keeps kind and mode", () => {
  const r = route(ride(), {
    legs: [
      { kind: "walk", mode: "walk", route: null, path: [[47.5, 19.05], [47.51, 19.06]] },
      { kind: "ride", mode: "tram", route: "4", path: [[47.52, 19.07], [47.53, 19.08]] },
    ],
  });
  const fc = routeGeoJSON(r);
  assert.equal(fc.type, "FeatureCollection");
  assert.equal(fc.features.length, 2);
  assert.deepEqual(fc.features[0].geometry, {
    type: "LineString", coordinates: [[19.05, 47.5], [19.06, 47.51]],
  });
  assert.deepEqual(fc.features[0].properties, { kind: "walk", mode: "walk" });
  assert.deepEqual(fc.features[1].properties, { kind: "ride", mode: "tram" });
});

test("routeGeoJSON: no route is an empty collection, one point legs are skipped", () => {
  assert.deepEqual(routeGeoJSON(null), { type: "FeatureCollection", features: [] });
  const r = route(ride(), { legs: [{ kind: "walk", mode: "walk", path: [[47.5, 19.05]] }] });
  assert.equal(routeGeoJSON(r).features.length, 0);
});

const tags = () => ({
  spots: [
    spot("A", "open", 300), spot("B", "wet", 500), spot("C", "scrubbing", 100),
    spot("D", "dry", 10),
  ],
});

test("arrowTargets for a hunter: route spot, wet and scrubbing by distance, then open", () => {
  const t = tags();
  t.spots.push(spot("E", "open", 50));
  const out = arrowTargets(t, "hunter", { spot: "B" }, false).map((s) => s.letter);
  assert.deepEqual(out, ["B", "C", "E", "A"]);
});

test("arrowTargets for a Dodger: route spot, wet spots, then open by distance", () => {
  const t = tags();
  t.spots.push(spot("E", "scrubbed", 50));
  const out = arrowTargets(t, "dodger", { spot: "A" }, false).map((s) => s.letter);
  assert.deepEqual(out, ["A", "B", "E"]);
});

test("arrowTargets never lists a dry spot, even as the route spot", () => {
  const out = arrowTargets(tags(), "dodger", { spot: "D" }, false).map((s) => s.letter);
  assert.ok(!out.includes("D"));
});

test("arrowTargets on touch gives two", () => {
  assert.equal(arrowTargets(tags(), "hunter", { spot: "B" }, true).length, 2);
});

test("arrowTargets without a route leads with the nearest open spot for a Dodger", () => {
  const t = tags();
  t.spots[1].state = "open";   // no wet spot: the nearest open one leads
  const out = arrowTargets(t, "dodger", null, false);
  assert.equal(out[0].letter, arrowTarget(t, "dodger").letter);
});

test("routeGeoJSON starts the first walk leg at the player", () => {
  const r = route(null, { legs: [
    { kind: "walk", mode: "walk", path: [[47.5, 19.0], [47.5, 19.01], [47.51, 19.02]] },
    { kind: "ride", mode: "tram", path: [[47.51, 19.02], [47.52, 19.03]] },
  ] });
  const fc = routeGeoJSON(r, [47.505, 19.005]);
  assert.deepEqual(fc.features[0].geometry.coordinates[0], [19.005, 47.505]);
  assert.equal(fc.features[0].geometry.coordinates.length, 3);
  // The input is untouched and the ride leg is not moved.
  assert.deepEqual(r.legs[0].path[0], [47.5, 19.0]);
  assert.deepEqual(fc.features[1].geometry.coordinates[0], [19.02, 47.51]);
});

test("routeGeoJSON leaves a first ride leg alone", () => {
  const r = route(null, { legs: [
    { kind: "ride", mode: "tram", path: [[47.5, 19.0], [47.52, 19.03]] },
  ] });
  assert.deepEqual(routeGeoJSON(r, [47.4, 19.4]).features[0].geometry.coordinates[0],
    [19.0, 47.5]);
});

test("arrowTargets without tags is empty", () => {
  assert.deepEqual(arrowTargets(null, "dodger", null, false), []);
});
