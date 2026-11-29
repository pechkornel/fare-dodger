// Run with: node --test tests/js/
// Priority edges of bestAction: caught, held, plan phase, holding.
import assert from "node:assert/strict";
import { test } from "node:test";

import { bestAction } from "../../src/fare_dodger/live/static/action-core.js";

function snap(extra = {}) {
  return {
    mode: "tags", status: "running", role: "dodger", plan: false,
    player: { state: "walk" }, held_s: null, wallet: { money: 1000, tickets: 0 },
    ride: null, waiting: null, stop: null,
    tags: { here: null, route: null, spots: [] },
    ...extra,
  };
}

const OPTS = { holding: false, touch: false, ticketPrice: 450 };
const dep = (extra = {}) => ({ trip: 11, route: "9", mode: "bus", headsign: "Moszkva ter",
  in_s: 5, waiting: false, ...extra });
const stop = () => ({ name: "Oktogon", departures: [dep()] });
const at = (action, progress = 0) => ({ spot: "A", action, progress });

test("null or missing snapshot gives null", () => {
  assert.equal(bestAction(null, OPTS), null);
  assert.equal(bestAction(undefined, OPTS), null);
  assert.equal(bestAction({}, OPTS), null);
});

test("a held_s of zero still counts as held", () => {
  assert.equal(bestAction(snap({ held_s: 0, stop: stop() }), OPTS), null);
});

test("caught beats holding, a spot, a ride and the plan phase", () => {
  const busy = { player: { state: "caught" }, plan: true, stop: stop(),
    ride: { trip: 1, fined: false }, tags: { here: at("tag", 0.5), route: null, spots: [] } };
  assert.equal(bestAction(snap(busy), { ...OPTS, holding: true }), null);
});

test("held beats a spot, a ride and a ticket", () => {
  const busy = { held_s: 5, stop: stop(), ride: { trip: 1, fined: false },
    tags: { here: at("scrub"), route: null, spots: [] } };
  assert.equal(bestAction(snap(busy), { ...OPTS, holding: true }), null);
});

test("the plan phase hides tag, ride, wait and board but keeps the ticket", () => {
  const here = { here: at("tag"), route: null, spots: [] };
  assert.equal(bestAction(snap({ plan: true, tags: here, stop: stop() }), OPTS).kind, "ticket");
  assert.equal(bestAction(snap({ plan: true, tags: here }), OPTS), null);
  const noStop = snap({ plan: true, stop: { name: "X", departures: [] } });
  assert.equal(bestAction(noStop, OPTS), null);
});

test("the plan phase offers no ticket to a hunter or a Dodger with a ticket", () => {
  assert.equal(bestAction(snap({ plan: true, stop: stop(), role: "hunter", wallet: null }), OPTS),
    null);
  const owned = snap({ plan: true, stop: stop(), wallet: { money: 1000, tickets: 2 } });
  assert.equal(bestAction(owned, OPTS), null);
});

test("a ticket costing exactly the money is still offered", () => {
  const s = snap({ stop: stop(), wallet: { money: 450, tickets: 0 } });
  assert.equal(bestAction(s, OPTS).kind, "ticket");
});

test("holding without progress shows the plain hold label", () => {
  const a = bestAction(snap({ tags: { here: at("tag", 0), route: null, spots: [] } }),
    { ...OPTS, holding: true });
  assert.equal(a.label, "Hold to tag A");
  assert.equal(a.hold, true);
});

test("holding clamps progress to 0..100 percent", () => {
  const over = bestAction(snap({ tags: { here: at("tag", 1.7), route: null, spots: [] } }),
    { ...OPTS, holding: true });
  assert.equal(over.label, "Tagging A 100%");
  const under = bestAction(snap({ tags: { here: at("scrub", -0.4), route: null, spots: [] } }),
    { ...OPTS, holding: true });
  assert.equal(under.label, "Hold to scrub A");
});

test("not holding ignores progress in the label", () => {
  const a = bestAction(snap({ tags: { here: at("tag", 0.8), route: null, spots: [] } }), OPTS);
  assert.equal(a.label, "Hold to tag A");
});

test("holding with no spot here falls to the ride rules", () => {
  const s = snap({ ride: { trip: 1, fined: false, alight_at: null } });
  assert.equal(bestAction(s, { ...OPTS, holding: true }).kind, "get_off");
});

test("riding beats waiting and boarding", () => {
  const s = snap({ ride: { trip: 1, fined: false, alight_at: null },
    waiting: { route: "9", in_s: 3 }, stop: stop() });
  assert.equal(bestAction(s, OPTS).kind, "get_off");
});

test("waiting beats the ticket and boarding", () => {
  const s = snap({ waiting: { route: "9", in_s: 3 }, stop: stop() });
  assert.equal(bestAction(s, OPTS).kind, "cancel");
});

test("cancel falls back to the waiting route when no departure is flagged", () => {
  const s = snap({ waiting: { route: "9", in_s: 65 }, stop: stop() });
  const a = bestAction(s, OPTS);
  assert.equal(a.detail, "9 in 1:05");
});

test("a fined rider gets no action even with a spot-free stop around", () => {
  const s = snap({ ride: { trip: 1, fined: true, alight_at: "Oktogon" }, stop: stop() });
  assert.equal(bestAction(s, OPTS), null);
});

test("a negative countdown shows 0:00", () => {
  const s = snap({ waiting: { route: "9", in_s: -4 }, stop: stop() });
  assert.equal(bestAction(s, OPTS).detail, "9 in 0:00");
});

test("a classic or unknown mode never gets an action", () => {
  assert.equal(bestAction(snap({ mode: undefined, stop: stop() }), OPTS), null);
  assert.equal(bestAction(snap({ mode: "classic", tags: { here: at("tag") } }), OPTS), null);
});
