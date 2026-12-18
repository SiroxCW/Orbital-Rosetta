import { useMemo, useState } from "react";
import type { ReactNode } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { RAMPS, tooltipLook } from "../shared/chartTheme";
import { EmptyState } from "../shared/EmptyState";
import { formatAmount, formatValue } from "../shared/format";
import { Panel } from "../shared/Panel";
import { Select } from "../shared/Select";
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

/** Records with this value that were stored on board and sent later. */
function storedCount(decoded: Table, column: string): number {
  let count = 0;
  for (let row = 0; row < decoded.row_count; row += 1) {
    if (numberAt(decoded, column, row) !== null && !isLive(decoded, row) && !isDuplicate(decoded, row)) {
      count += 1;
    }
  }
  return count;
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
  /** Why there is nothing to draw, when the usual reason does not say enough. */
  emptyReason?: string;
}

function ValueMap({ title, points, ramp, unit, cut = false, control, digits = 2, emptyReason }: ValueMapProps) {
  const chart = useMemo(() => {
    if (points.length === 0) {
      return null;
    }
    const [low, high] = scaleEnds(points, cut);
    return { low, high, option: option(points, low, high, ramp, unit, digits) };
  }, [points, ramp, unit, cut, digits]);
  return (
    <div>
      <div className="flex min-h-8 flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {control}
      </div>
      {chart === null ? (
        <EmptyState>{emptyReason ?? "No message has this value together with a usable position."}</EmptyState>
      ) : (
        <>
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
          </div>
          <div className="overflow-hidden rounded-md border border-line bg-raised">
            <Chart label={`World map: ${title}`} option={chart.option} aspect={2} />
          </div>
          {cut && chart.low !== chart.high && (
            <p className="mt-2 text-xs text-muted">
              The scale leaves out the lowest and the highest 2 % of the values. They are drawn in the end colours.
            </p>
          )}
        </>
      )}
    </div>
  );
}

function MeasuredMap({ fields, decoded }: { fields: Field[]; decoded: Table }) {
  const columns = useMemo(() => valueColumns(fields, decoded), [fields, decoded]);
  // The map starts with a value the pipeline named as magnetic, when there is one.
  const start = (columns.find(({ field }) => /magnet/i.test(field.name)) ?? columns[0])?.column ?? null;
  const [picked, setPicked] = useState<string | null>(null);
  const column = columns.some((candidate) => candidate.column === picked) ? picked : start;
  const info = columns.find((candidate) => candidate.column === column);
  const points = useMemo(() => (column === null ? [] : measuredPoints(decoded, column)), [decoded, column]);
  const stored = useMemo(() => (column === null ? 0 : storedCount(decoded, column)), [decoded, column]);
  if (column === null || info === undefined) {
    return <EmptyState>This result has no decoded values.</EmptyState>;
  }
  return (
    <ValueMap
      title="A decoded value at the same places"
      points={points}
      ramp={RAMPS.second}
      unit={info.field.unit === "none" ? "" : info.field.unit}
      cut
      emptyReason={
        stored === 0
          ? undefined
          : `${formatAmount(stored, "record")} with this value were stored on board and sent later. They were measured at another place than where they were received, and that place is not calculated. No other record has this value together with a usable position.`
      }
      control={
        <Select
          label="Value"
          value={column}
          options={columns.map((candidate) => ({ value: candidate.column, label: candidate.label }))}
          onChange={setPicked}
        />
      }
    />
  );
}

interface MagneticMapProps {
  /** Null while orbit_context.csv is loading or when it does not exist. */
  orbit: OrbitTable | null;
  /** Null when there are no decoded values. */
  fields: Field[] | null;
  decoded: Table | null;
}

/** Earth's magnetic field at the place of every message, next to a decoded value. */
export function MagneticMap({ orbit, fields, decoded }: MagneticMapProps) {
  const model = useMemo(() => (orbit === null ? [] : modelPoints(orbit)), [orbit]);
  return (
    <Panel
      title="Magnetic field along the orbit"
      note="First map: the strength of Earth's magnetic field that the IGRF model gives for the place of every message. It is a model value, not a measurement. Second map: a decoded value at the same places. A reading of the field's strength shows the same pattern. The two maps have separate colour scales."
    >
      {orbit === null ? (
        <EmptyState>The positions of this satellite have not been calculated yet.</EmptyState>
      ) : (
        <div className="grid gap-x-8 gap-y-6 xl:grid-cols-2">
          <ValueMap
            title="IGRF model: expected field strength"
            points={model}
            ramp={RAMPS.first}
            unit="nT"
            digits={0}
          />
          {fields === null || decoded === null ? (
            <EmptyState>There are no decoded values to compare with.</EmptyState>
          ) : (
            <MeasuredMap fields={fields} decoded={decoded} />
          )}
        </div>
      )}
    </Panel>
  );
}
