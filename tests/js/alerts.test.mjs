// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { ALERT_MS, QUEUE_MAX, alertFor, nextAlert, pickAlert } from
  "../../src/fare_dodger/live/static/alerts-core.js";

const tags = { wet_s: 15.0, dried: 0, to_win: 2 };
const ev = (kind, extra = {}) => ({
  kind, text: "", spot: "C", pos: [47.5, 19.05], by: "Ann", dried: 1, to_win: 2, ...extra,
});
const sel = (a) => a && [a.text, a.tone, a.sound, a.priority];

test("alert timing constants", () => {
  assert.equal(ALERT_MS, 2600);
  assert.equal(QUEUE_MAX, 3);
});

test("the alerts table, Dodger side", () => {
  const f = (k, x) => sel(alertFor(ev(k, x), "dodger", tags, "Ben"));
  assert.deepEqual(f("tag_done"), ["C tagged! Hunters heading to C", "good", "ok", 2]);
  assert.deepEqual(f("scrub_started"), ["Hunters scrubbing C!", "bad", "inspection", 3]);
  assert.deepEqual(f("scrub_cancelled"), ["Scrub at C stopped", "good", "ok", 2]);
  assert.deepEqual(f("tag_scrubbed"), ["C was scrubbed", "bad", "alight", 2]);
  assert.deepEqual(f("tag_dried"), ["C dried! 1 of 2", "good", "money", 3]);
  assert.equal(f("tag_started"), null);
  assert.equal(f("tag_cancelled"), null);
});

test("the alerts table, Bounty Hunter side", () => {
  const f = (k, x) => sel(alertFor(ev(k, x), "hunter", tags, "Ben"));
  assert.deepEqual(f("tag_done"), ["Tag at C! 15 s to scrub", "bad", "inspection", 3]);
  assert.deepEqual(f("scrub_started"), ["Scrubbing C", "info", null, 1]);
  assert.deepEqual(f("scrub_cancelled"), ["Scrub at C stopped!", "bad", "ping", 2]);
  assert.deepEqual(f("tag_scrubbed"), ["C scrubbed!", "good", "ok", 2]);
  assert.deepEqual(f("tag_dried"), ["C dried: 1 of 2", "bad", "alight", 3]);
});

test("scrub_started by me gives a hunter no alert", () => {
  assert.equal(alertFor(ev("scrub_started", { by: "Ben" }), "hunter", tags, "Ben"), null);
  assert.notEqual(alertFor(ev("scrub_started", { by: "Ann" }), "hunter", tags, "Ben"), null);
});

test("tag_dried reaching to_win plays escape for a Dodger", () => {
  const a = alertFor(ev("tag_dried", { dried: 2 }), "dodger", tags, "Ben");
  assert.equal(a.sound, "escape");
  assert.equal(a.text, "C dried! 2 of 2");
});

test("W is the rounded wet time", () => {
  const a = alertFor(ev("tag_done"), "hunter", { wet_s: 14.6 }, "Ben");
  assert.equal(a.text, "Tag at C! 15 s to scrub");
});

test("unknown kinds and missing events give null", () => {
  assert.equal(alertFor(ev("hello"), "dodger", tags, "Ben"), null);
  assert.equal(alertFor(ev("caught"), "hunter", tags, "Ben"), null);
  assert.equal(alertFor(null, "dodger", tags, "Ben"), null);
});

const a = (priority, text = String(priority)) => ({ text, priority });

test("pickAlert: first shows, higher or equal replaces, lower queues", () => {
  let r = pickAlert(null, [], a(1));
  assert.equal(r.current.priority, 1);
  r = pickAlert(r.current, r.queue, a(3));
  assert.equal(r.current.priority, 3);
  assert.deepEqual(r.queue, []);
  r = pickAlert(r.current, r.queue, a(3, "same"));
  assert.equal(r.current.text, "same");
  r = pickAlert(r.current, r.queue, a(2));
  assert.equal(r.current.text, "same");
  assert.deepEqual(r.queue.map((x) => x.priority), [2]);
});

test("pickAlert: the queue caps at 3 and inputs are not mutated", () => {
  const cur = a(3);
  let queue = [];
  for (let i = 0; i < 5; i++) {
    const before = queue;
    ({ queue } = pickAlert(cur, queue, a(1, `q${i}`)));
    assert.notEqual(queue, before);
  }
  assert.deepEqual(queue.map((x) => x.text), ["q2", "q3", "q4"]);
  assert.equal(pickAlert(cur, queue, null).current, cur);
});

test("nextAlert takes the highest priority, oldest first", () => {
  const q = [a(1, "x"), a(2, "y"), a(2, "z")];
  const r = nextAlert(q);
  assert.equal(r.current.text, "y");
  assert.deepEqual(r.queue.map((x) => x.text), ["x", "z"]);
  assert.deepEqual(nextAlert([]), { current: null, queue: [] });
});
