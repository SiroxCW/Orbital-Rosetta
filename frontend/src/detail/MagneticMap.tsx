import { useMemo, useState } from "react";
import type { ReactNode } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { RAMPS, tooltipLook } from "../shared/chartTheme";
import { formatAmount, formatValue } from "../shared/format";
import { Panel } from "../shared/Panel";
import { FieldPicker } from "./FieldPicker";
import type { Field, OrbitTable, Table } from "./api";
import { isDuplicate, isLive, numberAt, timeIsBad, timeIsChecked, valueColumns } from "./records";
import { worldLook } from "./worldMap";

/** [longitude, latitude, value] */
type Point = [number, number, number];

/** The strength the model gives for the place of every message. */
function modelPoints(orbit: OrbitTable): Point[] {
  const points: Point[] = [];
  for (let row = 0; row < orbit.row_count; row += 1) {
    const longitude = numberAt(orbit, "rx_lon", row);
    const latitude = numberAt(orbit, "rx_lat", row);
    const value = numberAt(orbit, "mag_expected_nt", row);
    if (longitude !== null && latitude !== null && value !== null && !timeIsBad(orbit, row)) {
      points.push([longitude, latitude, value]);
    }
  }
  return points;
}

/**
 * A decoded value at the place where its message was received. Only live
 * records with a checked receive time: a stored record was measured
 * somewhere else.
 */
function measuredPoints(decoded: Table, column: string): Point[] {
  const points: Point[] = [];
  for (let row = 0; row < decoded.row_count; row += 1) {
    const longitude = numberAt(decoded, "rx_lon", row);
    const latitude = numberAt(decoded, "rx_lat", row);
    const value = numberAt(decoded, column, row);
    if (longitude === null || latitude === null || value === null) {
      continue;
    }
    if (isLive(decoded, row) && !isDuplicate(decoded, row) && timeIsChecked(decoded, row)) {
      points.push([longitude, latitude, value]);
    }
  }
  return points;
}

/**
 * The two ends of the colour scale. For a measured value the lowest and the
 * highest 2 % are cut off, so that a few wild readings do not flatten the
 * colours of all others.
 */
function scaleEnds(points: Point[], cut: boolean): [number, number] {
  const sorted = points.map((point) => point[2]).sort((left, right) => left - right);
  const skip = cut ? Math.floor(sorted.length * 0.02) : 0;
  return [sorted[skip], sorted[sorted.length - 1 - skip]];
}

function option(
  points: Point[],
  low: number,
  high: number,
  ramp: readonly string[],
  unit: string,
  digits: number,
): EChartsOption {
  return {
    geo: { ...worldLook(), roam: true, silent: false, scaleLimit: { min: 1, max: 10 } },
    tooltip: {
      ...tooltipLook(),
      trigger: "item",
      formatter: (item) => {
        const single = Array.isArray(item) ? item[0] : item;
        const [longitude, latitude, , value] = single.value as number[];
        return `${formatValue(value, digits)} ${unit}<br>${formatValue(Math.abs(latitude), 1)}° ${latitude < 0 ? "S" : "N"}, ${formatValue(Math.abs(longitude), 1)}° ${longitude < 0 ? "W" : "E"}`;
      },
    },
    visualMap: {
      show: false,
      type: "continuous",
      dimension: 2,
      // A scale needs two different ends. When all values are equal, every
      // dot gets the middle colour.
      min: low === high ? low - 1 : low,
      max: low === high ? high + 1 : high,
      inRange: { color: [...ramp] },
    },
    series: [
      {
        type: "scatter",
        coordinateSystem: "geo",
        // The third number picks the colour and stays inside the scale. The
        // fourth is the value itself, for the tooltip.
        data: points.map(([longitude, latitude, value]) => [
          longitude,
          latitude,
          Math.min(high, Math.max(low, value)),
          value,
        ]),
        symbolSize: points.length > 2000 ? 3 : 7,
        emphasis: { scale: 2 },
        progressive: 5000,
      },
    ],
  };
}

interface ValueMapProps {
  title: string;
  points: Point[];
  ramp: readonly string[];
  unit: string;
  /** Cut off the lowest and the highest 2 % for the colour scale. */
  cut?: boolean;
  /** Shown at the right end of the title row, for example a picker. */
  control?: ReactNode;
  /** How many decimals the values are written with. Default 2. */
  digits?: number;
}

function ValueMap({ title, points, ramp, unit, cut = false, control, digits = 2 }: ValueMapProps) {
  const [reset, setReset] = useState(0);
  const chart = useMemo(() => {
    if (points.length === 0) {
      return null;
    }
    const [low, high] = scaleEnds(points, cut);
    return { low, high, option: option(points, low, high, ramp, unit, digits) };
  }, [points, ramp, unit, cut, digits]);
  if (chart === null) {
    return null;
  }
  return (
    <div>
      <div className="flex min-h-8 flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {control}
      </div>
      <div className="my-2 flex flex-wrap items-center gap-2 text-xs text-muted">
        {chart.low === chart.high ? (
          <span>
            Every message has the value {formatValue(chart.low, digits)} {unit}
          </span>
        ) : (
          <>
            <span>{formatValue(chart.low, digits)}</span>
            <span
              className="h-2 w-32 rounded-full"
              style={{ background: `linear-gradient(to right, ${ramp.join(", ")})` }}
            />
            <span>
              {formatValue(chart.high, digits)} {unit}
            </span>
          </>
        )}
        <span>· {formatAmount(points.length, "message")}</span>
        <button className="ml-auto py-1 text-accent-strong" onClick={() => setReset(reset + 1)}>Reset zoom</button>
      </div>
      <div className="overflow-hidden rounded-md border border-line bg-raised">
        <Chart key={reset} label={`World map: ${title}`} option={chart.option} aspect={2} />
      </div>
      {cut && chart.low !== chart.high && (
        <p className="mt-2 text-xs text-muted">
          The scale leaves out the lowest and the highest 2 % of the values. They are drawn in the end colours.
        </p>
      )}
    </div>
  );
}

function MeasuredMap({ fields, decoded }: { fields: Field[]; decoded: Table }) {
  // Only values that can be put on the map: received live, with a checked position.
  const columns = useMemo(
    () =>
      valueColumns(fields, decoded)
        .map((info) => ({ info, points: measuredPoints(decoded, info.column) }))
        .filter(({ points }) => points.length > 0),
    [fields, decoded],
  );
  // The map starts with a value the pipeline named as magnetic, when there is one.
  const start = columns.find(({ info }) => /magnet/i.test(info.field.name)) ?? columns[0];
  const [picked, setPicked] = useState<string | null>(null);
  const shown = columns.find(({ info }) => info.column === picked) ?? start;
  if (shown === undefined) {
    return null;
  }
  return (
    <ValueMap
      title="Decoded readings by location"
      points={shown.points}
      ramp={RAMPS.second}
      unit={shown.info.field.unit === "none" ? "" : shown.info.field.unit}
      cut
      control={
        <FieldPicker
          label="Map measurement"
          value={shown.info.column}
          columns={columns.map(({ info }) => info)}
          onChange={setPicked}
        />
      }
    />
  );
}

interface MagneticMapProps {
  /** orbit_context.csv. Null while it is loading. */
  orbit: OrbitTable | null;
  /** Null when there are no decoded values. */
  fields: Field[] | null;
  decoded: Table | null;
}

/**
 * Earth's magnetic field at the place of every message, next to a decoded
 * value. The second map is there when a value can be put on it. Without a
 * message that has a usable position, the panel is not shown.
 */
export function MagneticMap({ orbit, fields, decoded }: MagneticMapProps) {
  const model = useMemo(() => (orbit === null ? [] : modelPoints(orbit)), [orbit]);
  return (
    <Panel
      title="Magnetic field along the orbit"
      note="Zoom and drag to explore. Hover over a point for its value and location. The model and decoded readings use different scales."
    >
      {orbit === null ? (
        <p className="text-sm text-muted">Loading the positions.</p>
      ) : (
        <div className="grid grid-cols-1 gap-x-8 gap-y-6 min-[960px]:grid-cols-2">
          {model.length === 0 ? (
            <p className="text-sm text-muted">No IGRF predictions for these receptions. Decoded readings are not a substitute for the model.</p>
          ) : <ValueMap
            title="IGRF model: expected field strength"
            points={model}
            ramp={RAMPS.first}
            unit="nT"
            digits={0}
          />}
          {fields !== null && decoded !== null && <MeasuredMap fields={fields} decoded={decoded} />}
        </div>
      )}
    </Panel>
  );
}
