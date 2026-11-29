// Run with: node --test tests/js/
// UI text and comments in the static files have no en or em dashes.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";

const dir = new URL("../../src/fare_dodger/live/static/", import.meta.url);

test("static js, html and css files have no en or em dashes", () => {
  const files = readdirSync(dir).filter((f) => /\.(js|html|css)$/.test(f));
  assert.ok(files.length > 5);
  const bad = [];
  for (const f of files) {
    readFileSync(new URL(f, dir), "utf8").split("\n").forEach((line, i) => {
      if (/[–—]/.test(line)) bad.push(`${f}:${i + 1}`);
    });
  }
  assert.deepEqual(bad, []);
});
