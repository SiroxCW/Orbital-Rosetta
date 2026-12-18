import assert from "node:assert/strict";
import { after, test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { createServer } from "vite";

import example from "../../../../contracts/examples/api/satellites.json" with { type: "json" };
import failure from "../../../../contracts/examples/api/error.json" with { type: "json" };
import running from "../../../../contracts/examples/results/99999/status.json" with { type: "json" };

// Render the real page and shared components offline, replacing only hook responses
// and recording the primary action passed to the shared button.
const vite = await createServer({
  server: { middlewareMode: true, ws: false, watch: null },
  plugins: [{
    name: "start-page-fixtures",
    enforce: "pre",
    resolveId(id, importer) {
      if (!importer?.endsWith("/start/StartPage.tsx")) return;
      if (id === "../shared/hooks" || id === "../shared/Button") return "\0fixtures";
    },
    load(id) {
      if (id !== "\0fixtures") return;
      return `
        import { createElement } from "react";
        import { Button as SharedButton } from "/src/shared/Button.tsx";
        export { ButtonLink } from "/src/shared/Button.tsx";
        export const fixture = {};
        export const useSatellites = () => fixture.shortlist;
        export const useStatus = (norad) => {
          fixture.selected = norad;
          return fixture.status;
        };
        export function Button(props) {
          if (props.variant === "primary" && !props.disabled) fixture.start = props.onClick;
          return createElement(SharedButton, props);
        }
      `;
    },
  }],
});
after(() => vite.close());
const { StartPage, matchingSatellites } = await vite.ssrLoadModule("/src/start/StartPage.tsx");
const { fixture } = await vite.ssrLoadModule("\0fixtures");
const [decoded, unchecked] = example.satellites;

function page({ list = example, error = null, status = null, statusError = null } = {}) {
  fixture.selected = null;
  fixture.start = null;
  fixture.calls = [];
  fixture.shortlist = { list, error, reload: () => fixture.calls.push("reload") };
  fixture.status = { status, error: statusError, decode: () => fixture.calls.push("decode") };
  return renderToStaticMarkup(createElement(MemoryRouter, null, createElement(StartPage)));
}

test("header and counters credit SatNOGS and count only decoded shortlist rows", () => {
  const html = page();
  for (const value of ["1,764", "210", "SatNOGS", "15 December 2026", ">1</p>", "Decoded by Orbital Rosetta"]) {
    assert.ok(html.includes(value));
  }
  assert.match(html, /<h1[^>]*>Example-Sat<\/h1>/);
  assert.match(html, /Next satellite/);
  assert.match(html, /aria-pressed="true"/);
  assert.match(html, /aria-pressed="false"/);
  assert.doesNotMatch(html, /neutral-\d+|bg-white/);
  assert.equal(fixture.selected, decoded.norad);
});

test("the directory links to measurements and offers only the orbit forecast", () => {
  const html = page();
  assert.ok(html.includes(`href="/satellite/${decoded.norad}#data"`));
  assert.doesNotMatch(html, /3D satellite|>Orbit forecast<\/button>/);
  assert.match(html, /Loading globe|Play forecast|No current positions/);
  assert.doesNotMatch(page({ list: { ...example, satellites: [unchecked] } }), /Loading globe|Play forecast/);
});

test("shortlist search handles names, NORAD IDs and no matches without changing the list", () => {
  const rows = example.satellites;
  assert.deepEqual(matchingSatellites(rows, `  ${decoded.name.toUpperCase()}  `), [decoded, unchecked]);
  assert.deepEqual(matchingSatellites(rows, unchecked.name.toLowerCase()), [unchecked]);
  assert.deepEqual(matchingSatellites(rows, `NORAD ${unchecked.norad}`), [unchecked]);
  assert.deepEqual(matchingSatellites(rows, "not-in-the-list"), []);
  assert.deepEqual(matchingSatellites(rows, " "), [decoded, unchecked]);
  assert.match(page(), /Find a satellite by name or NORAD ID/);
  assert.doesNotMatch(page({ list: { ...example, satellites: [unchecked] } }), /type="search"/);
});

test("decoded card links to detail and shows formatted result provenance", () => {
  const view = page();
  assert.ok(view.includes(decoded.name));
  assert.ok(view.includes(`>${decoded.message_count}</dd>`));
  assert.ok(view.includes(`href="/satellite/${decoded.norad}"`));
  assert.ok(view.includes(decoded.result.source));
  assert.ok(view.includes(decoded.result.generated.slice(0, 16).replace("T", " ") + " UTC"));
  assert.match(view, />View details →</);
  assert.ok(view.includes(`aria-label="Details for ${decoded.name}"`));
  assert.ok(!view.includes(`aria-label="Details for ${unchecked.name}"`));
});

test("a result made by hand is marked as a manual test and not counted as decoded by the app", () => {
  const manual = { ...decoded, result: { ...decoded.result, source: "reference", generated: "2026-12-16T09:00:00Z" } };
  const html = page({ list: { ...example, satellites: [manual, unchecked] } });
  assert.ok(html.includes("Manual test from 16 December 2026"));
  assert.ok(html.includes("not by a run of this app"));
  assert.match(html, />0<\/p>/);
  assert.match(html, />View details →</);
  assert.doesNotMatch(page(), /Manual test/);
});

test("a manual test stays on view under a run that failed, with the run's own state", () => {
  const result = { ...decoded.result, source: "reference", generated: "2026-12-16T09:00:00Z" };
  const list = { ...example, satellites: [{ ...decoded, state: "failed", result }, unchecked] };
  const html = page({ list, status: { ...running, state: "failed" } });
  for (const part of [">Try again<", ">View details →<", "Manual test from 16 December 2026", running.message]) {
    assert.ok(html.includes(part), part);
  }
  // The label "Manual test" belongs next to "Decoded" only. Here the state is the run's.
  assert.doesNotMatch(html, /Manual test<\/span>/);
  assert.match(html, />0<\/p>/);
});

test("nothing to decode reads as a result and leads to the messages", () => {
  const html = page({ status: { ...running, state: "not_decodable" } });
  assert.ok(html.includes("Nothing to decode"));
  assert.ok(html.includes(running.message));
  assert.match(html, />View messages</);
  assert.ok(html.includes(`href="/satellite/${decoded.norad}"`));
  assert.doesNotMatch(html, /Not decodable|role="alert"/);
});

test("loading, unavailable and empty shortlists never select an example satellite", () => {
  assert.match(page({ list: null }), /Loading shortlist/);
  assert.equal(fixture.selected, null);
  const unavailable = page({ list: null, error: failure.error });
  assert.match(unavailable, /role="alert"/);
  assert.ok(unavailable.includes(failure.error));
  assert.equal(fixture.selected, null);
  const empty = page({ list: { ...example, satellites: [] } });
  assert.match(empty, /No satellites are on the shortlist/);
  assert.match(empty, />0<\/p>/);
  assert.equal(fixture.selected, null);
  assert.doesNotMatch(empty, /View details|>Decode<|Example-Sat/);
});

test("missing orbits and message counts stay unknown", () => {
  const html = page({ list: { ...example, satellites: [unchecked] } });
  assert.match(html, /No orbit records/);
  assert.match(html, />unknown<\/dd>/);
  assert.equal(fixture.selected, unchecked.norad);
});

test("decode and retry invoke the status hook and immediately reload the list", () => {
  for (const state of ["not_checked", "ready", "failed"]) {
    const html = page({ status: { ...running, state } });
    assert.ok(html.includes(state === "failed" ? ">Try again<" : ">Decode<"));
    assert.doesNotMatch(html, /View details/);
    if (state === "failed") assert.ok(html.includes(running.message));
    fixture.start();
    assert.deepEqual(fixture.calls, ["decode", "reload"]);
  }
});

test("running shows the shared progress step or stage until step one arrives", () => {
  const html = page({ status: running });
  assert.ok(html.includes(`Step ${running.step} of 6: ${running.step_name}`));
  assert.ok(html.includes(running.message));
  for (const stage of ["download", "orbit", "pipeline"]) {
    const view = page({ status: { ...running, stage, step: null, step_name: null } });
    assert.ok(view.includes(stage[0].toUpperCase() + stage.slice(1)));
    assert.ok(view.includes(running.message));
    assert.doesNotMatch(view, /Step null|>Decode<|View details|Try again/);
  }
});

test("non-decodable satellites explain why, and hook errors preserve the last response", () => {
  const html = page({ status: { ...running, state: "not_decodable" }, statusError: failure.error });
  assert.ok(html.includes(running.message));
  assert.ok(html.includes(failure.error));
  assert.match(html, /role="alert"/);
  assert.doesNotMatch(html, />Decode<|View details|Try again/);
});
