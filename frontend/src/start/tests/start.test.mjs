import assert from "node:assert/strict";
import { after, test } from "node:test";
import { setImmediate } from "node:timers/promises";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { createServer } from "vite";

import example from "../../../../contracts/examples/api/satellites.json" with { type: "json" };
import failure from "../../../../contracts/examples/api/error.json" with { type: "json" };
import running from "../../../../contracts/examples/results/99999/status.json" with { type: "json" };

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { loadShortlist, track } = await vite.ssrLoadModule("/src/start/satellites.ts");
const { Counters, SatelliteCard } = await vite.ssrLoadModule("/src/start/StartPage.tsx");
const [decoded, unchecked] = example.satellites;

function card(entry) {
  return renderToStaticMarkup(createElement(MemoryRouter, null, createElement(SatelliteCard, { entry })));
}

test("top counters credit SatNOGS and count only decoded rows", () => {
  const render = (entries) => renderToStaticMarkup(createElement(Counters, { entries }));
  const html = render(example.satellites);
  for (const value of ["1,764", "210", "SatNOGS", "15 December 2026", ">1</dd>"]) {
    assert.ok(html.includes(value));
  }
  assert.match(render([unchecked]), />0<\/dd>/);
});

test("card actions, progress and provenance follow all six states", () => {
  const view = card(decoded);
  assert.ok(view.includes(decoded.name));
  assert.ok(view.includes(`>${decoded.message_count}</dd>`));
  assert.ok(view.includes(`href="/satellite/${decoded.norad}"`));
  assert.ok(view.includes(decoded.result.source));
  assert.ok(view.includes(decoded.result.generated));
  assert.match(view, />View data</);
  assert.match(card(unchecked), />Unknown</);
  for (const state of ["not_checked", "ready", "failed", "running", "not_decodable"]) {
    const html = card({ ...unchecked, state, status: running });
    if (state === "running" || state === "not_decodable") assert.doesNotMatch(html, /<button|<a /);
    else assert.ok(html.includes(state === "failed" ? ">Try again<" : ">Decode<"));
    if (state === "running") assert.ok(html.includes(running.step_name));
    if (["running", "failed", "not_decodable"].includes(state)) assert.ok(html.includes(running.message));
  }
});

test("a result made by hand is labelled and not counted as decoded by the app", () => {
  const manual = { ...decoded, result: { ...decoded.result, source: "reference", generated: "2026-12-16T09:00:00Z" } };
  assert.match(renderToStaticMarkup(createElement(Counters, { entries: [manual] })), />0<\/dd>/);
  const view = card(manual);
  assert.ok(view.includes("Manual test from 16 December 2026"));
  assert.ok(view.includes("not by a run of this app"));
  assert.ok(!view.includes("Decoded by the pipeline"));
  assert.match(view, />View data</);
});

test("shortlist uses the API first and identifies the contract fallback", async (t) => {
  const { signal } = new AbortController();
  const fetch = t.mock.method(globalThis, "fetch", () => Response.json(example));
  assert.deepEqual(await loadShortlist(signal), { satellites: example.satellites, illustrative: false });
  assert.equal(fetch.mock.calls[0].arguments[0], "/api/satellites");
  fetch.mock.mockImplementation(() => Response.json({ ...example, satellites: [] }));
  assert.deepEqual(await loadShortlist(signal), { satellites: example.satellites, illustrative: true });
  fetch.mock.mockImplementation(() => Promise.reject(new Error("Offline")));
  assert.equal((await loadShortlist(signal)).illustrative, true);
});

test("decode polls every two seconds until decoded, then refreshes result details", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval"] });
  const calls = [];
  t.mock.method(globalThis, "fetch", (path, { method }) => {
    calls.push(`${method} ${path}`);
    if (method === "POST") return Response.json(running, { status: 202 });
    if (path === "/api/satellites") return Response.json(example);
    return Response.json(calls.length === 2 ? running : { ...running, state: decoded.state });
  });
  const row = { ...decoded, state: unchecked.state, result: null };
  await track(row, true, new AbortController().signal, (change) => Object.assign(row, change));
  assert.equal(row.status.step_name, running.step_name);
  t.mock.timers.tick(1999);
  assert.equal(calls.length, 1);
  t.mock.timers.tick(1);
  await setImmediate();
  assert.equal(calls.length, 2);
  t.mock.timers.tick(2000);
  await setImmediate();
  t.mock.timers.tick(4000);
  assert.equal(row.state, decoded.state);
  assert.deepEqual(row.result, decoded.result);
  assert.deepEqual(calls, [
    `POST /api/satellites/${row.norad}/decode`,
    `GET /api/satellites/${row.norad}/status`,
    `GET /api/satellites/${row.norad}/status`,
    "GET /api/satellites",
  ]);
});

test("a rejected decode exposes the API error and releases the button", async (t) => {
  t.mock.method(globalThis, "fetch", () => Response.json(failure, { status: 404 }));
  const row = { ...unchecked };
  await track(row, true, new AbortController().signal, (change) => Object.assign(row, change));
  assert.equal(row.error, failure.error);
  assert.equal(row.pending, false);
  assert.equal(row.state, unchecked.state);
});
