// Run with: node --test tests/js/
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
const deps = () => [
  { trip: 11, route: "9", mode: "bus", headsign: "Moszkva ter", in_s: 5, waiting: false },
  { trip: 1834, route: "4", mode: "tram", headsign: "Szell Kalman ter", in_s: 20,
    waiting: false },
];
const stop = () => ({ name: "Oktogon", departures: deps() });
const here = (action, progress = 0) => ({ spot: "A", action, progress });
const tagsHere = (h, route = null) => ({ here: h, route, spots: [] });

test("classic gives null", () => {
  assert.equal(bestAction(snap({ mode: "classic", stop: stop() }), OPTS), null);
});

test("not running, caught or held give null", () => {
  const t = tagsHere(here("tag"));
  assert.equal(bestAction(snap({ status: "over", tags: t }), OPTS), null);
  assert.equal(bestAction(snap({ player: { state: "caught" }, tags: t }), OPTS), null);
  assert.equal(bestAction(snap({ player: { state: "held" }, tags: t }), OPTS), null);
  assert.equal(bestAction(snap({ held_s: 12, tags: t }), OPTS), null);
});

test("plan phase allows only a ticket", () => {
  assert.equal(bestAction(snap({ plan: true, tags: tagsHere(here("tag")) }), OPTS), null);
  assert.equal(bestAction(snap({ plan: true, stop: stop() }), OPTS).kind, "ticket");
  const riding = snap({ plan: true, ride: { trip: 1, fined: false, alight_at: null } });
  assert.equal(bestAction(riding, OPTS), null);
  const waiting = snap({ plan: true, waiting: { route: "4", in_s: 9 } });
  assert.equal(bestAction(waiting, OPTS), null);
  const noMoney = snap({ plan: true, stop: stop(), wallet: { money: 0, tickets: 0 } });
  assert.equal(bestAction(noMoney, OPTS), null);
});

test("holding stays sticky while here is set, with progress", () => {
  const s = snap({ tags: tagsHere(here("scrub", 0.6)),
    ride: { trip: 1, fined: false } });
  const a = bestAction(s, { ...OPTS, holding: true });
  assert.equal(a.kind, "scrub");
  assert.equal(a.hold, true);
  assert.equal(a.label, "Scrubbing A 60%");
});

test("holding with a spot away falls through to the other rules", () => {
  const s = snap({ stop: stop() });
  assert.equal(bestAction(s, { ...OPTS, holding: true }).kind, "ticket");
});

test("at a spot: tag or scrub", () => {
  const tag = bestAction(snap({ tags: tagsHere(here("tag")) }), OPTS);
  assert.equal(tag.kind, "tag");
  assert.equal(tag.label, "Hold to tag A");
  assert.equal(tag.hold, true);
  const scrub = bestAction(snap({ role: "hunter", tags: tagsHere(here("scrub")) }), OPTS);
  assert.equal(scrub.kind, "scrub");
  assert.equal(scrub.label, "Hold to scrub A");
});

test("at a spot beats riding and boarding", () => {
  const s = snap({ ride: { trip: 1, fined: false, alight_at: null }, stop: stop(),
    tags: tagsHere(here("tag")) });
  assert.equal(bestAction(s, OPTS).kind, "tag");
});

test("riding: get off with the route's stop, stay on, or locked when fined", () => {
  const route = { spot: "C", next: { kind: "ride", trip: 7, riding: true,
    off_at: "Deák Ferenc tér" } };
  const on = (extra) => snap({ ride: { trip: 7, fined: false, alight_at: null, ...extra },
    tags: tagsHere(null, route) });
  const off = bestAction(on({}), OPTS);
  assert.equal(off.kind, "get_off");
  assert.equal(off.label, "Get off");
  assert.equal(off.detail, "at Deák Ferenc tér");
  assert.deepEqual(off.msg, { type: "use" });
  assert.equal(off.hold, false);
  const other = bestAction(snap({ ride: { trip: 8, fined: false, alight_at: null },
    tags: tagsHere(null, route) }), OPTS);
  assert.equal(other.kind, "get_off");
  assert.equal(other.detail, "");
  const stay = bestAction(on({ alight_at: "Oktogon" }), OPTS);
  assert.equal(stay.kind, "stay_on");
  assert.equal(stay.label, "Stay on");
  assert.deepEqual(stay.msg, { type: "use" });
  assert.equal(bestAction(on({ fined: true }), OPTS), null);
});

test("waiting: cancel with the departure", () => {
  const s = snap({ waiting: { route: "4", headsign: "Szell Kalman ter", in_s: 12 },
    stop: { name: "Oktogon", departures: [{ ...deps()[1], waiting: true }] } });
  const a = bestAction(s, OPTS);
  assert.equal(a.kind, "cancel");
  assert.equal(a.label, "Cancel");
  assert.equal(a.detail, "Tram 4 in 0:12");
  assert.deepEqual(a.msg, { type: "use" });
});

test("a Dodger with money and no ticket is offered a ticket first", () => {
  const a = bestAction(snap({ stop: stop() }), OPTS);
  assert.equal(a.kind, "ticket");
  assert.equal(a.label, "Buy ticket");
  assert.equal(a.detail, "450 Ft");
  assert.deepEqual(a.msg, { type: "ticket" });
});

test("no ticket for a Dodger with a ticket or too little money, and a hunter never", () => {
  const cases = [
    snap({ stop: stop(), wallet: { money: 1000, tickets: 1 } }),
    snap({ stop: stop(), wallet: { money: 449, tickets: 0 } }),
    snap({ stop: stop(), role: "hunter", wallet: null }),
    snap({ stop: stop(), role: "hunter", wallet: { money: 1000, tickets: 0 } }),
  ];
  for (const s of cases) assert.equal(bestAction(s, OPTS).kind, "board");
});

test("board picks the route's trip when listed", () => {
  const s = snap({ stop: stop(), wallet: { money: 0, tickets: 0 },
    tags: tagsHere(null, { spot: "C", next: { kind: "ride", trip: 1834 } }) });
  const a = bestAction(s, OPTS);
  assert.equal(a.kind, "board");
  assert.equal(a.label, "Board Tram 4");
  assert.equal(a.detail, "to Szell Kalman ter · 0:20");
  assert.deepEqual(a.msg, { type: "wait", index: 1, trip: 1834 });
});

test("a route trip that is not listed offers no board", () => {
  const s = snap({ stop: stop(), wallet: null,
    tags: tagsHere(null, { spot: "C", next: { kind: "ride", trip: 999 } }) });
  assert.equal(bestAction(s, OPTS), null);
});

test("without a route the first departure is boarded", () => {
  const a = bestAction(snap({ stop: stop(), wallet: null }), OPTS);
  assert.equal(a.label, "Board Bus 9");
});

test("a walk-only route offers no ticket and no board", () => {
  const walk = tagsHere(null, { spot: "A", next: { kind: "walk", to: "A", metres: 320 } });
  assert.equal(bestAction(snap({ stop: stop(), tags: walk }), OPTS), null);
  assert.equal(bestAction(snap({ stop: stop(), wallet: null, tags: walk }), OPTS), null);
  assert.equal(bestAction(snap({ plan: true, stop: stop(), tags: walk }), OPTS), null);
});

test("a stop with no departures gives null", () => {
  const s = snap({ stop: { name: "Oktogon", departures: [] }, wallet: null });
  assert.equal(bestAction(s, OPTS), null);
});

test("nothing around gives null", () => {
  assert.equal(bestAction(snap(), OPTS), null);
});
