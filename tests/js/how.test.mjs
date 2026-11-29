// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { HOW_CARDS, defaultHowTab } from "../../src/fare_dodger/live/static/how-core.js";

test("each side has exactly 3 cards with art, title and text", () => {
  assert.deepEqual(Object.keys(HOW_CARDS).sort(), ["dodger", "hunter"]);
  for (const side of Object.values(HOW_CARDS)) {
    assert.ok(side.tab);
    assert.equal(side.cards.length, 3);
    for (const c of side.cards) {
      assert.ok(c.title && c.text && c.art?.kind && c.art?.glyph);
    }
  }
});

test("the default tab follows the next role", () => {
  assert.equal(defaultHowTab("hunter"), "hunter");
  assert.equal(defaultHowTab("dodger"), "dodger");
  assert.equal(defaultHowTab(null), "dodger");
});
