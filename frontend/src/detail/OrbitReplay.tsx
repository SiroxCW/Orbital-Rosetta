import { lazy, useEffect, useMemo, useState } from "react";

import { Button } from "../shared/Button";
import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { CHART, tooltipLook } from "../shared/chartTheme";
import { formatAmount, formatCount, formatUtc, formatValue, utcMillis } from "../shared/format";
import { GlobeBoundary } from "../shared/GlobeBoundary";
import type { Field, OrbitTable, Table } from "./api";
import { LightLegend, LIGHTS } from "./Lights";
import type { LightKey } from "./Lights";
import { nightOutline } from "./night";
import { numberAt, textAt, timeIsBad } from "./records";
import { ReplayPlot } from "./ReplayPlot";
import { worldLook } from "./worldMap";

/** Messages received in this time before the chosen moment are shown in colour. */
const RECENT_MS = 30 * 60 * 1000;
const EarthScene = lazy(() => import("../shared/EarthScene"));
/** A full replay takes about this many ticks, however many messages there are. */
const REPLAY_TICKS = 600;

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
  /** Left out because the receive time failed the check against the orbit. */
  bad: number;
}

function lightOf(text: string | null): LightKey {
  return text === "sunlit" || text === "penumbra" || text === "eclipse" ? text : "unknown";
}

function readTrack(table: OrbitTable): Track {
  const rows: number[] = [];
  const millis = new Map<number, number>();
  let bad = 0;
  for (let row = 0; row < table.row_count; row += 1) {
    const time = textAt(table, "frame_utc", row);
    if (timeIsBad(table, row)) {
      bad += 1;
    } else if (time !== null && numberAt(table, "rx_lat", row) !== null && numberAt(table, "rx_lon", row) !== null) {
      rows.push(row);
      millis.set(row, utcMillis(time));
    }
  }
  // The file is not sorted by time once messages were added to it.
  rows.sort((left, right) => (millis.get(left) ?? 0) - (millis.get(right) ?? 0));
  return {
    count: rows.length,
    time: rows.map((row) => millis.get(row) ?? 0),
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
  norad: number;
  track: Track;
  /** The result that is shown, for the value below the map. Null when there are no decoded values. */
  fields: Field[] | null;
  decoded: Table | null;
}

/** Project the recorded sub-satellite point, not today's TLE, onto the globe. */
export function groundPoint([longitude, latitude]: [number, number]): [number, number, number] {
  const lat = latitude * Math.PI / 180;
  const lon = longitude * Math.PI / 180;
  return [Math.cos(lat) * Math.cos(lon), Math.sin(lat), -Math.cos(lat) * Math.sin(lon)];
}

/** A marker may move within a short reception interval, never across a pass gap. */
export function replayMotion(track: Pick<Track, "time" | "position">, index: number, next: number, duration: number) {
  const gap = track.time[next] - track.time[index];
  if (gap <= 0 || gap > 120_000) return undefined;
  return { next: groundPoint(track.position[next]), duration };
}

function Replay({ track, fields, decoded, norad }: ReplayProps) {
  const last = track.count - 1;
  const [chosen, setChosen] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [center, setCenter] = useState(0);
  const [map, setMap] = useState(false);
  // The file can shrink between two loads, for example after a new download.
  const index = Math.min(chosen, last);
  const byFrame = useMemo(() => new Map(track.row.map((frame, i) => [frame, i])), [track]);
  const chart = useMemo(() => map ? option(track, index) : null, [map, track, index]);
  const step = Math.max(1, Math.ceil(track.count / REPLAY_TICKS));
  const duration = Math.min(600, Math.max(100, 30_000 / track.count)) / speed;
  const motion = useMemo(
    () => playing ? replayMotion(track, index, Math.min(index + step, last), duration) : undefined,
    [duration, index, last, playing, step, track],
  );

  function seek(at: number) {
    setPlaying(false);
    setChosen(Math.min(last, Math.max(0, at)));
  }

  useEffect(() => {
    if (!playing) {
      return;
    }
    const timer = window.setInterval(() => {
      setChosen((current) => Math.min(last, Math.min(current, last) + step));
    }, duration);
    return () => window.clearInterval(timer);
  }, [playing, step, last, duration]);

  useEffect(() => {
    if (playing && index >= last) {
      setPlaying(false);
    }
  }, [playing, index, last]);

  const play = () => {
    if (index >= last) {
      setChosen(0);
    }
    setPlaying(true);
  };
  const light = LIGHTS.find((candidate) => candidate.key === track.light[index]);
  const height = track.height[index];

  return (
    <section className="grid items-center gap-6 border-y border-line py-4 min-[940px]:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
      <div className="min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xl font-semibold tracking-tight">Telemetry</h2>
        <span className="font-mono text-xs tracking-widest text-accent-strong">
          FRAME {formatCount(index + 1)} / {formatCount(track.count)}
        </span>
      </div>
      <div className="my-3 flex flex-wrap items-center gap-2 [&>button]:px-3 [&>button]:py-1.5">
        <Button disabled={index === 0} onClick={() => seek(index - 1)}>
          Previous
        </Button>
        {playing ? (
          <Button variant="primary" onClick={() => setPlaying(false)}>Pause</Button>
        ) : (
          <Button variant="primary" onClick={play} disabled={last === 0}>
            {index === last ? "Replay" : "Play"}
          </Button>
        )}
        <Button disabled={index === last} onClick={() => seek(index + 1)}>
          Next
        </Button>
        <Button onClick={() => setSpeed(speed === 4 ? 1 : speed * 2)}>{speed}×</Button>
        <input
          type="range"
          className="order-last h-5 w-full accent-accent xl:order-none xl:min-w-32 xl:flex-1"
          min={0}
          max={last}
          value={index}
          onChange={(event) => seek(event.target.valueAsNumber)}
          aria-label="Message received at"
          aria-valuetext={formatUtc(track.timeText[index])}
        />
        <span className="font-mono text-sm sm:ml-auto">{formatUtc(track.timeText[index])}</span>
      </div>
      {fields !== null && decoded !== null && (
        <ReplayPlot fields={fields} table={decoded} time={track.time[index]} frame={track.row[index]}
          seekFrame={(row) => {
            const at = byFrame.get(row);
            if (at !== undefined) seek(at);
          }} />
      )}
      <details className="mt-2 text-sm text-muted tabular-nums">
        <summary>Reception details</summary>
        Row {formatCount(track.row[index])} · {light?.name ?? "Lighting unknown"}
        {height !== null && ` · ${formatValue(height, 0)} km altitude`}
        {track.observer[index] !== null && ` · ${track.observer[index]}`}
      </details>
      {track.bad > 0 && <p className="mt-2 text-xs text-muted">
        {formatAmount(track.bad, "message")} left out because the receive time does not fit the orbit.
      </p>}
      </div>
      <figure className="min-w-0 self-start">
        <div className="flex items-center justify-between gap-3 text-sm">
          <h3 className="font-semibold">Orbit replay</h3>
          <button className="py-2 text-accent-strong" onClick={() => setMap(!map)}>
            {map ? "Show globe" : "Show flat map"}
          </button>
        </div>
        {chart ? (
          <>
            <LightLegend />
            <Chart label={`Positions of ${formatCount(track.count)} messages`} option={chart} aspect={2} />
            <p className="text-xs text-muted">Dark areas show night on Earth, not the satellite’s shadow. Grey dots show all messages; colours show the preceding 30 minutes.</p>
          </>
        ) : (
          <div className="earth-view mx-auto aspect-square max-w-[min(52vh,30rem)]">
            <GlobeBoundary>
              <EarthScene ground selected={norad} dots={[{ norad, point: groundPoint(track.position[index]) }]} center={center} motion={motion} />
            </GlobeBoundary>
          </div>
        )}
        <figcaption className="text-center text-sm text-muted">
          {motion ? "Interpolated between receptions" : "Ground point at reception"}<br />
          <span className="font-mono text-ink">{formatValue(track.position[index][1])}° lat · {formatValue(track.position[index][0])}° lon</span>
          {!map && <button className="ml-3 py-2 text-accent-strong" onClick={() => setCenter(center + 1)}>Recenter</button>}
        </figcaption>
      </figure>
    </section>
  );
}

interface OrbitReplayProps {
  norad: number;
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
export function OrbitReplay({ norad, table, fields, decoded }: OrbitReplayProps) {
  const track = useMemo(() => (table === null ? null : readTrack(table)), [table]);
  if (track !== null && track.count === 0) {
    return null;
  }
  return track === null ? <p role="status">Loading the positions…</p> :
    <Replay norad={norad} track={track} fields={fields} decoded={decoded} />;
}
