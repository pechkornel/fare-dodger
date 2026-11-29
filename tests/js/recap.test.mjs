// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { DODGER_COLOR, HUNTER_COLOR, recapLayers, recapLine } from
  "../../src/fare_dodger/live/static/recap-core.js";

const recap = {
  length_s: 120,
  tracks: [
    { key: "p:1", team: "dodger", name: "Ann", points: [[47.5, 19.0], [47.51, 19.01]] },
    { key: "r1", team: "dodger", name: "Bot", points: [[47.5, 19.0], [47.52, 19.02]] },
    { key: "b0", team: "hunter", name: "Hunt", points: [[47.5, 19.0], [47.53, 19.03]] },
    { key: "x", team: "hunter", name: "Short", points: [[47.5, 19.0]] },
  ],
  events: [
    { at_s: 10, kind: "tag_done", spot: "A", pos: [47.5, 19.0], by: "Ann" },
    { at_s: 20, kind: "tag_done", spot: "B", pos: [47.5, 19.0], by: "Ann" },
    { at_s: 25, kind: "tag_scrubbed", spot: "A", pos: [47.5, 19.0], by: "Hunt" },
    { at_s: 40, kind: "caught", spot: null, pos: [47.5, 19.0], by: "Hunt" },
    { at_s: 41, kind: "mystery", spot: null, pos: [47.5, 19.0], by: null },
    { at_s: 42, kind: "tag_dried", spot: "B", pos: null, by: "Ann" },
  ],
  spots: [{ letter: "A", pos: [47.5, 19.0], state: "open" }, { letter: "B", state: "dry" }],
};

test("tracks are coloured by team and your own is thicker and last", () => {
  const l = recapLayers(recap, "dodger", "Ann");
  assert.equal(l.tracks.length, 3);
  const mine = l.tracks[l.tracks.length - 1];
  assert.equal(mine.name, "Ann");
  assert.ok(mine.mine);
  const bot = l.tracks.find((t) => t.name === "Bot");
  assert.equal(bot.color, DODGER_COLOR);
  assert.equal(l.tracks.find((t) => t.name === "Hunt").color, HUNTER_COLOR);
  assert.ok(mine.width > bot.width);
  assert.ok(!bot.mine);
});

test("marks skip unknown kinds and events without a position; spots need a position", () => {
  const l = recapLayers(recap, "hunter", "Hunt");
  assert.deepEqual(l.marks.map((m) => m.icon), ["💧", "💧", "🧽", "✖"]);
  assert.equal(l.spots.length, 1);
  assert.ok(l.tracks.find((t) => t.name === "Hunt").mine);
});

test("missing fields and no name are tolerated", () => {
  for (const r of [null, undefined, {}, { tracks: [{}], events: [{}], spots: [{}] }]) {
    const l = recapLayers(r, "dodger", undefined);
    assert.deepEqual(l, { tracks: [], spots: [], marks: [] });
  }
  assert.ok(!recapLayers(recap, "dodger", undefined).tracks.some((t) => t.mine));
});

test("recapLine counts the events", () => {
  assert.equal(recapLine(recap), "2 tags, 1 scrubbed, 1 dried, 1 catch");
  assert.equal(recapLine({ events: [{ kind: "caught" }, { kind: "caught" }] }), "2 catches");
  assert.equal(recapLine({ events: [{ kind: "tag_done" }] }), "1 tag");
  assert.equal(recapLine({}), "No tags this round");
  assert.equal(recapLine(null), "No tags this round");
});
