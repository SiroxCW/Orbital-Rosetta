// The movement of the orbit replay: how the messages group into passes, how
// long each step takes on screen, and where the satellite is drawn between
// two messages. Plain numbers, so it is tested without a browser.

export type Vector = [number, number, number];

/** Two messages further apart than this belong to two passes. */
export const PASS_GAP_MS = 10 * 60 * 1000;
/** Within a pass the replay runs this many times faster than the satellite flew. */
export const SPEED = 30;
/** Seconds on screen for the change from one pass to the next. */
export const GAP_SECONDS = 1.2;

const EARTH_KM = 6371;
const radians = (degrees: number) => (degrees * Math.PI) / 180;

/**
 * The point above a place on a globe of radius 1. The axes are the ones of
 * a sphere in three.js whose texture starts at 180 degrees west.
 */
export function onGlobe(latitude: number, longitude: number, heightKm = 0): Vector {
  const radius = 1 + heightKm / EARTH_KM;
  const parallel = radius * Math.cos(radians(latitude));
  return [
    parallel * Math.cos(radians(longitude)),
    radius * Math.sin(radians(latitude)),
    -parallel * Math.sin(radians(longitude)),
  ];
}

/** True when the step from message `index` to the next one leads into another pass. */
export function isGap(time: number[], index: number): boolean {
  return time[index + 1] - time[index] > PASS_GAP_MS;
}

/** For each message the position of the first message of its pass. */
export function passStarts(time: number[]): number[] {
  const starts: number[] = [];
  time.forEach((_, index) => {
    starts.push(index === 0 || isGap(time, index - 1) ? index : starts[index - 1]);
  });
  return starts;
}

/** Seconds on screen for each step from one message to the next. */
export function stepSeconds(time: number[]): number[] {
  return time
    .slice(0, -1)
    .map((_, index) => (isGap(time, index) ? GAP_SECONDS : (time[index + 1] - time[index]) / 1000 / SPEED));
}

/**
 * The playhead after `seconds` of playing. The playhead counts messages; its
 * fraction is the share of the way to the next message.
 */
export function advance(steps: number[], playhead: number, seconds: number): number {
  // The first frame after Play can carry a time just before the press. The
  // replay never runs backwards: a playhead before the first message would
  // have no step to take and would end the replay at once.
  if (seconds <= 0) {
    return playhead;
  }
  let index = Math.max(0, Math.floor(playhead));
  let share = Math.max(0, playhead - index);
  let left = seconds;
  while (index < steps.length) {
    const rest = (1 - share) * steps[index];
    if (left < rest) {
      return index + share + left / steps[index];
    }
    left -= rest;
    index += 1;
    share = 0;
  }
  return steps.length;
}

/** What is drawn at a playhead. */
export interface Moment {
  /** The satellite is on the arc between these two messages. */
  from: number;
  to: number;
  /** The share of the arc that is flown, from 0 to 1. */
  share: number;
  /** 1 within a pass. Between two passes the old one fades out, then the new one fades in. */
  opacity: number;
}

export function momentAt(time: number[], playhead: number): Moment {
  const last = time.length - 1;
  const from = Math.min(last, Math.max(0, Math.floor(playhead)));
  const share = from === last ? 0 : Math.min(1, Math.max(0, playhead - from));
  if (from === last || !isGap(time, from)) {
    return { from, to: Math.min(last, from + 1), share, opacity: 1 };
  }
  // Hours can lie between two passes. The satellite is not flown across
  // them: it stays where the old pass ended, then appears where the new one
  // starts.
  const shown = share < 0.5 ? from : from + 1;
  return { from: shown, to: shown, share: 0, opacity: Math.abs(share * 2 - 1) };
}

/**
 * The point at `share` of the way from one point to another, around the
 * centre of the globe and not straight through it.
 */
export function onArc(from: Vector, to: Vector, share: number): Vector {
  const fromLength = Math.hypot(...from);
  const toLength = Math.hypot(...to);
  const cosine = (from[0] * to[0] + from[1] * to[1] + from[2] * to[2]) / (fromLength * toLength);
  const angle = Math.acos(Math.min(1, Math.max(-1, cosine)));
  const length = fromLength + (toLength - fromLength) * share;
  // Two points that are almost the same: the formula below would divide by zero.
  if (angle < 1e-6) {
    return [to[0], to[1], to[2]].map((value) => (value / toLength) * length) as Vector;
  }
  const first = Math.sin((1 - share) * angle) / Math.sin(angle) / fromLength;
  const second = Math.sin(share * angle) / Math.sin(angle) / toLength;
  return [0, 1, 2].map((axis) => (from[axis] * first + to[axis] * second) * length) as Vector;
}

/** How long the break between two passes was, in words. */
export function breakText(milliseconds: number): string {
  const minutes = Math.round(milliseconds / 60000);
  if (minutes < 60) {
    return `${minutes} min`;
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 48) {
    return `${hours} h ${minutes % 60} min`;
  }
  return `${Math.round(hours / 24)} days`;
}
