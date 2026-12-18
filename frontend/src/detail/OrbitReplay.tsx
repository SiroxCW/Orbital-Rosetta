import { useEffect, useMemo, useState } from "react";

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
import { numberAt, textAt, timeIsBad } from "./records";
import { ReplayPlot } from "./ReplayPlot";
import { worldLook } from "./worldMap";

/** Messages received in this time before the chosen moment are shown in colour. */
const RECENT_MS = 30 * 60 * 1000;
const TICK_MS = 100;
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
  track: Track;
  /** The result that is shown, for the value below the map. Null when there are no decoded values. */
  fields: Field[] | null;
  decoded: Table | null;
}

function Replay({ track, fields, decoded }: ReplayProps) {
  const last = track.count - 1;
  const [chosen, setChosen] = useState(last);
  const [playing, setPlaying] = useState(false);
  // The file can shrink between two loads, for example after a new download.
  const index = Math.min(chosen, last);
  const chart = useMemo(() => option(track, index), [track, index]);

  useEffect(() => {
    if (!playing) {
      return;
    }
    const step = Math.max(1, Math.ceil(track.count / REPLAY_TICKS));
    const timer = window.setInterval(() => {
      setChosen((current) => Math.min(last, Math.min(current, last) + step));
    }, TICK_MS);
    return () => window.clearInterval(timer);
  }, [playing, track.count, last]);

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
    <>
      <LightLegend />
      <div className="overflow-hidden rounded-md border border-line bg-raised">
        <Chart
          label={`World map with the position of the satellite for each of ${formatCount(track.count)} messages`}
          option={chart}
          aspect={2}
        />
      </div>
      {fields !== null && decoded !== null && <ReplayPlot fields={fields} table={decoded} time={track.time[index]} />}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button disabled={index === 0} onClick={() => { setPlaying(false); setChosen(index - 1); }}>
          Previous
        </Button>
        {playing ? (
          <Button onClick={() => setPlaying(false)}>Pause</Button>
        ) : (
          <Button variant="primary" onClick={play} disabled={last === 0}>
            {index === last ? "Replay" : "Play"}
          </Button>
        )}
        <Button disabled={index === last} onClick={() => { setPlaying(false); setChosen(index + 1); }}>
          Next
        </Button>
        <input
          type="range"
          className="order-last h-8 w-full accent-accent lg:order-none lg:min-w-48 lg:flex-1"
          min={0}
          max={last}
          value={index}
          onChange={(event) => {
            setPlaying(false);
            setChosen(Number(event.target.value));
          }}
          aria-label="Message received at"
          aria-valuetext={formatUtc(track.timeText[index])}
        />
        <span className="font-mono text-sm sm:ml-auto">{formatUtc(track.timeText[index])}</span>
      </div>
      <p className="mt-3 text-sm">
        Message {formatCount(index + 1)} of {formatCount(track.count)} (row {formatCount(track.row[index])}):{" "}
        {light?.name.toLowerCase() ?? "lighting not known"}
        {height !== null && `, ${formatValue(height, 0)} km above the ground`}
        {track.observer[index] !== null && `, heard by ${track.observer[index]}`}.
      </p>
      <p className="mt-2 text-xs text-muted">
        The dark area is night on the ground at the chosen moment. It is not the satellite's shadow: at its height
        the satellite is still in sunlight some way into the night side. Grey dots are all messages, coloured dots
        the messages of the 30 minutes before the chosen moment.
        {track.bad > 0 &&
          ` ${formatAmount(track.bad, "message")} left out because the receive time does not fit the orbit.`}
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
