import assert from "node:assert/strict";
import { after, test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Vector3 } from "three";
import { constants, eciToEcf, gstime, propagate, twoline2satrec } from "satellite.js";
import { createServer } from "vite";

import example from "../../../../contracts/examples/api/satellites.json" with { type: "json" };

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { positions, forecast, forecastTime } = await vite.ssrLoadModule("/src/start/positions.ts");
const { SatelliteDots, dragTurn, facesCamera } = await vite.ssrLoadModule("/src/shared/EarthScene.tsx");
const { default: Globe } = await vite.ssrLoadModule("/src/start/Globe.tsx");
const { satellites } = example;
const { norad, tle } = satellites.find((item) => item.tle);
const epoch = new Date(tle.epoch_utc);

test("the forecast matches the moving marker throughout the half-hour preview", () => {
  const path = forecast(tle, epoch);
  assert.equal(path.length, 61);
  for (const index of [0, 1, 30, 60]) {
    const time = new Date(epoch.getTime() + 30_000 * index);
    assert.deepEqual(path[index], positions(satellites, time)[0].point);
  }
  assert.deepEqual(forecast(null, epoch), []);
});

test("scrubbing stays inside the forecast and leaves the start time unchanged", () => {
  const start = epoch.getTime();
  assert.equal(forecastTime(epoch, -1).getTime(), start);
  assert.equal(forecastTime(epoch, 0.25).getTime(), start + 15_000);
  assert.equal(forecastTime(epoch, 31).getTime(), start + 30 * 60_000);
  assert.equal(epoch.getTime(), start);
});

test("markers follow the TLE over time and omit missing orbit records", () => {
  const dots = positions(satellites, epoch);
  assert.deepEqual(dots.map((dot) => dot.norad), [norad]);
  assert.deepEqual(positions(satellites.filter((item) => !item.tle), epoch), []);
  const later = positions(satellites, new Date(epoch.getTime() + 60_000));
  assert.notDeepEqual(later[0].point, dots[0].point);
});

test("the globe shows a shared empty state instead of a canvas without positions", () => {
  const missing = satellites.filter((item) => !item.tle);
  const html = renderToStaticMarkup(createElement(Globe, { satellites: missing, selected: missing[0].norad }));
  assert.match(html, /No data/);
  assert.match(html, /No current positions/);
  assert.doesNotMatch(html, /<canvas/);
});

test("the textured sphere matches Earth-fixed longitude, north and orbital altitude", () => {
  const [{ point, height }] = positions(satellites, epoch);
  const orbit = propagate(twoline2satrec(tle.line1, tle.line2), epoch);
  const { x, y, z } = eciToEcf(orbit.position, gstime(epoch));
  const [greenwich, north, west] = point.map((coord) => coord * constants.earthRadius);
  // A sphere and Earth's reference ellipsoid differ by up to ~22 km in radius.
  assert.ok(Math.hypot(greenwich - x, north - z, west + y) < 45);
  assert.ok(Math.abs(Math.hypot(...point) - 1 - height / constants.earthRadius) < 1e-12);
});

test("the globe follows horizontal and vertical drags in screen space even after a polar turn", () => {
  const polar = dragTurn(0, 157, 100);
  const point = new Vector3(0, 0, 1).applyQuaternion(polar);
  for (const [dx, dy] of [[20, 0], [0, 20], [-20, -20]]) {
    const camera = polar.clone().multiply(dragTurn(dx, dy, 100));
    const screen = point.clone().applyQuaternion(camera.invert());
    assert.ok(Math.abs(screen.x * 100 - dx) < 1);
    assert.ok(Math.abs(screen.y * 100 + dy) < 1);
  }
});

test("ground markers disappear behind the horizon rather than showing through Earth", () => {
  const camera = new Vector3(0, 0, 3.6);
  assert.equal(facesCamera(new Vector3(0, 0, 1), camera), true);
  assert.equal(facesCamera(new Vector3(1, 0, 0), camera), false);
  assert.equal(facesCamera(new Vector3(0, 0, -1), camera), false);
});

test("a click selects the propagated satellite, a drag does not", () => {
  const dots = positions(satellites, epoch);
  const clicks = [];
  const markers = SatelliteDots({
    dots,
    selected: satellites.find((item) => !item.tle).norad,
    select: (id) => clicks.push(id),
    maps: {},
  });
  assert.equal(markers.length, 1);
  assert.deepEqual(markers[0].props.position, dots[0].point);
  for (const delta of [20, 0]) markers[0].props.onClick({ delta, stopPropagation() {} });
  assert.deepEqual(clicks, [norad]);
});
