import assert from "node:assert/strict";
import { after, test } from "node:test";
import { createServer } from "vite";

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { bulkRange, isWithin, meaningIsKnown, roundStep } = await vite.ssrLoadModule("/src/detail/records.ts");

test("a field has a known meaning unless its confidence is none or its name says unknown", () => {
  const known = (name, confidence) => meaningIsKnown({ name, confidence });
  assert.equal(known("battery voltage", "high (parts add up)"), true);
  assert.equal(known("temperature", "low"), true);
  assert.equal(known("status flags (meaning unknown)", "low"), false);
  assert.equal(known("cnt1: unknown", "medium"), false);
  assert.equal(known("byte 12", "none"), false);
  // The unit may be unknown while the meaning is known: that is said in the confidence, not in the name.
  assert.equal(known("solar voltage", "medium (unit unknown)"), true);
});

test("a step is rounded up to 1, 2 or 5 times a power of ten", () => {
  assert.deepEqual([0.03, 1, 1.2, 2, 3, 7, 120].map(roundStep), [0.05, 1, 2, 2, 5, 10, 200]);
});

test("with few values everything is drawn", () => {
  assert.equal(bulkRange([]), null);
  // Widened to round numbers: nothing is left out.
  assert.deepEqual(bulkRange([3, 9, 5]), [2, 10]);
  assert.deepEqual(bulkRange([7, 7, 7]), [6, 8]);
});

test("a few values far off are left out of the drawn range", () => {
  // 1,000 battery voltages between 14,000 and 16,000, and readings that cannot be real.
  const bulk = Array.from({ length: 1000 }, (_, index) => 14000 + index * 2);
  const range = bulkRange([...bulk, 0, 0, 76814]);
  assert.deepEqual(range, [14000, 16000]);
  assert.equal(isWithin(15000, range), true);
  assert.equal(isWithin(76814, range), false);
  assert.equal(isWithin(0, range), false);
});

test("a value just outside the bulk is still drawn", () => {
  // A counter that keeps rising: its newest values are the highest and must stay.
  const rising = Array.from({ length: 1000 }, (_, index) => index);
  assert.deepEqual(bulkRange(rising), [0, 1000]);
  const withOneAbove = bulkRange([...rising, 1150]);
  assert.equal(isWithin(1150, withOneAbove), true);
});

test("when nearly all values are the same, the others are drawn too", () => {
  const flat = [...new Array(500).fill(3200), 3195, 3208];
  const range = bulkRange(flat);
  assert.equal(isWithin(3195, range) && isWithin(3208, range), true);
});
