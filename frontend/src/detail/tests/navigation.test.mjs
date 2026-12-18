import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

import list from "../../../../contracts/examples/api/satellites.json" with { type: "json" };
import fields from "../../../../contracts/examples/results/99999/fields.json" with { type: "json" };

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { filterFields, FieldTable } = await vite.ssrLoadModule("/src/detail/FieldTable.tsx");
const { DetailNavigation } = await vite.ssrLoadModule("/src/detail/DetailPage.tsx");
const { groundPoint, replayMotion } = await vite.ssrLoadModule("/src/detail/OrbitReplay.tsx");
const { indexMessages, messageValue } = await vite.ssrLoadModule("/src/detail/ReplayPlot.tsx");
const { liveRows } = await vite.ssrLoadModule("/src/detail/sunlight.ts");
const { matchingColumns, sampleWindow, Timeline } = await vite.ssrLoadModule("/src/detail/Timeline.tsx");
const { valueColumns } = await vite.ssrLoadModule("/src/detail/records.ts");
const { Received, byteBits } = await vite.ssrLoadModule("/src/detail/DecodeReveal.tsx");

test("bit explorer keeps the radio header and represents each received byte MSB first", () => {
  const file = new URL("../../../../contracts/examples/data/99999/frames.csv", import.meta.url);
  const [received, hex, observation_id, observer] = readFileSync(file, "utf8").split(/\r?\n/)[0].split("|");
  const html = renderToStaticMarkup(createElement(Received, { frame: { row: 0, received, hex, observation_id, observer } }));
  assert.equal((html.match(/aria-label="Byte /g) ?? []).length, hex.length / 2);
  assert.equal((html.match(/aria-label="Bit /g) ?? []).length, 8);
  assert.match(html, /10001010/);
  assert.match(html, /Byte 16: 09/);
  for (let n = 0; n < 256; n++) assert.equal(byteBits(n).join(""), n.toString(2).padStart(8, "0"));
});

test("the replay uses a surface point with north up and east towards negative Z", () => {
  assert.equal(groundPoint([0, 0])[0], 1);
  assert.equal(groundPoint([90, 0])[2], -1);
  assert.equal(groundPoint([0, 90])[1], 1);
  assert.ok(Math.abs(Math.hypot(...groundPoint([-122, 48])) - 1) < 1e-12);
});

test("globe motion crosses the date line but never fills gaps between passes", () => {
  const track = { time: [0, 48000, 48000, 600000], position: [[179, 0], [-179, 0], [-179, 0], [0, 0]] };
  const motion = replayMotion(track, 0, 1, 125);
  assert.equal(motion.duration, 125);
  assert.ok(motion.next[0] < -0.99);
  assert.equal(replayMotion(track, 1, 2, 125), undefined);
  assert.equal(replayMotion(track, 2, 3, 125), undefined);
});

function decodedTable() {
  const csv = new URL("../../../../contracts/examples/results/99999/decoded.csv", import.meta.url);
  const [header, ...rows] = readFileSync(csv, "utf8").trim().split(/\r?\n/).map((line) => line.split(","));
  const columns = Object.fromEntries(header.map((key, i) => [key,
    rows.map((r) => r[i] === "" ? null : Number.isNaN(+r[i]) ? r[i] : +r[i]),
  ]));
  return { row_count: rows.length, columns };
}

test("measurements start together and support combined unit, column, light and time filters", () => {
  const table = decodedTable();
  const columns = valueColumns(fields.fields, table);
  const html = renderToStaticMarkup(createElement(Timeline, { table, fields: fields.fields }));
  for (const column of columns) assert.ok(html.includes(column.column));
  assert.ok(html.includes("7412") && html.includes("3705"));
  assert.deepEqual(matchingColumns(columns, " MV ", ["batt_mv"]).map(c => c.column), ["cell1_mv", "cell2_mv"]);
  assert.deepEqual(matchingColumns(columns, "temp_c", []).map(c => c.column), ["temp_c"]);
  assert.deepEqual(sampleWindow(table, null, "all").rows, [0, 1, 2, 3, 4, 5]);
  assert.deepEqual(sampleWindow(table, null, "sunlit").rows, [0, 1, 2]);
  assert.deepEqual(sampleWindow(table, 1, "eclipse").rows, [4, 5]);
  assert.deepEqual(sampleWindow(table, 1, "sunlit").rows, []);
});

test("inspect the duplicate without counting it twice or borrowing data for a text beacon", () => {
  const table = decodedTable();
  const messages = indexMessages(table);
  assert.equal(messageValue(table, messages.get(2), "batt_mv"), 7420);
  assert.ok(!liveRows(table).rows.includes(2));
  assert.equal(messageValue(table, messages.get(3), "batt_mv"), null);
  assert.equal(messageValue(table, [0, 1], "batt_mv"), null);
  assert.ok(!messages.has(6));
});

test("field search finds evidence, column names and units without dropping unknowns by default", () => {
  const rows = fields.fields;
  assert.deepEqual(filterFields(rows, " "), rows);
  assert.deepEqual(filterFields(rows, " BATT_MV "), [rows[1]]);
  assert.ok(filterFields(rows, "mV").includes(rows[1]));
  assert.ok(filterFields(rows, "no link").includes(rows[0]));
  assert.deepEqual(filterFields(rows, "not-a-field"), []);
  const view = renderToStaticMarkup(createElement(FieldTable, { fields: rows }));
  assert.ok(view.includes(rows[0].evidence));
  assert.match(view, /Independent evidence/);
});

test("navigation only offers sections present for the result", () => {
  const satellite = list.satellites[0];
  const render = (has, nothing) => renderToStaticMarkup(createElement(DetailNavigation, {
    detail: { satellite, fields: nothing ? null : fields, has },
    hasOrbit: has.orbit, hasValues: has.decoded,
  }));
  assert.equal(render({}, true), "");
  const sparse = render({ orbit: true }, true);
  assert.match(sparse, /href="#orbit"/);
  assert.doesNotMatch(sparse, /Field definitions|Messages|Report|Decoder/);
  assert.match(sparse, /Magnetic map/);
  assert.doesNotMatch(render({ decoded: true }, false), /Messages/);
  const view = render({ decoded: true, frames: true, report: true }, false);
  assert.match(view, /Field definitions/);
  assert.match(view, /Measurements/);
  assert.match(view, /Messages/);
  assert.match(view, /Report/);
  assert.doesNotMatch(view, /#orbit|Decoder/);
});
