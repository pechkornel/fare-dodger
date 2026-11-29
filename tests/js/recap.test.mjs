// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { DODGER_COLOR, HUNTER_COLOR, fitProjection, recapLayers, recapLine, recapPoints } from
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

test("track widths: yours 4, the others 2.5", () => {
  const layers = recapLayers(recap, "dodger", "Ann");
  assert.equal(layers.tracks.find((t) => t.mine).width, 4);
  assert.equal(layers.tracks.find((t) => !t.mine).width, 2.5);
});

test("fitProjection fits the points into the square with padding, centred", () => {
  const pts = [[47.50, 19.00], [47.51, 19.02]];
  const fit = fitProjection(pts, 200, 20, Math.cos((47.5 * Math.PI) / 180));
  const xy = pts.map(fit.project);
  for (const [x, y] of xy) {
    assert.ok(x >= 19.99 && x <= 180.01 && y >= 19.99 && y <= 180.01, `${x},${y}`);
  }
  // North is up, east is right, and the long side touches the padding.
  assert.ok(xy[1][1] < xy[0][1] && xy[1][0] > xy[0][0]);
  const w = xy[1][0] - xy[0][0];
  const h = xy[0][1] - xy[1][1];
  assert.ok(Math.abs(Math.max(w, h) - 160) < 0.01);
  assert.ok(Math.abs(xy[0][0] + xy[1][0] - 200) < 0.01);   // centred
});

test("fitProjection copes with one point and with none", () => {
  const one = fitProjection([[47.5, 19.0]], 200, 20, 0.7);
  const [x, y] = one.project([47.5, 19.0]);
  assert.ok(Math.abs(x - 100) < 0.01 && Math.abs(y - 100) < 0.01);
  assert.equal(typeof fitProjection([], 200, 20, 0.7).project, "function");
});

test("recapPoints gathers track and spot points", () => {
  const pts = recapPoints(recapLayers(recap, "dodger", "Ann"));
  assert.ok(pts.length >= 6);
  assert.ok(pts.every((p) => p.length === 2));
});

test("recapLine counts the events", () => {
  assert.equal(recapLine(recap), "2 tags, 1 scrubbed, 1 dried, 1 catch");
  assert.equal(recapLine({ events: [{ kind: "caught" }, { kind: "caught" }] }), "2 catches");
  assert.equal(recapLine({ events: [{ kind: "tag_done" }] }), "1 tag");
  assert.equal(recapLine({}), "No tags this round");
  assert.equal(recapLine(null), "No tags this round");
});
