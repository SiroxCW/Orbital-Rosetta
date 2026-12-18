import { constants, eciToGeodetic, gstime, propagate, twoline2satrec } from "satellite.js";

import type { Satellite, Tle } from "../shared/api";

export const FORECAST_MINUTES = 30;
const MINUTE = 60_000;

function positionAt(record: ReturnType<typeof twoline2satrec>, time: Date) {
  const orbit = propagate(record, time);
  if (!orbit || record.error) return null;

  const { latitude, longitude, height } = eciToGeodetic(orbit.position, gstime(time));
  if (![latitude, longitude, height].every(Number.isFinite) || height < 0) return null;

  // Three's sphere has north along +Y, Greenwich at +X and 90° east at -Z.
  const radius = 1 + height / constants.earthRadius;
  const parallel = radius * Math.cos(latitude);
  const point: [number, number, number] = [
    parallel * Math.cos(longitude),
    radius * Math.sin(latitude),
    -parallel * Math.sin(longitude),
  ];
  return { point, latitude, longitude, height };
}

export function positions(satellites: Satellite[], time: Date) {
  return satellites.flatMap(({ norad, tle }) => {
    if (!tle) return [];
    const position = positionAt(twoline2satrec(tle.line1, tle.line2), time);
    return position ? [{ norad, ...position }] : [];
  });
}

/** A short Earth-fixed prediction, never a reconstruction of historical messages. */
export function forecast(tle: Tle | null, start: Date) {
  if (!tle) return [];
  const record = twoline2satrec(tle.line1, tle.line2);
  const points: [number, number, number][] = [];
  for (let step = 0; step <= FORECAST_MINUTES * 2; step++) {
    const position = positionAt(record, new Date(start.getTime() + step * MINUTE / 2));
    // Don't draw a chord across missing or invalid samples.
    if (!position) break;
    points.push(position.point);
  }
  return points;
}

export function forecastTime(start: Date, minutes: number) {
  return new Date(start.getTime() + Math.min(FORECAST_MINUTES, Math.max(0, minutes)) * MINUTE);
}
