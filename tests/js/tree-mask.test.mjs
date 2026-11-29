// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { ROAD_CLEARANCE_M, ROAD_WIDTH_M, TreeMask, pointInRing, treeSpot } from
  "../../src/fare_dodger/live/static/tree-mask.js";

const pts = (...xy) => xy.map(([x, y]) => ({ x, y }));
const square = (x0, y0, x1, y1) => pts([x0, y0], [x1, y0], [x1, y1], [x0, y1]);

test("pointInRing: inside and outside a square", () => {
  const ring = square(0, 0, 10, 10);
  assert.equal(pointInRing(5, 5, ring), true);
  assert.equal(pointInRing(15, 5, ring), false);
});

test("water square blocks its inside, not the point beside it", () => {
  const mask = new TreeMask();
  mask.addArea([square(0, 0, 20, 20)]);
  assert.equal(mask.blocked(10, 10), true);
  assert.equal(mask.blocked(21, 10), false);
});

test("a primary line blocks within width / 2 + clearance", () => {
  const mask = new TreeMask();
  mask.addLine(pts([0, 0], [100, 0]), "primary");
  assert.equal(ROAD_WIDTH_M.primary / 2 + ROAD_CLEARANCE_M, 6);
  assert.equal(mask.blocked(50, 4), true);
  assert.equal(mask.blocked(50, 7), false);
});

test("a path line and an unknown class block nothing", () => {
  const mask = new TreeMask();
  mask.addLine(pts([0, 0], [100, 0]), "path");
  mask.addLine(pts([0, 0], [100, 0]), "no-such-class");
  assert.equal(mask.blocked(50, 0), false);
});

test("a point inside an area's hole is not blocked by that area", () => {
  const mask = new TreeMask();
  mask.addArea([square(0, 0, 100, 100), square(40, 40, 60, 60)]);
  assert.equal(mask.blocked(50, 50), false);
  assert.equal(mask.blocked(20, 20), true);
});

test("shapes spanning several cells are found from every cell", () => {
  const mask = new TreeMask(32);
  mask.addArea([square(0, 0, 200, 40)]);
  for (const x of [5, 40, 70, 100, 130, 190]) assert.equal(mask.blocked(x, 20), true, `x=${x}`);
  mask.addLine(pts([0, 100], [300, 100]), "secondary");
  for (const x of [1, 50, 120, 200, 299]) assert.equal(mask.blocked(x, 101), true, `x=${x}`);
});

test("a line that runs diagonally across cells blocks near the middle", () => {
  const mask = new TreeMask(32);
  mask.addLine(pts([0, 0], [200, 200]), "minor");
  assert.equal(mask.blocked(100, 101), true);
  assert.equal(mask.blocked(100, 130), false);
});

test("treeSpot: outside, hole, water, plant", () => {
  const mask = new TreeMask();
  mask.addArea([square(70, 70, 80, 80)]);
  const ring = square(0, 0, 100, 100);
  const holes = [square(40, 40, 60, 60)];
  assert.equal(treeSpot(150, 50, ring, holes, mask), "outside");
  assert.equal(treeSpot(50, 50, ring, holes, mask), "blocked");
  assert.equal(treeSpot(75, 75, ring, holes, mask), "blocked");
  assert.equal(treeSpot(10, 10, ring, holes, mask), "plant");
});

test("treeSpot: a road blocks a spot inside the park", () => {
  const mask = new TreeMask();
  mask.addLine(pts([0, 10], [100, 10]), "minor");
  const ring = square(0, 0, 100, 100);
  assert.equal(treeSpot(50, 11, ring, [], mask), "blocked");
  assert.equal(treeSpot(50, 50, ring, [], mask), "plant");
});

test("cross-tile: a hole cut by a tile clip gets no tree from either piece", () => {
  // A 100 m park with a hole 40..60, split at x = 50 with a 2 m buffer. The hole is cut,
  // so each piece sees its half as a notch in the outer ring, not as a hole.
  const left = pts([0, 0], [52, 0], [52, 40], [40, 40], [40, 60], [52, 60], [52, 100], [0, 100]);
  const right = pts([48, 0], [100, 0], [100, 100], [48, 100], [48, 60], [60, 60], [60, 40],
    [48, 40]);
  const mask = new TreeMask();
  let planted = 0;
  for (let x = 1; x < 100; x += 1.5) {
    for (let y = 1; y < 100; y += 1.5) {
      const inHole = x > 40 && x < 60 && y > 40 && y < 60;
      for (const ring of [left, right]) {
        const spot = treeSpot(x, y, ring, [], mask);
        if (inHole) assert.notEqual(spot, "plant", `(${x}, ${y})`);
        else if (spot === "plant") planted++;
      }
    }
  }
  assert.ok(planted > 0);
});

test("hasUnseenTreeSpot: true until every grid spot of the park is seen", async () => {
  const { hasUnseenTreeSpot, treeGridSpot } = await import(
    "../../src/fare_dodger/live/static/tree-mask.js");
  const hash = (n) => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
  const ring = square(0, 0, 100, 100);
  const seen = new Set();
  assert.equal(hasUnseenTreeSpot(ring, 10, 0.85, seen, hash), true);
  for (let i = 0; i <= 10; i++) {
    for (let j = 0; j <= 10; j++) {
      const s = treeGridSpot(i, j, 10, 0.85, hash);
      if (s && pointInRing(s.x, s.y, ring)) seen.add(`t${i},${j}`);
    }
  }
  assert.equal(hasUnseenTreeSpot(ring, 10, 0.85, seen, hash), false);
  seen.delete([...seen][0]);
  assert.equal(hasUnseenTreeSpot(ring, 10, 0.85, seen, hash), true);
});

test("treeGridSpot: null above the density, a jittered spot inside its cell otherwise", async () => {
  const { treeGridSpot } = await import("../../src/fare_dodger/live/static/tree-mask.js");
  assert.equal(treeGridSpot(3, 4, 10, -1, () => 0.5), null);
  const s = treeGridSpot(3, 4, 10, 1, () => 0.5);
  assert.ok(s.x > 30 && s.x < 40 && s.y > 40 && s.y < 50);
});
