// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { alertTop, avoidRects, inFrame, shouldToast } from
  "../../src/fare_dodger/live/static/layout-core.js";

test("alertTop: desktop sits under the bar, touch under the HUD", () => {
  assert.equal(alertTop({ touch: false, barBottom: 150, hudBottom: 400 }), 158);
  assert.equal(alertTop({ touch: true, barBottom: 150, hudBottom: 250 }), 258);
  // Touch without a visible HUD falls back to the bar.
  assert.equal(alertTop({ touch: true, barBottom: 150, hudBottom: null }), 158);
});

test("inFrame: the whole container minus a small margin", () => {
  assert.equal(inFrame({ x: 100, y: 100 }, 400, 300, 10), true);
  assert.equal(inFrame({ x: 5, y: 100 }, 400, 300, 10), false);
  assert.equal(inFrame({ x: 100, y: 295 }, 400, 300, 10), false);
  assert.equal(inFrame({ x: 395, y: 100 }, 400, 300, 10), false);
});

test("avoidRects: unchanged when clear of every rect", () => {
  const rect = { left: 0, top: 0, right: 100, bottom: 50 };
  assert.deepEqual(avoidRects({ x: 300, y: 200 }, "h", [rect], 40, 30, [40, 360]),
    { x: 300, y: 200 });
});

test("avoidRects: slides along a horizontal edge past a rect", () => {
  const rect = { left: 100, top: 0, right: 220, bottom: 90 };
  const out = avoidRects({ x: 150, y: 40 }, "h", [rect], 40, 30, [40, 360]);
  assert.equal(out.y, 40);
  // Nearest free side: 150 is closer to the left side (60) than the right (260).
  assert.equal(out.x, 60);
});

test("avoidRects: slides along a vertical edge", () => {
  const rect = { left: 300, top: 100, right: 400, bottom: 220 };
  const out = avoidRects({ x: 350, y: 150 }, "v", [rect], 40, 30, [30, 500]);
  assert.equal(out.x, 350);
  assert.ok(out.y <= 70 || out.y >= 250);
});

test("avoidRects: skips a side that is out of bounds and handles several rects", () => {
  const a = { left: 0, top: 0, right: 100, bottom: 90 };
  const b = { left: 140, top: 0, right: 300, bottom: 90 };
  const out = avoidRects({ x: 120, y: 40 }, "h", [a, b], 40, 30, [40, 360]);
  assert.ok(out.x >= 340);
});

test("avoidRects: nowhere to go keeps the point", () => {
  const rect = { left: 0, top: 0, right: 400, bottom: 90 };
  assert.deepEqual(avoidRects({ x: 200, y: 40 }, "h", [rect], 40, 30, [40, 360]),
    { x: 200, y: 40 });
});

test("shouldToast: not when the alert shows that event", () => {
  assert.equal(shouldToast({ text: "A dried" }, { text: "A dried" }), false);
  assert.equal(shouldToast({ text: "A dried" }, { text: "other" }), true);
  assert.equal(shouldToast({ text: "A dried: 1 of 2." }, { text: "A dried: 1 of 2" }), false);
  assert.equal(shouldToast({ text: "The Dodgers tagged B (near X). Scrub it!" },
    { text: "Tag at B! 15 s to scrub" }), true);
  assert.equal(shouldToast({ text: "A dried" }, null), true);
  assert.equal(shouldToast({ text: "A dried" }, false), true);
});

test("shouldToast: on touch, no toast for an event the banner already shows", () => {
  const toastText = { text: "The Dodgers tagged B (near X). Scrub it!" };
  const banner = { text: "Tag at B! 15 s to scrub" };
  assert.equal(shouldToast(toastText, banner, true), false);
  assert.equal(shouldToast(toastText, banner, false), true);
  assert.equal(shouldToast(toastText, null, true), true);
});
