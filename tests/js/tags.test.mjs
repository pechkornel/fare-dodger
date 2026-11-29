// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { STATES, arrowTarget, bankText, holdChanged, holdHint, normalizeMode, pingEvery,
  planText, roundStarted, spotStyle, spreadPoints, statusText } from
  "../../src/fare_dodger/live/static/tags-core.js";

function spot(letter, state, extra = {}) {
  return {
    letter, name: `Spot ${letter}`, kind: "church", near: "Main utca", pos: [47.5, 19.05],
    state, progress: null, by: null, wet_left_s: null, tagger: null, distance_m: 100, ...extra,
  };
}

function sample(here = null) {
  return {
    to_win: 2, dried: 1, hold_s: 3, wet_s: 15, scrub_s: 3, radius_m: 25, ping_every_s: 180,
    spots: [
      spot("A", "open"), spot("B", "wet", { wet_left_s: 11.2, tagger: "Ann" }),
      spot("C", "dry", { tagger: "Ann" }), spot("D", "scrubbed"),
    ],
    here,
  };
}

test("every state has a full style", () => {
  assert.deepEqual([...STATES].sort(),
    ["dry", "open", "scrubbed", "scrubbing", "tagging", "wet"]);
  for (const state of STATES) {
    const st = spotStyle({ state, wet_left_s: 4.2 });
    for (const key of ["fill", "ring", "icon", "pulse"]) assert.ok(key in st, `${state} ${key}`);
    assert.equal(typeof st.pulse, "boolean");
  }
});

test("styles: pulse only while tagging or scrubbing, wet shows a drop with seconds", () => {
  assert.equal(spotStyle({ state: "tagging" }).pulse, true);
  assert.equal(spotStyle({ state: "scrubbing", wet_left_s: 5 }).pulse, true);
  assert.equal(spotStyle({ state: "open" }).pulse, false);
  assert.match(spotStyle({ state: "wet", wet_left_s: 11.2 }).icon, /12/);
  assert.notEqual(spotStyle({ state: "open" }).fill, spotStyle({ state: "dry" }).fill);
});

test("an unknown state falls back to the open style", () => {
  assert.deepEqual(spotStyle({ state: "weird" }), spotStyle({ state: "open" }));
});

test("status line for a sample tags block", () => {
  assert.equal(statusText(sample()), "dry 1/2 · A ○  B 💧12  C ✓  D ◌");
});

test("status line is empty without tags", () => {
  assert.equal(statusText(null), "");
});

test("hint: Dodger at an open spot", () => {
  const here = { spot: "A", action: "tag", progress: null };
  assert.equal(holdHint(sample(here), "dodger", false), "Hold Q to tag A");
});

test("hint: tagging with progress", () => {
  const here = { spot: "A", action: "tag", progress: 0.6 };
  assert.equal(holdHint(sample(here), "dodger", false), "Tagging A… 60%");
});

test("hint: hunter at a wet spot", () => {
  const here = { spot: "B", action: "scrub", progress: null };
  assert.equal(holdHint(sample(here), "hunter", false), "Hold Q to scrub B");
  const busy = { spot: "B", action: "scrub", progress: 0.25 };
  assert.equal(holdHint(sample(busy), "hunter", false), "Scrubbing B… 25%");
});

test("hint: touch wording has no key", () => {
  const tag = { spot: "A", action: "tag", progress: null };
  const scrub = { spot: "B", action: "scrub", progress: null };
  assert.equal(holdHint(sample(tag), "dodger", true), "Hold the button to tag A");
  assert.equal(holdHint(sample(scrub), "hunter", true), "Hold the button to scrub B");
  assert.ok(!/Q/.test(holdHint(sample(tag), "dodger", true)));
});

test("hint: null when here is null or tags is missing", () => {
  assert.equal(holdHint(sample(null), "dodger", false), null);
  assert.equal(holdHint(null, "dodger", false), null);
});

test("holdChanged releases when here goes null", () => {
  const here = { spot: "A", action: "tag", progress: 0.2 };
  assert.equal(holdChanged(here, null, true), true);
  assert.equal(holdChanged(here, null, false), false);
});

test("holdChanged releases when the spot changes, not while it stays", () => {
  const a = { spot: "A", action: "tag", progress: 0.2 };
  const a2 = { spot: "A", action: "tag", progress: 0.5 };
  const b = { spot: "B", action: "scrub", progress: null };
  assert.equal(holdChanged(a, a2, true), false);
  assert.equal(holdChanged(a, b, true), true);
  assert.equal(holdChanged(null, null, true), false);
  assert.equal(holdChanged(null, a, true), false);
});

test("normalizeMode defaults to tags", () => {
  assert.equal(normalizeMode("classic"), "classic");
  assert.equal(normalizeMode("tags"), "tags");
  assert.equal(normalizeMode(null), "tags");
  assert.equal(normalizeMode("junk"), "tags");
});

test("bankText", () => {
  assert.equal(bankText(null), "");
  assert.equal(bankText({ bank: 1200, earned: null }), "Bank 1200 Ft");
  assert.equal(bankText({ bank: 1200, earned: 300 }), "Bank 1200 Ft · +300 this round");
  assert.equal(bankText({ bank: 800, earned: -100 }), "Bank 800 Ft · -100 this round");
  assert.equal(bankText({ bank: 0, earned: 0 }), "Bank 0 Ft · +0 this round");
});

test("planText names the goal for each role", () => {
  assert.equal(planText(2, "Dodger", "Buda"),
    "Plan · round 2 · you are the Dodger · Buda · Tag 2 spots and guard them until they dry");
  assert.equal(planText(1, "Bounty Hunter", "Pest", { to_win: 3, spots: sample().spots }),
    "Plan · round 1 · you are the Bounty Hunter · Pest · Guard A to D and scrub wet tags");
  assert.match(planText(1, "Dodger", "Pest", { to_win: 3, spots: [] }), /Tag 3 spots/);
});

test("pingEvery prefers the round's own interval over the world view", () => {
  assert.equal(pingEvery({ ping_every_s: 600 }, { ping_every_s: 120 }), 600);
  assert.equal(pingEvery({ ping_every_s: 120 }, { ping_every_s: 600 }), 120);
  assert.equal(pingEvery({}, { ping_every_s: 120 }), 120);
  assert.equal(pingEvery({ ping_every_s: 0 }, { ping_every_s: 120 }), 120);
});

test("roundStarted: a new round number resets the hold state", () => {
  assert.equal(roundStarted(null, 1), true);
  assert.equal(roundStarted(1, 1), false);
  assert.equal(roundStarted(1, 2), true);
  assert.equal(roundStarted(2, undefined), false);
});

test("spreadPoints: far dots stay put, close ones are pushed apart", () => {
  const far = [{ x: 0, y: 0 }, { x: 50, y: 0 }];
  assert.deepEqual(spreadPoints(far, 20), far);
  const near = spreadPoints([{ x: 10, y: 10 }, { x: 12, y: 10 }, { x: 11, y: 11 }], 20);
  for (let i = 0; i < near.length; i++) {
    for (let j = i + 1; j < near.length; j++) {
      const d = Math.hypot(near[i].x - near[j].x, near[i].y - near[j].y);
      assert.ok(d >= 19.5, `pair ${i},${j} distance ${d}`);
    }
  }
});

test("spreadPoints: identical points fan out, input is not changed", () => {
  const same = [{ x: 5, y: 5 }, { x: 5, y: 5 }, { x: 5, y: 5 }, { x: 5, y: 5 }];
  const out = spreadPoints(same, 16);
  assert.deepEqual(same[0], { x: 5, y: 5 });
  for (let i = 0; i < out.length; i++) {
    for (let j = i + 1; j < out.length; j++) {
      assert.ok(Math.hypot(out[i].x - out[j].x, out[i].y - out[j].y) >= 15.5);
    }
  }
  assert.deepEqual(spreadPoints([], 10), []);
});

test("arrowTarget: Dodgers go for the nearest open or scrubbed spot", () => {
  const t = sample();
  t.spots[0].distance_m = 900;                    // A open
  t.spots[3].distance_m = 400;                    // D scrubbed
  t.spots[1].distance_m = 50;                     // B wet, not wanted
  assert.equal(arrowTarget(t, "dodger").letter, "D");
  t.spots[3].state = "dry";
  assert.equal(arrowTarget(t, "dodger").letter, "A");
});

test("arrowTarget: hunters go for the nearest wet spot", () => {
  const t = sample();
  t.spots[1].distance_m = 700;
  assert.equal(arrowTarget(t, "hunter").letter, "B");
  t.spots[1].state = "dry";
  assert.equal(arrowTarget(t, "hunter"), null);
});

test("arrowTarget: null without tags, nothing open, or all dry", () => {
  assert.equal(arrowTarget(null, "dodger"), null);
  const t = sample();
  for (const s of t.spots) s.state = "dry";
  assert.equal(arrowTarget(t, "dodger"), null);
});

test("open spots get a strong colour that no other state shares", () => {
  const open = spotStyle({ state: "open" });
  for (const state of STATES.filter((x) => x !== "open")) {
    assert.notEqual(spotStyle({ state, wet_left_s: 3 }).fill, open.fill, state);
  }
  assert.notEqual(open.fill, "#ffffff");
});
