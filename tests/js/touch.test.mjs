// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { DIRS, STICK_RADIUS, TAP_SLOP, holdButton, holdStep, isTap, stickSector } from
  "../../src/fare_dodger/live/static/touch-core.js";

test("hold button: hidden away from a spot, shown at one", () => {
  assert.equal(holdButton(null, false).visible, false);
  assert.equal(holdButton({ spot: "A", action: "tag", progress: null }, false).visible, true);
});

test("hold button: stays visible while held, even with no spot", () => {
  assert.equal(holdButton(null, true).visible, true);
});

test("hold button: label and icon follow the action", () => {
  const tag = holdButton({ spot: "B", action: "tag", progress: null }, false);
  const scrub = holdButton({ spot: "C", action: "scrub", progress: null }, false);
  assert.equal(tag.label, "Tag B");
  assert.equal(scrub.label, "Scrub C");
  assert.notEqual(tag.icon, scrub.icon);
});

test("hold button: the ring is progress in percent, clamped", () => {
  const p = (progress) => holdButton({ spot: "A", action: "tag", progress }, true).progress;
  assert.equal(p(null), 0);
  assert.equal(p(0.4), 40);
  assert.equal(p(1.7), 100);
  assert.equal(p(-1), 0);
});

test("hold step: releases when the spot goes away or changes", () => {
  const a = { spot: "A", action: "tag", progress: 0.5 };
  const b = { spot: "B", action: "tag", progress: null };
  assert.equal(holdStep(a, null, true).release, true);
  assert.equal(holdStep(a, b, true).release, true);
  assert.equal(holdStep(a, a, true).release, false);
});

test("hold step: no release when not holding, and the button hides after a release", () => {
  const a = { spot: "A", action: "tag", progress: 0.5 };
  assert.equal(holdStep(a, null, false).release, false);
  assert.equal(holdStep(a, null, true).button.visible, false);
  assert.equal(holdStep(a, a, true).button.visible, true);
});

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

test("hold button: the text shows the percentage while progress runs", () => {
  const at = (progress) => holdButton({ spot: "A", action: "tag", progress }, true);
  assert.equal(at(null).text, "Tag A");
  assert.equal(at(0).text, "Tag A");
  assert.equal(at(0.4).text, "40%");
  assert.equal(at(0.4).label, "Tag A");
  assert.equal(holdButton(null, true).text, "Hold");
});
