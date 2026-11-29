// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { feedRules, trimFeed } from "../../src/fare_dodger/live/static/feed.js";

test("desktop keeps at most 3 toasts, so the stack stays off the map", () => {
  assert.equal(feedRules(false).max, 3);
  assert.ok(feedRules(false).ms <= 5000);
});

test("phone keeps at most 2 toasts for 4 s", () => {
  assert.deepEqual(feedRules(true), { max: 2, ms: 4000 });
});

test("trimFeed drops the oldest (last) entries beyond the limit", () => {
  assert.equal(trimFeed(5, 3), 2);
  assert.equal(trimFeed(3, 3), 0);
  assert.equal(trimFeed(0, 3), 0);
});
