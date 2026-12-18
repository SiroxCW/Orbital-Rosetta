import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";

import { Button } from "../shared/Button";
import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { CHART, tooltipLook } from "../shared/chartTheme";
import { formatAmount, formatCount, formatUtc, formatValue, utcMillis } from "../shared/format";
import { Panel } from "../shared/Panel";
import type { Field, OrbitTable, Table } from "./api";
import { LightLegend, LIGHTS } from "./Lights";
import type { LightKey } from "./Lights";
import { nightOutline } from "./night";
import { isLive, meaningIsKnown, numberAt, textAt, timeIsBad, valueColumns } from "./records";
import type { ValueColumn } from "./records";
import { advance, breaksOf, longestPass, onGlobe, passEnds, passStarts, SPEED, stepSeconds } from "./replay";
import type { Vector } from "./replay";
import type { Clock } from "./ReplayGlobe";
import { ReplayPlot } from "./ReplayPlot";
import { worldLook } from "./worldMap";

// three.js is large. It is loaded only when the globe is shown.
const ReplayGlobe = lazy(() => import("./ReplayGlobe"));

/** On the flat map, messages received in this time before the chosen moment are shown in colour. */
const RECENT_MS = 30 * 60 * 1000;
/**
 * While the replay plays, the page hears this often which message it has
 * reached: for the plot, the slider and the text. The globe does not wait
 * for that, it reads the playhead in every frame it draws.
 */
const TOLD_MS = 120;

function webglWorks(): boolean {
  try {
    return document.createElement("canvas").getContext("webgl2") !== null;
  } catch {
    return false;
  }
}

interface GlobeGuardProps {
  children: ReactNode;
  onFail: () => void;
}

/** When the globe breaks, for example because the graphics card refuses, the flat map takes over. */
class GlobeGuard extends Component<GlobeGuardProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch() {
    this.props.onFail();
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

/** How many times faster than the satellite flew the replay can run within a pass. */
const SPEEDS = [10, 30, 60, 120];
/** A satellite in a low orbit flies between these heights. A position outside them cannot be right. */
const LOWEST_KM = 150;
const HIGHEST_KM = 2000;
/** Seconds for the satellite to fade out, and to fade in again, when a looped pass starts over. */
const LOOP_FADE_SECONDS = 0.6;

interface ChoiceProps<Value> {
  label: string;
  value: Value;
  options: { value: Value; label: string; disabled?: boolean }[];
  choose: (value: Value) => void;
}

/** A row of small buttons of which one is pressed. */
function Choice<Value extends string | number>({ label, value, options, choose }: ChoiceProps<Value>) {
  return (
    <div role="group" aria-label={label} className="inline-flex overflow-hidden border border-axis">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          disabled={option.disabled}
          onClick={() => choose(option.value)}
          className={`px-3 py-1.5 font-mono text-xs disabled:cursor-not-allowed disabled:opacity-50 ${
            option.value === value ? "bg-accent text-page" : "text-ink hover:bg-raised"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

/** The values that are listed beside the globe: those with a known meaning, or all when none has one. */
function listedColumns(fields: Field[], decoded: Table): ValueColumn[] {
  const all = valueColumns(fields, decoded);
  const known = all.filter(({ field }) => meaningIsKnown(field));
  return known.length > 0 ? known : all;
}

/** For each message the row of its decoded record. A record that was received live comes first. */
function recordsByMessage(decoded: Table): Map<number, number> {
  const records = new Map<number, number>();
  for (let row = 0; row < decoded.row_count; row += 1) {
    const message = numberAt(decoded, "frame_row", row);
    if (message !== null && (!records.has(message) || (isLive(decoded, row) && !isLive(decoded, records.get(message) ?? row)))) {
      records.set(message, row);
    }
  }
  return records;
}

/** The messages with a usable position, oldest first. */
interface Track {
  count: number;
  time: number[];
  timeText: string[];
  /** [longitude, latitude] of the satellite. */
  position: [number, number][];
  light: LightKey[];
  observer: (string | null)[];
  height: (number | null)[];
  row: number[];
  sun: [number, number][];
  /** Where the satellite was, on a globe of radius 1. */
  point: Vector[];
  /** For each step to the next message: true when the satellite is not flown along it. */
  breaks: boolean[];
  /** Left out because the receive time failed the check against the orbit. */
  bad: number;
  /** Left out because the calculated height is impossible for this kind of orbit. */
  impossible: number;
}

function lightOf(text: string | null): LightKey {
  return text === "sunlit" || text === "penumbra" || text === "eclipse" ? text : "unknown";
}

function readTrack(table: OrbitTable): Track {
  const rows: number[] = [];
  const millis = new Map<number, number>();
  let bad = 0;
  let impossible = 0;
  for (let row = 0; row < table.row_count; row += 1) {
    const time = textAt(table, "frame_utc", row);
    const height = numberAt(table, "rx_alt_km", row);
    if (timeIsBad(table, row)) {
      bad += 1;
    } else if (height !== null && (height < LOWEST_KM || height > HIGHEST_KM)) {
      impossible += 1;
    } else if (time !== null && numberAt(table, "rx_lat", row) !== null && numberAt(table, "rx_lon", row) !== null) {
      rows.push(row);
      millis.set(row, utcMillis(time));
    }
  }
  // The file is not sorted by time once messages were added to it.
  rows.sort((left, right) => (millis.get(left) ?? 0) - (millis.get(right) ?? 0));
  const time = rows.map((row) => millis.get(row) ?? 0);
  // A message without a height is drawn on the ground.
  const point = rows.map((row) =>
    onGlobe(numberAt(table, "rx_lat", row) ?? 0, numberAt(table, "rx_lon", row) ?? 0, numberAt(table, "rx_alt_km", row) ?? 0),
  );
  return {
    count: rows.length,
    time,
    point,
    breaks: breaksOf(time, point),
    impossible,
    timeText: rows.map((row) => textAt(table, "frame_utc", row) ?? ""),
    position: rows.map((row) => [numberAt(table, "rx_lon", row) ?? 0, numberAt(table, "rx_lat", row) ?? 0]),
    light: rows.map((row) => lightOf(textAt(table, "rx_illum", row))),
    observer: rows.map((row) => textAt(table, "observer", row)),
    height: rows.map((row) => numberAt(table, "rx_alt_km", row)),
    row: rows.map((row) => numberAt(table, "row", row) ?? row),
    sun: rows.map((row) => [table.sun.lat[row], table.sun.lon[row]]),
    bad,
  };
}

/** The first message that was received at most RECENT_MS before message `index`. */
function firstRecent(track: Track, index: number): number {
  let first = index;
  while (first > 0 && track.time[index] - track.time[first - 1] <= RECENT_MS) {
    first -= 1;
  }
  return first;
}

function describe(track: Track, index: number): string {
  const light = LIGHTS.find((candidate) => candidate.key === track.light[index]);
  const height = track.height[index];
  return [
    formatUtc(track.timeText[index]),
    light?.name ?? "",
    height === null ? "" : `${formatValue(height, 0)} km high`,
    track.observer[index] === null ? "" : `Heard by ${track.observer[index]}`,
  ]
    .filter((part) => part !== "")
    .join("<br>");
}

function option(track: Track, index: number): EChartsOption {
  const [sunLat, sunLon] = track.sun[index];
  const night = nightOutline(sunLat, sunLon);
  const first = firstRecent(track, index);
  const recent = Array.from({ length: index - first }, (_, offset) => first + offset);
  const dot = (position: number) => ({ value: [...track.position[position], position] });
  return {
    geo: worldLook(),
    tooltip: {
      ...tooltipLook(),
      trigger: "item",
      formatter: (item) => {
        const single = Array.isArray(item) ? item[0] : item;
        return describe(track, (single.value as number[])[2]);
      },
    },
    series: [
      {
        type: "custom",
        coordinateSystem: "geo",
        silent: true,
        data: [[0, 0]],
        renderItem: (_params, api) => ({
          type: "polygon",
          shape: { points: night.map((point) => api.coord(point)) },
          style: { fill: CHART.night, opacity: 0.6, stroke: CHART.muted, lineWidth: 1 },
        }),
        tooltip: { show: false },
        z: 2,
      },
      {
        type: "scatter",
        coordinateSystem: "geo",
        name: "All messages",
        data: track.position,
        symbolSize: 2.5,
        large: true,
        silent: true,
        itemStyle: { color: CHART.neutral, opacity: 0.5 },
        tooltip: { show: false },
        z: 3,
      },
      ...LIGHTS.map((light) => ({
        type: "scatter" as const,
        coordinateSystem: "geo" as const,
        name: light.name,
        data: recent.filter((position) => track.light[position] === light.key).map(dot),
        symbolSize: 8,
        itemStyle: { color: light.colour, borderColor: CHART.surface, borderWidth: 1 },
        z: 4,
      })),
      {
        type: "scatter",
        coordinateSystem: "geo",
        name: "Chosen message",
        data: [dot(index)],
        symbolSize: 16,
        itemStyle: {
          color: LIGHTS.find((light) => light.key === track.light[index])?.colour ?? CHART.neutral,
          borderColor: CHART.ink,
          borderWidth: 2,
        },
        z: 5,
      },
    ],
  };
}

interface ReplayProps {
  track: Track;
  /** The result that is shown, for the value below the map. Null when there are no decoded values. */
  fields: Field[] | null;
  decoded: Table | null;
}

function Replay({ track, fields, decoded }: ReplayProps) {
  const last = track.count - 1;
  // The replay opens at the first message, so Play starts at the beginning.
  const [chosen, setChosen] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [globeWorks, setGlobeWorks] = useState(webglWorks);
  // The flat map shows the whole Earth at once, so it is what the replay opens with.
  const [wantsFlat, setWantsFlat] = useState(true);
  const [dragged, setDragged] = useState(false);
  const [speed, setSpeed] = useState(SPEED);
  const [onePass, setOnePass] = useState(false);
  const clock = useRef<Clock>({ playhead: 0, follow: true, dim: 1 });
  const starts = useMemo(() => passStarts(track.breaks), [track]);
  const ends = useMemo(() => passEnds(starts), [starts]);
  const columns = useMemo(
    () => (fields === null || decoded === null ? [] : listedColumns(fields, decoded)),
    [fields, decoded],
  );
  const records = useMemo(() => (decoded === null ? null : recordsByMessage(decoded)), [decoded]);
  const steps = useMemo(() => stepSeconds(track.time, track.breaks, speed), [track, speed]);
  // The file can shrink between two loads, for example after a new download.
  const index = Math.min(chosen, last);
  const flat = wantsFlat || !globeWorks;
  const chart = useMemo(() => (flat ? option(track, index) : null), [flat, track, index]);

  useEffect(() => {
    if (!playing) {
      return;
    }
    let frame = 0;
    let lastFrame = performance.now();
    let told = lastFrame;
    // In a looped pass: the seconds since the satellite reached the end.
    let away = 0;
    const tick = (now: number) => {
      // A tab in the background gets no frames. The replay does not leap
      // ahead when it comes back.
      const seconds = Math.max(0, Math.min(0.1, (now - lastFrame) / 1000));
      lastFrame = now;
      const before = Math.min(last, Math.max(0, Math.floor(clock.current.playhead)));
      let playhead = advance(steps, clock.current.playhead, seconds);
      if (onePass) {
        // The pass of the chosen message is flown again and again. At its
        // end the satellite fades out, starts over and fades in.
        const end = ends[before];
        if (clock.current.playhead >= end) {
          away += seconds;
          clock.current.dim = Math.max(0, 1 - away / LOOP_FADE_SECONDS);
          playhead = away >= LOOP_FADE_SECONDS ? starts[before] : end;
          away = away >= LOOP_FADE_SECONDS ? 0 : away;
        } else {
          clock.current.dim = Math.min(1, clock.current.dim + seconds / LOOP_FADE_SECONDS);
          playhead = Math.min(end, playhead);
        }
      }
      clock.current.playhead = playhead;
      if (!onePass && playhead >= last) {
        setChosen(last);
        setPlaying(false);
        return;
      }
      if (now - told >= TOLD_MS) {
        told = now;
        setChosen(Math.round(playhead));
      }
      frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    const shownClock = clock.current;
    return () => {
      window.cancelAnimationFrame(frame);
      // A pause in the middle of the fade does not leave the satellite half visible.
      shownClock.dim = 1;
    };
  }, [playing, steps, last, onePass, starts, ends]);

  const followAgain = () => {
    clock.current.follow = true;
    setDragged(false);
  };
  const moveTo = (position: number) => {
    clock.current.playhead = position;
    followAgain();
    setChosen(position);
  };
  const play = () => {
    if (index >= last && !onePass) {
      moveTo(0);
    } else {
      followAgain();
    }
    setPlaying(true);
  };
  const chooseMode = (single: boolean) => {
    setOnePass(single);
    if (single) {
      // The pass with the most messages shows the longest flight.
      moveTo(longestPass(starts));
      setPlaying(true);
    }
  };
  const onDrag = useCallback(() => setDragged(true), []);
  const light = LIGHTS.find((candidate) => candidate.key === track.light[index]);
  const height = track.height[index];
  const record = records?.get(track.row[index]) ?? null;

  return (
    <>
      <LightLegend />
      {/* The globe fills a row of a set height. The flat map is twice as wide as high and sets the height itself. */}
      <div
        className={`grid gap-x-6 gap-y-4 lg:grid-cols-[minmax(0,1fr)_21rem] ${flat ? "" : "lg:grid-rows-[min(34rem,66vh)]"}`}
      >
        <div className="min-w-0">
          {chart !== null ? (
            <div className="map-frame overflow-hidden">
              <Chart
                label={`World map with the position of the satellite for each of ${formatCount(track.count)} messages`}
                option={chart}
                aspect={2}
              />
            </div>
          ) : (
            <GlobeGuard onFail={() => setGlobeWorks(false)}>
              <Suspense
                fallback={
                  <p role="status" className="map-frame h-full min-h-[22rem] p-4 text-sm text-muted">
                    Loading the globe.
                  </p>
                }
              >
                <ReplayGlobe
                  track={track}
                  clock={clock}
                  onDrag={onDrag}
                  description={`Globe with the position of the satellite for each of ${formatCount(track.count)} messages`}
                />
              </Suspense>
            </GlobeGuard>
          )}
        </div>
        {/*
          The column takes the height of the map or globe beside it and never
          sets it: a message with many values would otherwise make the whole
          page longer and move everything below. The list scrolls instead.
        */}
        <aside className="relative min-w-0 lg:min-h-[27rem]">
          <div className="flex flex-col gap-4 lg:absolute lg:inset-0">
          <div>
            <p className="instrument-label">Moment</p>
            <p className="mt-1 font-mono text-base">{formatUtc(track.timeText[index])}</p>
            <p className="mt-1 text-sm text-muted">
              Message {formatCount(index + 1)} of {formatCount(track.count)} (row {formatCount(track.row[index])}):{" "}
              {light?.name.toLowerCase() ?? "lighting not known"}
              {height !== null && `, ${formatValue(height, 0)} km above the ground`}
              {track.observer[index] !== null && `, heard by ${track.observer[index]}`}.
            </p>
          </div>
          {columns.length > 0 && (
            <div className="flex min-h-0 flex-1 flex-col">
              <p className="instrument-label">Values in this message</p>
              {record === null ? (
                <p className="mt-2 text-sm text-muted">This message has no decoded record.</p>
              ) : (
                <dl className="mt-2 max-h-64 min-h-0 flex-1 overflow-y-auto pr-2 text-sm lg:max-h-none">
                  {/* A message carries one kind of record, so most values are not in it. Only those that are, are listed. */}
                  {columns.map(({ column, label }) => {
                    const value = numberAt(decoded as Table, column, record);
                    return value === null ? null : (
                      <div key={column} className="flex items-baseline justify-between gap-3 border-t border-line py-1">
                        <dt className="min-w-0 text-muted">{label}</dt>
                        <dd className="shrink-0 text-xs">{formatValue(value)}</dd>
                      </div>
                    );
                  })}
                </dl>
              )}
            </div>
          )}
          <div>
            <p className="instrument-label">Replay</p>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <Choice
                label="What is replayed"
                value={onePass ? "one" : "all"}
                options={[
                  { value: "all", label: "All passes" },
                  { value: "one", label: "One pass" },
                ]}
                choose={(mode) => chooseMode(mode === "one")}
              />
              {onePass && (
                <span className="text-xs text-muted">
                  {formatAmount(ends[index] - starts[index] + 1, "message")}, in a loop
                </span>
              )}
            </div>
          </div>
          <div>
            <p className="instrument-label">Speed</p>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <Choice
                label="Speed of the replay"
                value={speed}
                options={SPEEDS.map((times) => ({ value: times, label: `${times}×` }))}
                choose={setSpeed}
              />
              <span className="text-xs text-muted">faster than the satellite flew</span>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {playing ? (
              <Button onClick={() => setPlaying(false)}>Pause</Button>
            ) : (
              <Button variant="primary" onClick={play}>
                Play
              </Button>
            )}
            {dragged && !flat && <Button onClick={followAgain}>Follow the satellite</Button>}
            <Choice
              label="View of the replay"
              value={flat ? "2D" : "3D"}
              options={[
                { value: "3D", label: "3D", disabled: !globeWorks },
                { value: "2D", label: "2D" },
              ]}
              choose={(view) => setWantsFlat(view === "2D")}
            />
          </div>
          </div>
        </aside>
      </div>
      {!globeWorks && (
        <p className="mt-2 text-xs text-muted">This browser cannot draw the 3D globe, so the flat map is shown.</p>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-4">
        <input
          type="range"
          className="min-w-48 flex-1 accent-accent"
          min={0}
          max={last}
          value={index}
          onChange={(event) => {
            setPlaying(false);
            moveTo(Number(event.target.value));
          }}
          aria-label="Moment"
          aria-valuetext={formatUtc(track.timeText[index])}
        />
      </div>
      {fields !== null && decoded !== null && <ReplayPlot fields={fields} table={decoded} time={track.time[index]} />}
      <p className="mt-3 text-xs text-muted">
        The dark side of the globe is night on the ground at the chosen moment. It is not the satellite's shadow: at
        its height the satellite is still in sunlight some way into the night side. Faint dots are all messages.
        {flat
          ? " Coloured dots are the messages of the 30 minutes before the chosen moment."
          : " A coloured dot appears where the satellite was when a message of the current pass was received. Between two messages the satellite is moved along its way. When the next message is more than 3 minutes away, the satellite fades out and appears at the new place. One pass plays the pass of the chosen message in a loop, at first the one with the most messages. Drag the globe to turn it."}
        {track.bad > 0 &&
          ` ${formatAmount(track.bad, "message")} left out because the receive time does not fit the orbit.`}
        {track.impossible > 0 &&
          ` ${formatAmount(track.impossible, "message")} left out because the calculated height is below ${LOWEST_KM} km or above ${formatCount(HIGHEST_KM)} km.`}
      </p>
    </>
  );
}

interface OrbitReplayProps {
  /** orbit_context.csv. Null while it is loading. */
  table: OrbitTable | null;
  /** The result that is shown, for the value below the map. Null when there are no decoded values. */
  fields: Field[] | null;
  decoded: Table | null;
}

/**
 * Where the satellite was when each message was received, moment by moment,
 * and below the map one decoded value along the same replay. Without a
 * message that has a usable position there is nothing to show.
 */
export function OrbitReplay({ table, fields, decoded }: OrbitReplayProps) {
  const track = useMemo(() => (table === null ? null : readTrack(table)), [table]);
  if (track !== null && track.count === 0) {
    return null;
  }
  return (
    <Panel
      title="Orbit replay"
      note="Where the satellite was at the moment each message was received, calculated from its orbit records. Move the slider or press Play to go through the messages in the order they arrived."
    >
      {track === null ? (
        <p className="text-sm text-muted">Loading the positions.</p>
      ) : (
        <Replay track={track} fields={fields} decoded={decoded} />
      )}
    </Panel>
  );
}
