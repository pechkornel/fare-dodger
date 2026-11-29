// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { goalText, trackerModel } from "../../src/fare_dodger/live/static/tracker-core.js";

function spot(letter, state, extra = {}) {
  return {
    letter, name: `Spot ${letter}`, near: "Main utca", state, progress: null,
    wet_left_s: null, ...extra,
  };
}

function tags(spots, extra = {}) {
  return { to_win: 2, dried: 0, wet_s: 15, hunters: 4, spots, ...extra };
}

const runners = { total: 3, caught: 1 };

test("every state gives the right ring and kind", () => {
  const t = tags([
    spot("A", "open"), spot("B", "tagging", { progress: 0.4 }),
    spot("C", "wet", { wet_left_s: 6 }), spot("D", "scrubbing", { wet_left_s: 3 }),
    spot("E", "dry"), spot("F", "scrubbed"),
  ]);
  const m = trackerModel(t, runners, "dodger").spots;
  const got = m.map((s) => [s.letter, s.ring, s.ringKind]);
  assert.deepEqual(got, [
    ["A", null, null], ["B", 0.4, "tag"], ["C", 0.4, "wet"], ["D", 0.2, "wet"],
    ["E", 1, null], ["F", null, null],
  ]);
});

test("chips use spotStyle icons, pulse and a full title", () => {
  const m = trackerModel(tags([spot("B", "wet", { wet_left_s: 11.2 }),
    spot("C", "tagging", { progress: 0.1 })]), runners, "hunter");
  assert.equal(m.spots[0].icon, "💧12");
  assert.equal(m.spots[0].pulse, false);
  assert.equal(m.spots[1].pulse, true);
  assert.equal(m.spots[0].title, "B: Spot B, near Main utca");
});

test("ring is clamped to 0..1", () => {
  const m = trackerModel(tags([spot("A", "wet", { wet_left_s: 99 }),
    spot("B", "tagging", { progress: 1.5 })]), runners, "dodger");
  assert.deepEqual(m.spots.map((s) => s.ring), [1, 1]);
});

test("goal text", () => {
  assert.equal(trackerModel(tags([]), runners, "dodger").goal, "2 to win");
  assert.equal(trackerModel(tags([], { dried: 1 }), runners, "dodger").goal, "1 of 2 dried");
  assert.equal(goalText(2, 2), "2 of 2 dried");
});

test("team counts come from runners and tags.hunters", () => {
  const m = trackerModel(tags([]), runners, "dodger");
  assert.deepEqual(m.dodgers, { free: 2, caught: 1 });
  assert.equal(m.hunters, 4);
});

test("missing blocks do not throw", () => {
  const m = trackerModel(null, null, "dodger");
  assert.deepEqual(m.spots, []);
  assert.deepEqual(m.dodgers, { free: 0, caught: 0 });
});
