// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { feedRules, trimFeed } from "../../src/fare_dodger/live/static/feed.js";

test("desktop keeps at most 3 toasts, so the stack stays off the map", () => {
  assert.equal(feedRules(false).max, 3);
  // The toast must live exactly as long as its CSS fade (`.toast { ... fade 5s }`).
  const css = readFileSync(
    new URL("../../src/fare_dodger/live/static/style.css", import.meta.url), "utf8");
  const fade = /\.toast \{[^}]*animation:[^;}]*\bfade (\d+(?:\.\d+)?)s/.exec(css);
  assert.ok(fade, "style.css has a .toast fade animation");
  assert.equal(feedRules(false).ms, Number(fade[1]) * 1000);
});

test("phone keeps at most 2 toasts for 4 s", () => {
  assert.deepEqual(feedRules(true), { max: 2, ms: 4000 });
});

test("trimFeed drops the oldest (last) entries beyond the limit", () => {
  assert.equal(trimFeed(5, 3), 2);
  assert.equal(trimFeed(3, 3), 0);
  assert.equal(trimFeed(0, 3), 0);
});
