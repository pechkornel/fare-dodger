// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { DIRS, STICK_RADIUS, TAP_SLOP, isTap, stickSector } from
  "../../src/fare_dodger/live/static/touch-core.js";

// A thumb offset at `deg` degrees (0 = right, 90 = down) and `frac` of the radius.
function at(deg, frac = 0.8) {
  const r = STICK_RADIUS * frac;
  const a = (deg * Math.PI) / 180;
  return [r * Math.cos(a), r * Math.sin(a)];
}

test("dead zone: nothing moves near the centre", () => {
  assert.equal(stickSector(0, 0, -1), -1);
  assert.equal(stickSector(...at(0, 0.2), -1), -1);
  assert.equal(stickSector(...at(90, 0.24), -1), -1);
});

test("all eight sectors, from rest", () => {
  for (let i = 0; i < 8; i++) {
    const centre = i * 45;
    assert.equal(stickSector(...at(centre), -1), i);
    // Slightly off the sector centre still lands in the same sector.
    assert.equal(stickSector(...at(centre + 20), -1), i);
    assert.equal(stickSector(...at(centre - 20), -1), i);
  }
});

test("sectors map to the expected keys", () => {
  assert.deepEqual(DIRS[stickSector(...at(0), -1)], ["right"]);
  assert.deepEqual(DIRS[stickSector(...at(90), -1)], ["down"]);
  assert.deepEqual(DIRS[stickSector(...at(180), -1)], ["left"]);
  assert.deepEqual(DIRS[stickSector(...at(-90), -1)], ["up"]);
  assert.deepEqual(DIRS[stickSector(...at(-45), -1)], ["up", "right"]);
});

test("hysteresis: a held sector sticks past its edge, then lets go", () => {
  // Sector 0 (right) ends at 22.5 degrees. From rest, 25 degrees is sector 1.
  assert.equal(stickSector(...at(25), -1), 1);
  // Held in sector 0, 25 degrees stays (edge + 6 = 28.5).
  assert.equal(stickSector(...at(25), 0), 0);
  assert.equal(stickSector(...at(28), 0), 0);
  // Past the margin it switches.
  assert.equal(stickSector(...at(30), 0), 1);
  // Across the -180/180 seam: held left (4), 185 degrees is -175.
  assert.equal(stickSector(...at(-175), 4), 4);
  assert.equal(stickSector(...at(-150), 4), 5);
  // And on the wrap between sector 7 and 0.
  assert.equal(stickSector(...at(-20), 0), 0);
  assert.equal(stickSector(...at(-35), 0), 7);
});

test("dead zone is left at 25 percent and re-entered at 18 percent", () => {
  assert.equal(stickSector(...at(0, 0.22), -1), -1);   // not left yet
  assert.equal(stickSector(...at(0, 0.26), -1), 0);    // left
  assert.equal(stickSector(...at(0, 0.22), 0), 0);     // held: still outside the back edge
  assert.equal(stickSector(...at(0, 0.19), 0), 0);
  assert.equal(stickSector(...at(0, 0.17), 0), -1);    // re-entered
});

test("tap decision: slop and scrolling", () => {
  assert.equal(isTap(0, 0, false), true);
  assert.equal(isTap(TAP_SLOP, 0, false), true);
  assert.equal(isTap(TAP_SLOP + 1, 0, false), false);
  assert.equal(isTap(8, 8, false), false);   // the diagonal is longer than 10
  assert.equal(isTap(0, 0, true), false);    // the sheet scrolled
});
