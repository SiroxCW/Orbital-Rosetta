import assert from "node:assert/strict";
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
const { groundPoint } = await vite.ssrLoadModule("/src/detail/OrbitReplay.tsx");
const { messageValue } = await vite.ssrLoadModule("/src/detail/ReplayPlot.tsx");

test("the replay uses a surface point with north up and east towards negative Z", () => {
  assert.equal(groundPoint([0, 0])[0], 1);
  assert.equal(groundPoint([90, 0])[2], -1);
  assert.equal(groundPoint([0, 90])[1], 1);
  assert.ok(Math.abs(Math.hypot(...groundPoint([-122, 48])) - 1) < 1e-12);
});

test("the inspector distinguishes simultaneous frames and never reuses a previous reading", () => {
  const strip = { count: 3, time: [10, 20, 20], frameRow: [1, 2, 3], value: [11, 0, 33] };
  assert.equal(messageValue(strip, 20, 2), 0);
  assert.equal(messageValue(strip, 20, 3), 33);
  assert.equal(messageValue(strip, 20, 4), null);
  assert.equal(messageValue(strip, 15, 1), null);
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
