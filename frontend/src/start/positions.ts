import { constants, eciToGeodetic, gstime, propagate, twoline2satrec } from "satellite.js";

import type { Satellite } from "../shared/api";

export function positions(satellites: Satellite[], time: Date) {
  const siderealTime = gstime(time);
  return satellites.flatMap(({ norad, tle }) => {
    if (!tle) return [];
    const record = twoline2satrec(tle.line1, tle.line2);
    const orbit = propagate(record, time);
    if (!orbit || record.error) return [];

    const { latitude, longitude, height } = eciToGeodetic(orbit.position, siderealTime);
    if (![latitude, longitude, height].every(Number.isFinite) || height < 0) return [];

    // Three's sphere has north along +Y, Greenwich at +X and 90° east at -Z.
    const radius = 1 + height / constants.earthRadius;
    const parallel = radius * Math.cos(latitude);
    const point: [number, number, number] = [
      parallel * Math.cos(longitude),
      radius * Math.sin(latitude),
      -parallel * Math.sin(longitude),
    ];
    return [{ norad, point, latitude, longitude, height }];
  });
}
