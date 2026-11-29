// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  coachStep, flyPlan, markTutorialDone, planKicker, roundLabel, startBanner, tutorialDone,
} from
  "../../src/fare_dodger/live/static/intro-core.js";

const A = { letter: "A", pos: [47.5, 19.05], state: "open" };
function snap(over = {}, spotA = {}) {
  return {
    mode: "tags", status: "running", plan: false, won: null, ride: null,
    tags: { hold_s: 3, wet_s: 15, to_win: 1, spots: [{ ...A, ...spotA }], route: null },
    ...over,
  };
}
const walkRoute = { spot: "A", next: { kind: "walk", metres: 300, to: "A" } };
const rideRoute = {
  spot: "A",
  next: { kind: "ride", mode: "tram", route: "4", leaves_in_s: 20, off_at: "Oktogon" },
};

test("banner text per side uses the block numbers", () => {
  const tags = { spots: [{}, {}, {}, {}], to_win: 2, hold_s: 3, wet_s: 15 };
  const d = startBanner("dodger", tags, 1);
  assert.equal(d.title, "Tag 2 of 4 spots");
  assert.equal(d.line,
    "Hold 3 s on a spot, keep it wet 15 s. Stay away from the Bounty Hunters.");
  const h = startBanner("hunter", tags, 1);
  assert.equal(h.title, "Guard 4 spots");
  assert.equal(h.line, "Scrub a wet tag within 15 s. Catch every Dodger.");
  const t = startBanner("dodger", { spots: [{}], to_win: 1, hold_s: 2, wet_s: 9 }, 1);
  assert.match(t.line, /Hold 2 s .* wet 9 s/);
  assert.equal(t.title, "Tag 1 of 1 spot");
  assert.equal(startBanner("hunter", { spots: [{}] }, 1).title, "Guard 1 spot");
});

const spots = [
  { pos: [47.50, 19.04] }, { pos: [47.51, 19.06] }, { pos: [47.49, 19.05] },
  { pos: [47.505, 19.07] },
];
const me = [47.50, 19.05];

test("flyPlan has n + 2 steps and a total under planS - 1 seconds", () => {
  for (const planS of [10, 20, 30]) {
    const steps = flyPlan(spots, me, planS, 800);
    assert.equal(steps.length, spots.length + 2);
    const total = steps.reduce((a, s) => a + s.ms, 0);
    assert.ok(total < (planS - 1) * 1000, `${total} for ${planS}`);
    assert.deepEqual(steps[1].center, spots[0].pos);
    assert.equal(steps[1].zoom, 16.8);
    assert.deepEqual(steps[steps.length - 1].center, me);
    assert.equal(steps[steps.length - 1].zoom, 17.2);
  }
  assert.equal(flyPlan(spots, me, 60, 800)[1].ms, 1400);
});

test("the overview zoom is clamped", () => {
  const far = [{ pos: [47.0, 19.0] }, { pos: [48.0, 20.0] }];
  assert.equal(flyPlan(far, me, 20, 800)[0].zoom, 12.5);
  const near = [{ pos: [47.5, 19.05] }];
  assert.equal(flyPlan(near, [47.5, 19.05], 20, 800)[0].zoom, 16);
  const mid = flyPlan(spots, me, 20, 800)[0].zoom;
  assert.ok(mid > 12.5 && mid < 16);
  assert.deepEqual(flyPlan([], null, 20, 800), []);
});

test("coach: plan phase", () => {
  assert.equal(coachStep(snap({ plan: true }), null, false, true),
    "This is spot A. Tag it to win the round.");
});

test("coach: the spot A line is only for the fly-over", () => {
  assert.equal(coachStep(snap({ plan: true }), null, false, true),
    "This is spot A. Tag it to win the round.");
  const s = snap({ plan: true });
  s.tags.route = walkRoute;
  assert.equal(coachStep(s, null, false, false), "Follow the dotted line to A.");
  assert.equal(coachStep(snap({ plan: true }), null, false, false),
    "Get ready. The round starts soon.");
});

test("coach: no board prompt on a walk-only route", () => {
  const s = snap();
  s.tags.route = walkRoute;
  assert.equal(coachStep(s, { kind: "board" }, false), "Follow the dotted line to A.");
});

test("coach: on the wrong vehicle says get off", () => {
  const s = snap({ ride: { trip: "t1" } });
  s.tags.route = { spot: "A", next: { kind: "walk", metres: 90, to: "A" } };
  assert.equal(coachStep(s, { kind: "get_off" }, false), "Get off now.");
  s.tags.route = { spot: "A", next: { kind: "ride", riding: false, trip: "t2" } };
  assert.equal(coachStep(s, { kind: "get_off" }, false), "Get off now.");
});

test("coach: route with a ride ahead and walk only", () => {
  const ride = snap();
  ride.tags.route = rideRoute;
  assert.equal(coachStep(ride, null, false), "Follow the dotted line. Tram 4 leaves in 20 s");
  const walk = snap();
  walk.tags.route = walkRoute;
  assert.equal(coachStep(walk, null, false), "Follow the dotted line to A.");
});

test("coach: board action differs on touch and desktop", () => {
  const act = { kind: "board" };
  assert.equal(coachStep(snap(), act, true), "Press the big button to get on.");
  assert.equal(coachStep(snap(), act, false), "Press Space to get on.");
});

test("coach: riding", () => {
  const s = snap({ ride: { trip: "t1" } });
  s.tags.route = { spot: "A", next: { kind: "ride", riding: true, off_at: "Oktogon" } };
  assert.equal(coachStep(s, { kind: "get_off" }, false), "Stay on until Oktogon.");
});

test("coach: tag action", () => {
  const act = { kind: "tag" };
  assert.equal(coachStep(snap(), act, true), "Hold the button for 3 s to tag A.");
  assert.equal(coachStep(snap(), act, false), "Hold Space for 3 s to tag A.");
});

test("coach: A tagging, wet, scrubbed", () => {
  assert.equal(coachStep(snap({}, { state: "tagging" }), { kind: "tag" }, false),
    "Keep holding. Do not move.");
  assert.equal(coachStep(snap({}, { state: "wet" }), null, false),
    "A is wet. Keep it wet for 15 s. A Bounty Hunter may come to scrub it.");
  assert.equal(coachStep(snap({}, { state: "scrubbed" }), null, false),
    "The hunter scrubbed A. Tag it again!");
});

test("coach: round won and lost", () => {
  assert.equal(coachStep(snap({ status: "tagged", won: true }), null, false),
    "You did it! That is Tags.");
  assert.equal(coachStep(snap({ status: "time_up", won: false }), null, false),
    "Not this time. Play a real match to try again.");
});

test("coach: nothing to say without data", () => {
  assert.equal(coachStep(null, null, false), "");
  assert.equal(coachStep(snap({ mode: "classic" }), null, false), "");
  assert.equal(coachStep(snap(), null, false), "");
});

function fakeStorage() {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, v) };
}
const broken = {
  getItem() { throw new Error("blocked"); },
  setItem() { throw new Error("blocked"); },
};

test("tutorial storage round trip", () => {
  const st = fakeStorage();
  assert.equal(tutorialDone(st), false);
  assert.equal(markTutorialDone(st), true);
  assert.equal(tutorialDone(st), true);
  assert.equal(st.getItem("fare-dodger-tutorial"), "done");
});

test("tutorial storage that throws never throws", () => {
  assert.equal(tutorialDone(broken), false);
  assert.equal(markTutorialDone(broken), false);
  assert.equal(tutorialDone(null), false);
  assert.equal(markTutorialDone(undefined), false);
});

test("roundLabel: tutorial says Tutorial, else the round in both lengths", () => {
  const m = { round: 1, regulation: 2, overtime: false };
  assert.equal(roundLabel(m, true), "Tutorial");
  assert.equal(roundLabel(m, true, true), "Tutorial");
  assert.equal(roundLabel(m, false), "Round 1 of 2");
  assert.equal(roundLabel(m, false, true), "Round 1/2");
  const ot = { round: 3, regulation: 2, overtime: true };
  assert.equal(roundLabel(ot, false), "Overtime · round 3");
  assert.equal(roundLabel(ot, false, true), "Overtime 3");
});

test("planKicker: no round number in the tutorial", () => {
  assert.equal(planKicker(true, 1, "Dodger", "Buda"), "Plan · Tutorial · Dodger · Buda");
  assert.equal(planKicker(false, 2, "Hunter", "Buda"), "Plan · round 2 · Hunter · Buda");
});
