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
