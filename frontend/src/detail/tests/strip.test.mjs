import assert from "node:assert/strict";
import { after, test } from "node:test";
import { createServer } from "vite";

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { positionAt, readStrip, WINDOW, windowStart } = await vite.ssrLoadModule("/src/detail/strip.ts");
const { liveRows } = await vite.ssrLoadModule("/src/detail/sunlight.ts");

/** A decoded table from rows of [frame_utc, rx_illum, value]. All records are live and of one kind. */
function table(rows) {
  const column = (index) => rows.map((row) => row[index]);
  return {
    row_count: rows.length,
    columns: {
      frame_row: rows.map((_, index) => index),
      frame_utc: column(0),
      frame_type: rows.map(() => "frame"),
      record_type: rows.map(() => "HK"),
      record_utc: rows.map(() => null),
      rx_illum: column(1),
      solar_mv: column(2),
      duplicate: rows.map(() => 0),
      time_quality: rows.map(() => "ok"),
    },
  };
}

function strip(rows) {
  const data = table(rows);
  return readStrip(data, "solar_mv", liveRows(data));
}

// Written out of order on purpose: the strip is in the order of time.
const rows = [
  ["2026-12-10 06:04:00", "eclipse", null],
  ["2026-12-10 06:00:00", "sunlit", 14000],
  ["2026-12-10 06:01:00", "sunlit", 14100],
  ["2026-12-10 06:03:00", "eclipse", null],
  ["2026-12-10 06:02:00", "penumbra", 9000],
  ["2026-12-10 07:30:00", "sunlit", 14200],
  ["2026-12-10 07:31:00", "eclipse", 20],
];

test("the records are in the order of time, a record without a value included", () => {
  const made = strip(rows);
  assert.equal(made.count, 7);
  assert.deepEqual(made.value, [14000, 14100, 9000, null, null, 14200, 20]);
  assert.deepEqual(made.frameRow, [1, 2, 4, 3, 0, 5, 6]);
});

test("records in Earth's shadow that follow each other form one stretch", () => {
  // Half shadow is not shaded: only the two records in shadow, and the last one.
  assert.deepEqual(strip(rows).shadow, [
    [3, 4],
    [6, 6],
  ]);
});

test("the chosen moment points at the last record received up to then", () => {
  const made = strip(rows);
  const at = (text) => positionAt(made, Date.parse(text.replace(" ", "T") + "Z"));
  assert.equal(at("2026-12-10 05:00:00"), -1);
  assert.equal(at("2026-12-10 06:01:00"), 1);
  assert.equal(at("2026-12-10 06:50:00"), 4);
  assert.equal(at("2026-12-11 00:00:00"), 6);
});

test("a value that no record carries gives nothing to draw", () => {
  const made = strip(rows.map(([time, light]) => [time, light, null]));
  assert.equal(made.range, null);
});

test("with many records, the stretch around the chosen moment is drawn", () => {
  const many = { count: WINDOW * 3 };
  assert.equal(windowStart({ count: WINDOW }, WINDOW - 1), 0);
  assert.equal(windowStart(many, 10), 0);
  assert.equal(windowStart(many, WINDOW * 1.5), WINDOW);
  assert.equal(windowStart(many, WINDOW * 3 - 1), WINDOW * 2);
});
