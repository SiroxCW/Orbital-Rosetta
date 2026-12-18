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

test("inspect the duplicate without counting it twice or borrowing data for a text beacon", () => {
  const csv = new URL("../../../../contracts/examples/results/99999/decoded.csv", import.meta.url);
  const [header, ...rows] = readFileSync(csv, "utf8").trim().split(/\r?\n/).map((line) => line.split(","));
  const columns = Object.fromEntries(header.map((key, i) => [key,
    rows.map((r) => r[i] === "" ? null : Number.isNaN(+r[i]) ? r[i] : +r[i]),
  ]));
  const table = { row_count: rows.length, columns };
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
  assert.doesNotMatch(sparse, /#fields|#values|#report|#decoder/);
  const view = render({ decoded: true, report: true }, false);
  assert.match(view, /href="#fields"/);
  assert.match(view, /href="#values"/);
  assert.match(view, /href="#report"/);
  assert.doesNotMatch(view, /#orbit|#decoder/);
});
