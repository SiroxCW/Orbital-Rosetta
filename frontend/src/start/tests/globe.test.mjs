import assert from "node:assert/strict";
import { after, test } from "node:test";
import { constants, eciToEcf, gstime, propagate, twoline2satrec } from "satellite.js";
import { createServer } from "vite";

import example from "../../../../contracts/examples/api/satellites.json" with { type: "json" };

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { positions } = await vite.ssrLoadModule("/src/start/positions.ts");
const { SatelliteDots } = await vite.ssrLoadModule("/src/start/Globe.tsx");
const { satellites } = example;
const { norad, tle } = satellites.find((item) => item.tle);
const epoch = new Date(tle.epoch_utc);

test("markers follow the TLE over time and omit missing orbit records", () => {
  const dots = positions(satellites, epoch);
  assert.deepEqual(dots.map((dot) => dot.norad), [norad]);
  assert.deepEqual(positions(satellites.filter((item) => !item.tle), epoch), []);
  const later = positions(satellites, new Date(epoch.getTime() + 60_000));
  assert.notDeepEqual(later[0].point, dots[0].point);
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
