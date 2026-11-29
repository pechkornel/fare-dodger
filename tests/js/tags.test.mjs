// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { STATES, bankText, holdChanged, holdHint, normalizeMode, pingEvery, planText,
  roundStarted, spotStyle, statusText } from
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
