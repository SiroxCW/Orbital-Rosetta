// The movement of the orbit replay: how the messages group into passes, how
// long each step takes on screen, and where the satellite is drawn between
// two messages. Plain numbers, so it is tested without a browser.

export type Vector = [number, number, number];

/** Two messages further apart than this belong to two passes. The satellite is not flown from one to the other. */
export const PASS_GAP_MS = 3 * 60 * 1000;
/** Within a pass the replay runs this many times faster than the satellite flew, unless another speed is chosen. */
export const SPEED = 30;
/** Seconds on screen for the change from one pass to the next, at every speed: long enough to read the new time. */
export const GAP_SECONDS = 1.8;
/**
 * A satellite in a low orbit passes over about 0.07 degrees of the globe in a
 * second. Two positions that would need more than this, plus some room for
 * the change from one orbit record to the next, are not joined by a flight.
 */
const MAX_DEGREES_PER_SECOND = 0.1;
const ROOM_DEGREES = 1;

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

/** The angle between two points as seen from the centre of the globe, in degrees. */
export function angleBetween(from: Vector, to: Vector): number {
  const cosine = (from[0] * to[0] + from[1] * to[1] + from[2] * to[2]) / (Math.hypot(...from) * Math.hypot(...to));
  return (Math.acos(Math.min(1, Math.max(-1, cosine))) * 180) / Math.PI;
}

/**
 * For each step from one message to the next: true when the satellite is not
 * flown along it, because the next message belongs to another pass or lies
 * further away than the satellite can have flown in that time. There the
 * marker fades out and in, so it never jumps.
 */
export function breaksOf(time: number[], point: Vector[]): boolean[] {
  return time.slice(0, -1).map((_, index) => {
    const milliseconds = time[index + 1] - time[index];
    const reach = ROOM_DEGREES + (milliseconds / 1000) * MAX_DEGREES_PER_SECOND;
    return milliseconds > PASS_GAP_MS || angleBetween(point[index], point[index + 1]) > reach;
  });
}

/** For each message the position of the first message of its pass. */
export function passStarts(breaks: boolean[]): number[] {
  const starts = [0];
  breaks.forEach((isBreak, index) => {
    starts.push(isBreak ? index + 1 : starts[index]);
  });
  return starts;
}

/** For each message the position of the last message of its pass. */
export function passEnds(starts: number[]): number[] {
  const ends = new Array<number>(starts.length);
  for (let index = starts.length - 1; index >= 0; index -= 1) {
    ends[index] = index === starts.length - 1 || starts[index + 1] !== starts[index] ? index : ends[index + 1];
  }
  return ends;
}

/** The first message of the pass with the most messages. Of two equal ones, the earlier. */
export function longestPass(starts: number[]): number {
  let longest = 0;
  let most = 0;
  starts.forEach((start, index) => {
    if (index - start + 1 > most) {
      most = index - start + 1;
      longest = start;
    }
  });
  return longest;
}

/**
 * Seconds on screen for each step from one message to the next. Within a
 * pass that is the flight time divided by `speed`. A break takes the same
 * time at every speed.
 */
export function stepSeconds(time: number[], breaks: boolean[], speed: number): number[] {
  return breaks.map((isBreak, index) => (isBreak ? GAP_SECONDS : (time[index + 1] - time[index]) / 1000 / speed));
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

export function momentAt(breaks: boolean[], playhead: number): Moment {
  const last = breaks.length;
  const from = Math.min(last, Math.max(0, Math.floor(playhead)));
  const share = from === last ? 0 : Math.min(1, Math.max(0, playhead - from));
  if (from === last || !breaks[from]) {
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
