import { useMemo, useState } from "react";
import type { ReactNode } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { RAMPS, tooltipLook } from "../shared/chartTheme";
import { formatAmount, formatValue } from "../shared/format";
import { Panel } from "../shared/Panel";
import { Select } from "../shared/Select";
import type { Field, OrbitTable, Table } from "./api";
import { isDuplicate, isLive, numberAt, timeIsBad, timeIsChecked, valueColumns } from "./records";
import { worldLook } from "./worldMap";

/** [longitude, latitude, value] */
type Point = [number, number, number];

// worldLook spans 360° by 180° with a grid every 30°. Label the interior grid lines.
const LONGITUDES = ["120°W", "60°W", "0°", "60°E", "120°E"];
const LATITUDES = ["60°N", "30°N", "0°", "30°S", "60°S"];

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
    geo: worldLook(),
    tooltip: {
      ...tooltipLook(),
      trigger: "item",
      formatter: (item) => {
        const single = Array.isArray(item) ? item[0] : item;
        const [longitude, latitude, , value] = single.value as number[];
        return `${formatValue(value, digits)} ${unit}<br>${formatValue(latitude, 1)}° north, ${formatValue(longitude, 1)}° east`;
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
        symbolSize: points.length > 2000 ? 3 : 5,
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
      <div className="flex flex-col items-start gap-2 lg:min-h-18">
        <h3 className="text-sm font-semibold">{title}</h3>
        {control}
      </div>
      <div className="my-2 flex flex-wrap items-center gap-2 font-mono text-xs text-muted">
        {chart.low === chart.high ? (
          <span>
            Every message has the value {formatValue(chart.low, digits)} {unit}
          </span>
        ) : (
          <>
            <span>{formatValue(chart.low, digits)}</span>
            <span
              className="h-2 w-32"
              style={{ background: `linear-gradient(to right, ${ramp.join(", ")})` }}
            />
            <span>
              {formatValue(chart.high, digits)} {unit}
            </span>
          </>
        )}
        <span>· {formatAmount(points.length, "message")}</span>
      </div>
      <div className="coordinate-map">
        <div className="latitudes" aria-hidden="true">
          {LATITUDES.map((label) => <span key={label}>{label}</span>)}
        </div>
        <div className="map-frame overflow-hidden">
          <Chart label={`World map: ${title}`} option={chart.option} aspect={2} />
        </div>
        <div className="longitudes" aria-hidden="true">
          {LONGITUDES.map((label) => <span key={label}>{label}</span>)}
        </div>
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
      title="A decoded value at the same places"
      points={shown.points}
      ramp={RAMPS.second}
      unit={shown.info.field.unit === "none" ? "" : shown.info.field.unit}
      cut
      control={
        <Select
          label="Value"
          value={shown.info.column}
          options={columns.map(({ info }) => ({ value: info.column, label: info.label }))}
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
  if (orbit !== null && model.length === 0) {
    return null;
  }
  return (
    <Panel
      id="magnetic"
      title="Magnetic field along the orbit"
      note="The IGRF model predicts field strength at reception. It is not a measurement. Compare it with a live reading on its own scale. Stored readings are excluded because they may have been taken elsewhere."
    >
      {orbit === null ? (
        <p className="text-sm text-muted">Loading the positions.</p>
      ) : (
        <div className="grid gap-x-8 gap-y-6 lg:grid-cols-2">
          <ValueMap
            title="IGRF model: expected field strength"
            points={model}
            ramp={RAMPS.first}
            unit="nT"
            digits={0}
          />
          {fields !== null && decoded !== null && <MeasuredMap fields={fields} decoded={decoded} />}
        </div>
      )}
    </Panel>
  );
}
