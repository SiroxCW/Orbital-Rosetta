import { useMemo, useState } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { axisLook, CHART, tooltipLook } from "../shared/chartTheme";
import { EmptyState } from "../shared/EmptyState";
import { formatAmount, formatUtc, formatValue, utcMillis } from "../shared/format";
import { Panel } from "../shared/Panel";
import { Choice } from "../shared/Select";
import type { Field, Table } from "./api";
import { illumination, isDuplicate, isLive, numberAt, timeIsBad, timeIsChecked, valueColumns, valueTime } from "./records";
import type { ValueColumn } from "./records";

const DAY_MS = 24 * 60 * 60 * 1000;

const RANGES = [
  { value: "all", label: "All" },
  { value: "90", label: "Last 90 days" },
  { value: "30", label: "Last 30 days" },
  { value: "7", label: "Last 7 days" },
];

// How a dot is coloured. "unknown" is a stored record, which was measured at
// another moment than it was received, or a message with an unchecked time.
const LIGHTS = [
  { key: "sunlit", name: "In sunlight", colour: CHART.sunlit },
  { key: "penumbra", name: "In half shadow", colour: CHART.penumbra },
  { key: "eclipse", name: "In shadow", colour: CHART.eclipse },
  { key: "unknown", name: "Lighting not known", colour: CHART.neutral },
] as const;

type LightKey = (typeof LIGHTS)[number]["key"];

interface Series {
  points: Record<LightKey, [number, number][]>;
  count: number;
  /** Left out because the receive time failed the check against the orbit. */
  bad: number;
  duplicates: number;
  newest: number;
}

function series(table: Table, column: string): Series {
  const result: Series = {
    points: { sunlit: [], penumbra: [], eclipse: [], unknown: [] },
    count: 0,
    bad: 0,
    duplicates: 0,
    newest: 0,
  };
  for (let row = 0; row < table.row_count; row += 1) {
    const value = numberAt(table, column, row);
    if (value === null) {
      continue;
    }
    if (isDuplicate(table, row)) {
      result.duplicates += 1;
      continue;
    }
    if (timeIsBad(table, row)) {
      result.bad += 1;
      continue;
    }
    const time = utcMillis(valueTime(table, row));
    const known = isLive(table, row) && timeIsChecked(table, row) ? illumination(table, row) : null;
    result.points[known ?? "unknown"].push([time, value]);
    result.count += 1;
    result.newest = Math.max(result.newest, time);
  }
  return result;
}

/** Many dots are drawn small and see-through, so a dense stretch stays readable. */
function dotLook(visible: number): { size: number; opacity: number } {
  if (visible > 5000) {
    return { size: 2.5, opacity: 0.55 };
  }
  if (visible > 800) {
    return { size: 4, opacity: 0.7 };
  }
  return { size: 7, opacity: 0.85 };
}

function option(data: Series, from: number | null): EChartsOption {
  const visible = LIGHTS.reduce(
    (count, light) => count + data.points[light.key].filter(([time]) => from === null || time >= from).length,
    0,
  );
  const look = dotLook(visible);
  return {
    useUTC: true,
    grid: { left: 60, right: 20, top: 16, bottom: 30 },
    tooltip: {
      ...tooltipLook(),
      trigger: "item",
      formatter: (item) => {
        const single = Array.isArray(item) ? item[0] : item;
        const [time, value] = single.value as number[];
        const when = formatUtc(new Date(time).toISOString().slice(0, 19));
        return `${formatValue(value)}<br>${when}<br>${single.seriesName}`;
      },
    },
    // A little room at both ends, so no dot sits on the frame.
    xAxis: {
      type: "time",
      min: (extent: { min: number; max: number }) => (from ?? extent.min) - (extent.max - (from ?? extent.min)) * 0.02,
      max: (extent: { min: number; max: number }) => extent.max + (extent.max - (from ?? extent.min)) * 0.02,
      ...axisLook(),
    },
    yAxis: { type: "value", scale: true, ...axisLook() },
    series: LIGHTS.map((light) => ({
      type: "scatter" as const,
      name: light.name,
      data: data.points[light.key],
      symbolSize: look.size,
      itemStyle: { color: light.colour, opacity: look.opacity },
      progressive: 4000,
    })),
  };
}

function FieldChart({ table, info, days }: { table: Table; info: ValueColumn; days: number | null }) {
  const data = useMemo(() => series(table, info.column), [table, info.column]);
  const from = days === null ? null : data.newest - days * DAY_MS;
  const chart = useMemo(() => option(data, from), [data, from]);
  return (
    <div>
      <h3 className="text-sm font-semibold">{info.label}</h3>
      <p className="text-xs text-muted">
        {formatAmount(data.count, "value")}
        {data.bad > 0 && `, ${formatAmount(data.bad, "value")} left out for a wrong receive time`}
        {data.duplicates > 0 && `, ${formatAmount(data.duplicates, "duplicate")} left out`}
      </p>
      {data.count === 0 ? (
        <EmptyState>No value of this field has a usable time.</EmptyState>
      ) : (
        <Chart label={`${info.label} over time`} option={chart} height={220} />
      )}
    </div>
  );
}

interface TimelineProps {
  fields: Field[];
  table: Table;
}

/** Every decoded value over time: how the satellite's health developed. */
export function Timeline({ fields, table }: TimelineProps) {
  const columns = useMemo(() => valueColumns(fields, table), [fields, table]);
  const [range, setRange] = useState("all");
  const days = range === "all" ? null : Number(range);
  return (
    <Panel
      title="Health timeline"
      note="Every decoded value over time. The time is the one stored in the record when it has its own clock, otherwise the receive time. All times are UTC."
      aside={
        <Choice label="Period" options={RANGES} values={[range]} onChange={(values) => setRange(values[0])} single />
      }
    >
      {columns.length === 0 ? (
        <EmptyState>This result has no decoded values.</EmptyState>
      ) : (
        <>
          <ul className="mb-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
            {LIGHTS.map((light) => (
              <li key={light.key} className="flex items-center gap-1.5">
                <span className="inline-block size-2.5 rounded-full" style={{ backgroundColor: light.colour }} />
                {light.name}
              </li>
            ))}
          </ul>
          <div className="grid gap-x-8 gap-y-6 lg:grid-cols-2">
            {columns.map((info) => (
              <FieldChart key={info.column} table={table} info={info} days={days} />
            ))}
          </div>
        </>
      )}
    </Panel>
  );
}
