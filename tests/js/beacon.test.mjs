// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { BEACON_HEIGHT_M, beaconLook, beaconOpacity } from
  "../../src/fare_dodger/live/static/beacon-core.js";
import { STATES, spotStyle } from "../../src/fare_dodger/live/static/tags-core.js";

const spot = (state, letter = "B") => ({ letter, state, wet_left_s: 9 });

test("every state has a look with the letter and spot colour", () => {
  for (const state of STATES) {
    const look = beaconLook(spot(state));
    assert.equal(look.label, "B");
    assert.equal(look.color, spotStyle(spot(state)).fill);
    assert.ok(look.beamOpacity > 0 && look.beamOpacity <= 1);
    assert.ok(look.height > 0);
  }
});

test("dry is shorter, the others are full height", () => {
  assert.equal(beaconLook(spot("dry")).height, BEACON_HEIGHT_M / 2);
  for (const state of STATES.filter((s) => s !== "dry")) {
    assert.equal(beaconLook(spot(state)).height, BEACON_HEIGHT_M);
  }
});

test("open is magenta, wet is blue, scrubbed is grey", () => {
  assert.equal(beaconLook(spot("open")).color, "#ff2d95");
  assert.equal(beaconLook(spot("wet")).color, "#4aa8ff");
  assert.equal(beaconLook(spot("scrubbed")).color, "#d5d9de");
});

test("tagging, wet and scrubbing pulse; open, scrubbed and dry stay steady", () => {
  for (const state of ["tagging", "wet", "scrubbing"]) {
    assert.equal(beaconLook(spot(state)).pulse, true, state);
  }
  for (const state of ["open", "scrubbed", "dry"]) {
    assert.equal(beaconLook(spot(state)).pulse, false, state);
  }
});

test("a pulsing beam changes opacity over time, a steady one does not", () => {
  const wet = beaconLook(spot("wet"));
  const seen = new Set([0, 0.2, 0.4, 0.6].map((t) => beaconOpacity(wet, t).toFixed(3)));
  assert.ok(seen.size > 1);
  for (const t of [0, 0.3, 1.1]) assert.ok(beaconOpacity(wet, t) <= wet.beamOpacity);
  const open = beaconLook(spot("open"));
  assert.equal(beaconOpacity(open, 0), beaconOpacity(open, 0.7));
});

test("the key changes with the state and the letter only", () => {
  const a = beaconLook(spot("open", "A")).key;
  assert.equal(a, beaconLook({ ...spot("open", "A"), wet_left_s: 3 }).key);
  assert.notEqual(a, beaconLook(spot("wet", "A")).key);
  assert.notEqual(a, beaconLook(spot("open", "C")).key);
});
