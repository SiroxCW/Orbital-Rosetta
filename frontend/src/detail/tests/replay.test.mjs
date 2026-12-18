import assert from "node:assert/strict";
import { after, test } from "node:test";
import { createServer } from "vite";

const vite = await createServer({ server: { middlewareMode: true, ws: false, watch: null } });
after(() => vite.close());
const { advance, breakText, GAP_SECONDS, momentAt, onArc, onGlobe, passStarts, SPEED, stepSeconds } =
  await vite.ssrLoadModule("/src/detail/replay.ts");

const MINUTE = 60 * 1000;
// Two passes: three messages 30 seconds apart, then two more three hours later.
const TIME = [0, 30000, 60000, 180 * MINUTE, 180 * MINUTE + 30000];

const close = (left, right) => left.every((value, axis) => Math.abs(value - right[axis]) < 1e-9);
const near = (left, right) => assert.ok(Math.abs(left - right) < 1e-9, `${left} is not ${right}`);

test("messages more than ten minutes apart start a new pass", () => {
  assert.deepEqual(passStarts(TIME), [0, 0, 0, 3, 3]);
  assert.deepEqual(passStarts([0, 10 * MINUTE, 20 * MINUTE + 1]), [0, 0, 2]);
});

test("a step within a pass takes its flight time divided by the speed, a break a fixed time", () => {
  assert.deepEqual(stepSeconds(TIME), [30 / SPEED, 30 / SPEED, GAP_SECONDS, 30 / SPEED]);
});

test("playing moves the playhead through several steps and stops at the last message", () => {
  const steps = stepSeconds(TIME);
  near(advance(steps, 0, 15 / SPEED), 0.5);
  near(advance(steps, 0.5, 30 / SPEED), 1.5);
  near(advance(steps, 1.5, 15 / SPEED + GAP_SECONDS / 2), 2.5);
  assert.equal(advance(steps, 3.5, 100), 4);
});

test("a frame with a time before the press of Play does not move or end the replay", () => {
  const steps = stepSeconds(TIME);
  assert.equal(advance(steps, 0, -0.004), 0);
  assert.equal(advance(stepSeconds([0, 0, 30000]), 0, -0.004), 0);
  near(advance(steps, advance(steps, 0, -0.004), 15 / SPEED), 0.5);
  near(advance(steps, -0.01, 15 / SPEED), 0.5);
});

test("two messages with the same time do not stop the replay", () => {
  near(advance(stepSeconds([0, 0, 30000]), 0, 15 / SPEED), 1.5);
});

test("within a pass the satellite is between two messages and fully visible", () => {
  assert.deepEqual(momentAt(TIME, 1.25), { from: 1, to: 2, share: 0.25, opacity: 1 });
});

test("between two passes the old place fades out and the new one fades in", () => {
  assert.deepEqual(momentAt(TIME, 2.25), { from: 2, to: 2, share: 0, opacity: 0.5 });
  assert.deepEqual(momentAt(TIME, 2.5), { from: 3, to: 3, share: 0, opacity: 0 });
  assert.deepEqual(momentAt(TIME, 2.75), { from: 3, to: 3, share: 0, opacity: 0.5 });
});

test("the last message and a playhead beyond it are drawn at the last message", () => {
  assert.deepEqual(momentAt(TIME, 4), { from: 4, to: 4, share: 0, opacity: 1 });
  assert.deepEqual(momentAt(TIME, 9), { from: 4, to: 4, share: 0, opacity: 1 });
});

test("places on the globe follow the axes of a three.js sphere", () => {
  assert.ok(close(onGlobe(0, 0), [1, 0, 0]));
  assert.ok(close(onGlobe(90, 0), [0, 1, 0]));
  assert.ok(close(onGlobe(0, 90), [0, 1e-17, -1]));
  assert.ok(Math.abs(Math.hypot(...onGlobe(40, 20, 637.1)) - 1.1) < 1e-9);
});

test("the way between two messages runs around the globe at their height", () => {
  const half = onArc(onGlobe(0, 0, 637.1), onGlobe(0, 90, 637.1), 0.5);
  assert.ok(close(half, onGlobe(0, 45, 637.1)));
  assert.ok(close(onArc(onGlobe(10, 10), onGlobe(10, 10), 0.3), onGlobe(10, 10)));
});

test("a break is named in minutes, hours or days", () => {
  assert.equal(breakText(25 * MINUTE), "25 min");
  assert.equal(breakText(192 * MINUTE), "3 h 12 min");
  assert.equal(breakText(72 * 60 * MINUTE), "3 days");
});
