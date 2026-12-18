import assert from "node:assert/strict";
import { after, test } from "node:test";
import { createServer } from "vite";

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { confidenceRank, lightEffect, liveRows, recordsOf, replayDefault, splitByLight, sunlightColumns } =
  await vite.ssrLoadModule("/src/detail/sunlight.ts");

/** A decoded table from rows of [record_type, record_utc, rx_illum, solar, temp, duplicate, time_quality]. */
function table(rows) {
  const column = (index) => rows.map((row) => row[index]);
  return {
    row_count: rows.length,
    columns: {
      record_type: column(0),
      frame_type: rows.map(() => "frame"),
      record_utc: column(1),
      rx_illum: column(2),
      solar_mv: column(3),
      temp_c: column(4),
      duplicate: rows.map((row) => row[5] ?? 0),
      time_quality: rows.map((row) => row[6] ?? "ok"),
    },
  };
}

const field = (name, confidence, column, independent = "yes") => ({
  column,
  label: name,
  field: { name, confidence, columns: [column], unit: "", record: "", offset: 0, type: "", formula: "", evidence: "", independent },
});

// Six records in sunlight with a solar value, six in shadow without one.
// The temperature is the same in both. One stored record and one of another kind.
const rows = [
  ...Array.from({ length: 6 }, (_, index) => ["HK", null, "sunlit", 14000 + index, 5 + (index % 2)]),
  ...Array.from({ length: 6 }, (_, index) => ["HK", null, "eclipse", null, 5 + (index % 2)]),
  ["HK", "2026-12-10 06:00:00", "sunlit", 14500, 5],
  ["S6", null, "eclipse", null, null],
];

test("only live records with a checked time are compared, each transmission once", () => {
  const live = liveRows(table([...rows, ["HK", null, "sunlit", 1, 1, 1], ["HK", null, "sunlit", 1, 1, 0, "bad"]]));
  assert.deepEqual(live.rows, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13]);
});

test("a record of the same kind without a value is counted as empty", () => {
  const data = table(rows);
  const split = splitByLight(recordsOf(data, "solar_mv", liveRows(data)));
  assert.equal(split.sunlit.length, 6);
  // The record of another kind (S6) never carries the value and is not counted.
  assert.deepEqual(split.empty, { sunlit: 0, eclipse: 6 });
});

test("a value that is only there in sunlight changes fully with the light", () => {
  const data = table(rows);
  const live = liveRows(data);
  assert.equal(lightEffect(splitByLight(recordsOf(data, "solar_mv", live))), 1);
  assert.equal(lightEffect(splitByLight(recordsOf(data, "temp_c", live))), 0);
});

test("lower in sunlight counts as much as higher", () => {
  const split = { sunlit: [0, 0, 0, 0, 0], eclipse: [255, 255, 255, 255, 255], penumbra: 0, empty: { sunlit: 0, eclipse: 0 } };
  assert.equal(lightEffect(split), 1);
});

test("too few records give no comparison", () => {
  const split = { sunlit: [1, 2, 3, 4], eclipse: [9, 9, 9, 9, 9], penumbra: 0, empty: { sunlit: 0, eclipse: 0 } };
  assert.equal(lightEffect(split), null);
});

test("the best supported value that changes comes first", () => {
  const data = table(rows.map((row) => [...row.slice(0, 5), row[5], row[6]]));
  data.columns.sun_raw = data.columns.solar_mv;
  const columns = [field("temperature", "high", "temp_c"), field("sun sensor", "medium (unit unknown)", "sun_raw"), field("solar voltage", "high (sunlight)", "solar_mv")];
  const found = sunlightColumns(columns, data, liveRows(data));
  assert.deepEqual(found.map(({ info }) => info.column), ["solar_mv", "sun_raw"]);
  // With the same confidence, independent evidence comes before evidence that was used to fit the field.
  data.columns.solar_status = data.columns.solar_mv;
  const fitted = [field("solar voltage", "high", "solar_mv", "partly"), field("solar status", "high", "solar_status")];
  assert.deepEqual(sunlightColumns(fitted, data, liveRows(data)).map(({ info }) => info.column), ["solar_status", "solar_mv"]);
  assert.deepEqual(["none", "low", "medium (x)", "high", "odd"].map(confidenceRank), [0, 1, 2, 3, 0]);
});

test("replay favours the strongest physical change over flags and confidence", () => {
  const data = table(rows);
  data.columns.status = data.columns.solar_mv;
  const flag = field("status", "high", "status");
  const temp = field("temperature", "high", "temp_c");
  temp.field.unit = "degC";
  const solar = field("solar voltage", "medium", "solar_mv");
  solar.field.unit = "mV";
  const live = liveRows(data);
  assert.equal(replayDefault([flag, temp, solar], data, live), "solar_mv");
  assert.equal(replayDefault([flag, temp], data, live), "temp_c");
  assert.equal(replayDefault([flag], data, live), "status");
  assert.equal(replayDefault([], data, live), null);
  const sparse = table(rows.slice(0, 3));
  assert.equal(replayDefault([flag, solar], sparse, liveRows(sparse)), "solar_mv");
});
