import { useMemo, useState } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { axisLook, tooltipLook } from "../shared/chartTheme";
import { formatAmount, formatUtc, formatValue, utcMillis } from "../shared/format";
import { Choice } from "../shared/Select";
import type { Field, Table } from "./api";
import { LightLegend, LIGHTS } from "./Lights";
import type { LightKey } from "./Lights";
import {
  bulkRange,
  illumination,
  isDuplicate,
  isLive,
  isWithin,
  numberAt,
  timeIsBad,
  timeIsChecked,
  valueColumns,
  valueTime,
} from "./records";
import type { ValueColumn } from "./records";

const HOUR_MS = 60 * 60 * 1000;

const RANGES = [
  { value: "all", label: "All" },
  { value: "720", label: "30d" },
  { value: "168", label: "7d" },
  { value: "24", label: "24h" },
  { value: "1", label: "1h" },
];

// "Lighting not known" is a stored record, which was measured at another
// moment than it was received, or a message with an unchecked time.

interface Series {
  points: Record<LightKey, [number, number][]>;
  count: number;
  duplicates: number;
  /** The range of values that is drawn. A few far-off values are left out of it. */
  range: [number, number] | null;
  /** Values outside that range. */
  outside: number;
}

function series(table: Table, column: string, rows: number[]): Series {
  const result: Series = {
    points: { sunlit: [], penumbra: [], eclipse: [], unknown: [] },
    count: 0,
    duplicates: 0,
    range: null,
    outside: 0,
  };
  const values: number[] = [];
  for (const row of rows) {
    const value = numberAt(table, column, row);
    if (value === null) {
      continue;
    }
    if (isDuplicate(table, row)) {
      result.duplicates += 1;
      continue;
    }
    const time = utcMillis(valueTime(table, row));
    const known = isLive(table, row) && timeIsChecked(table, row) ? illumination(table, row) : null;
    result.points[known ?? "unknown"].push([time, value]);
    values.push(value);
    result.count += 1;
  }
  const range = bulkRange(values);
  result.range = range;
  result.outside = range === null ? 0 : values.filter((value) => !isWithin(value, range)).length;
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

function option(data: Series, bounds: [number, number] | null): EChartsOption {
  const look = dotLook(data.count);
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
      min: bounds?.[0],
      max: bounds?.[1],
      ...axisLook(),
    },
    yAxis: { type: "value", min: data.range?.[0], max: data.range?.[1], ...axisLook() },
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

function FieldChart({ table, info, selection }: { table: Table; info: ValueColumn; selection: ReturnType<typeof sampleWindow> }) {
  const data = useMemo(() => series(table, info.column, selection.rows), [table, info.column, selection]);
  const chart = useMemo(() => option(data, selection.bounds), [data, selection]);
  return (
    <div>
      <h3 className="text-sm font-semibold">{info.label}</h3>
      <p className="text-xs text-muted">
        {formatAmount(data.count, "value")}
        {data.duplicates > 0 && `, ${formatAmount(data.duplicates, "duplicate")} left out`}
        {data.outside > 0 && `, ${formatAmount(data.outside, "value")} far outside the drawn range`}
      </p>
      {data.count > 0 && <Chart label={`${info.label} over time`} option={chart} height={170} />}
    </div>
  );
}

interface TimelineProps {
  fields: Field[];
  table: Table;
  inspect?: (row: number) => void;
}

export function sampleWindow(table: Table, hours: number | null, lighting: string) {
  const records = [];
  let newest = -Infinity;
  let oldest = Infinity;
  for (let row = 0; row < table.row_count; row++) {
    if (timeIsBad(table, row)) continue;
    const time = utcMillis(valueTime(table, row));
    newest = Math.max(newest, time);
    oldest = Math.min(oldest, time);
    const light = isLive(table, row) && timeIsChecked(table, row) ? illumination(table, row) : null;
    if (lighting === "all" || (light ?? "unknown") === lighting) records.push({ row, time });
  }
  const from = hours === null ? oldest : Math.max(oldest, newest - hours * HOUR_MS);
  const padding = Math.max(1000, (newest - from) * 0.02);
  const bounds: [number, number] | null = newest >= from ? [from - padding, newest + padding] : null;
  return { rows: records.filter(({ time }) => time >= from).map(({ row }) => row), bounds };
}

export function matchingColumns(columns: ValueColumn[], query: string, hidden: string[]) {
  const term = query.trim().toLowerCase();
  return columns.filter(({ column, label }) =>
    !hidden.includes(column) && `${column} ${label}`.toLowerCase().includes(term));
}

function Readings({ table, columns, rows, extra, inspect }: {
  table: Table; columns: ValueColumn[]; rows: number[]; extra: string[]; inspect?: (row: number) => void;
}) {
  const [offset, setOffset] = useState(0);
  const size = 50;
  const start = offset < rows.length ? offset : 0;
  return (
    <>
      <div key={start} className="max-h-96 overflow-auto" tabIndex={0} aria-label="Decoded records">
        <table className="w-full text-right text-sm whitespace-nowrap tabular-nums">
          <thead className="sticky top-0 bg-raised text-muted">
            <tr><th className="text-left">Time (UTC)</th><th>Frame row</th>
              {columns.map(({ column, field, label }) => (
                <th key={column} title={label}>{column}{field.unit && field.unit !== "none" && ` (${field.unit})`}</th>
              ))}
              {extra.map((column) => <th key={column}>{column}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.slice(start, start + size).map((row) => (
              <tr key={row} className="border-b border-line hover:bg-raised">
                <td className="text-left text-muted">{valueTime(table, row).replace("T", " ").replace(/Z$/, "")}</td>
                <td>
                  {inspect && numberAt(table, "frame_row", row) !== null ? (
                    <button className="underline decoration-axis underline-offset-4 hover:decoration-ink" onClick={() => inspect(Number(table.columns.frame_row[row]))}>
                      {table.columns.frame_row[row]} · Bits
                    </button>
                  ) : table.columns.frame_row[row]}
                  {isDuplicate(table, row) && " · duplicate"}
                </td>
                {columns.map(({ column }) => <td key={column}>{table.columns[column][row] ?? "—"}</td>)}
                {extra.map((column) => <td key={column}>{table.columns[column][row] ?? "—"}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex items-center justify-end gap-4 text-sm">
        <button disabled={!start} onClick={() => setOffset(start - size)}>Previous</button>
        {start + 1}–{Math.min(start + size, rows.length)} of {rows.length}
        <button disabled={start + size >= rows.length} onClick={() => setOffset(start + size)}>Next</button>
      </div>
    </>
  );
}

export function Timeline({ fields, table, inspect }: TimelineProps) {
  const columns = useMemo(() => valueColumns(fields, table), [fields, table]);
  const [range, setRange] = useState("all");
  const [lighting, setLighting] = useState("all");
  const [query, setQuery] = useState("");
  const [hidden, setHidden] = useState<string[]>([]);
  const [view, setView] = useState("table");
  const [context, setContext] = useState(false);
  const extra = useMemo(() => {
    const measured = new Set(["frame_row", ...columns.map(({ column }) => column)]);
    return Object.keys(table.columns).filter((column) => !measured.has(column));
  }, [columns, table]);
  const selection = useMemo(() => sampleWindow(table, range === "all" ? null : Number(range), lighting), [table, range, lighting]);
  const matches = matchingColumns(columns, query, []);
  const visible = matchingColumns(columns, query, hidden);
  const includeContext = view === "table" && (context || columns.length === 0);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Choice label="View" options={[{ value: "table", label: "Table" }, { value: "charts", label: "Charts" }]}
          values={[view]} onChange={([next]) => setView(next)} single />
        <Choice label="Period" options={RANGES} values={[range]} onChange={([next]) => setRange(next)} single />
        <select aria-label="Lighting" className="rounded-md border border-axis bg-page p-2 text-sm"
          value={lighting} onChange={(event) => setLighting(event.target.value)}>
          <option value="all">All lighting</option>
          {LIGHTS.map(({ key, name }) => <option key={key} value={key}>{name}</option>)}
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <input type="search" aria-label="Filter measurements" placeholder="Find a field or unit" value={query}
          className="min-w-0 rounded-md border border-axis bg-page px-3 py-2" onChange={(event) => setQuery(event.target.value)} />
        <button onClick={() => { setHidden([]); setQuery(""); }}>All fields</button>
        <button onClick={() => setHidden(columns.map(({ column }) => column))}>Clear</button>
        <span className="text-muted" role="status">{visible.length} of {columns.length} selected</span>
        {view === "table" && columns.length > 0 && extra.length > 0 && (
          <label className="flex items-center gap-2 text-muted sm:ml-auto">
            <input type="checkbox" checked={context} onChange={(event) => setContext(event.target.checked)} className="accent-accent" />
            Include other columns
          </label>
        )}
      </div>
      <div className="flex max-h-36 flex-wrap gap-2 overflow-y-auto" role="group" aria-label="Measurements">
        {matches.map(({ column, label }) => (
          <button key={column} title={label} aria-pressed={!hidden.includes(column)}
            onClick={() => setHidden(hidden.includes(column) ? hidden.filter((key) => key !== column) : [...hidden, column])}
            className="rounded border border-line px-2.5 py-1 font-mono text-xs wrap-anywhere text-muted hover:border-axis aria-pressed:border-axis aria-pressed:bg-raised aria-pressed:text-ink">
            {!hidden.includes(column) && "✓ "}{column}
          </button>
        ))}
      </div>
      {!visible.length && !includeContext ? <p>{columns.length ? "Select a field or clear your search." : "No numeric fields to chart."}</p> : !selection.rows.length ? <p>No records match these filters.</p> :
        view === "table" ? <Readings key={`${range}-${lighting}`} table={table} columns={visible} rows={selection.rows} extra={includeContext ? extra : []} inspect={inspect} /> : (
          <>
            <LightLegend />
            <div className="grid grid-cols-1 gap-x-8 gap-y-6 lg:grid-cols-2">
              {visible.map((info) => <FieldChart key={info.column} table={table} info={info} selection={selection} />)}
            </div>
          </>
        )}
      <p className="text-xs text-muted">UTC · Record time when available, otherwise reception time. Failed time checks excluded. Charts count duplicates once.</p>
    </div>
  );
}
