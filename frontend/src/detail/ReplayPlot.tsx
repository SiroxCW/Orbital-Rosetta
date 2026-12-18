import { useMemo, useState } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { axisLook, CHART, CHART_TEXT, tooltipLook } from "../shared/chartTheme";
import { formatAmount, formatUtc, formatUtcDay, formatValue } from "../shared/format";
import { Confidence } from "./Confidence";
import { fieldPosition, INDEPENDENT } from "./FieldTable";
import type { Field, Table } from "./api";
import { LIGHTS } from "./Lights";
import { numberAt, valueColumns } from "./records";
import { positionAt, readStrip, WINDOW, windowStart } from "./strip";
import type { Strip } from "./strip";
import { liveRows, sunlightColumns } from "./sunlight";

function option(strip: Strip, range: [number, number], position: number): EChartsOption {
  const first = windowStart(strip, position);
  const last = Math.min(strip.count, first + WINDOW) - 1;
  const drawn = Array.from({ length: last - first + 1 }, (_, offset) => first + offset);
  return {
    // The plot is drawn anew at every step of the replay. With the usual
    // animation the line of the chosen moment would never finish growing.
    animation: false,
    grid: { left: 60, right: 20, top: 14, bottom: 28 },
    tooltip: {
      ...tooltipLook(),
      trigger: "item",
      formatter: (item) => {
        const [at, value] = (Array.isArray(item) ? item[0].value : item.value) as number[];
        const light = LIGHTS.find((candidate) => candidate.key === (strip.light[at] ?? "unknown"));
        return [
          strip.value[at] === null ? "No value in this record" : formatValue(value),
          formatUtc(strip.timeText[at]),
          light?.name ?? "",
          strip.frameRow[at] === null ? "" : `Message row ${strip.frameRow[at]}`,
        ]
          .filter((part) => part !== "")
          .join("<br>");
      },
    },
    // One step per record. The gaps between two passes are left out, so
    // the stretches in shadow are wide enough to see.
    xAxis: {
      type: "value",
      min: first - 0.5,
      max: last + 0.5,
      minInterval: 1,
      ...axisLook(),
      splitLine: { show: false },
      axisLabel: {
        ...CHART_TEXT,
        hideOverlap: true,
        formatter: (at: number) =>
          Number.isInteger(at) && at >= 0 && at < strip.count ? formatUtcDay(strip.timeText[at]) : "",
      },
    },
    yAxis: { type: "value", min: range[0], max: range[1], ...axisLook() },
    series: [
      {
        // Carries the shading and the line of the chosen moment. It has no dots.
        type: "scatter",
        data: [],
        silent: true,
        markArea: {
          silent: true,
          itemStyle: { color: CHART.night, opacity: 0.6 },
          data: strip.shadow
            .filter(([from, to]) => to >= first && from <= last)
            .map(([from, to]) => [{ xAxis: Math.max(from, first) - 0.5 }, { xAxis: Math.min(to, last) + 0.5 }]),
        },
        markLine: {
          silent: true,
          symbol: "none",
          label: { show: false },
          lineStyle: { color: CHART.ink, width: 1.5, type: "solid" },
          data: [{ xAxis: Math.max(position, first - 0.5) }],
        },
      },
      ...LIGHTS.map((light) => ({
        type: "scatter" as const,
        name: light.name,
        data: drawn
          .filter((at) => strip.value[at] !== null && (strip.light[at] ?? "unknown") === light.key)
          .map((at) => [at, strip.value[at]]),
        symbolSize: 6,
        itemStyle: { color: light.colour, opacity: 0.9 },
      })),
      {
        type: "scatter",
        name: "Record without a value",
        data: drawn.filter((at) => strip.value[at] === null).map((at) => [at, range[0]]),
        symbol: "rect",
        symbolSize: [2, 8],
        symbolOffset: [0, -5],
        itemStyle: { color: CHART.muted },
      },
    ],
  };
}

interface ReplayPlotProps {
  frame: number;
  fields: Field[];
  /** The decoded values of the result that is shown. */
  table: Table;
  /** The chosen moment of the replay, in milliseconds. */
  time: number;
}

/**
 * One decoded value below the map of the replay, record after record, with
 * the stretches shaded in which the satellite was in Earth's shadow. It
 * starts with the best-supported value that changes between sunlight and
 * shadow. Without a value that was received live, nothing is drawn.
 */
export function ReplayPlot({ fields, table, time, frame }: ReplayPlotProps) {
  const live = useMemo(() => liveRows(table), [table]);
  const columns = useMemo(
    () =>
      valueColumns(fields, table).filter(({ column }) =>
        live.rows.some((row) => numberAt(table, column, row) !== null),
      ),
    [fields, table, live],
  );
  const start = useMemo(
    () => sunlightColumns(columns, table, live)[0]?.info.column ?? columns[0]?.column ?? null,
    [columns, table, live],
  );
  const [picked, setPicked] = useState<string | null>(null);
  const [formula, setFormula] = useState(false);
  const column = columns.some((candidate) => candidate.column === picked) ? picked : start;
  const info = columns.find((candidate) => candidate.column === column);
  const strip = useMemo(() => (column === null ? null : readStrip(table, column, live)), [table, column, live]);
  const position = strip === null ? -1 : positionAt(strip, time);
  const chart = useMemo(
    () => (strip === null || strip.range === null ? null : option(strip, strip.range, position)),
    [strip, position],
  );
  if (strip === null || info === undefined || chart === null) {
    return null;
  }
  const empty = strip.value.filter((value) => value === null).length;
  const value = messageValue(strip, time, frame);
  const { field } = info;

  return (
    <div className="mt-4">
      <div role="group" aria-label="Decoded field" className="flex gap-1 overflow-x-auto pb-2">
        {columns.map((candidate) => (
          <button key={candidate.column} title={candidate.label}
            aria-pressed={candidate.column === column}
            className="shrink-0 rounded-md border border-line px-3 py-2 text-left text-sm hover:bg-raised focus-visible:-outline-offset-2 aria-pressed:border-accent aria-pressed:bg-accent/10"
            onClick={() => setPicked(candidate.column)}>
            <span className="block font-mono text-accent-strong">{candidate.column}</span>
            <span className="block max-w-44 truncate text-xs text-muted">{candidate.field.name}</span>
          </button>
        ))}
      </div>
      <div className="field-readout my-3 grid items-center gap-4 sm:grid-cols-[2fr_3fr]" key={column}>
        <div className="wrap-anywhere">
          <h3 className="text-sm text-muted">{field.name}</h3>
          <div className="my-1 text-3xl font-medium tracking-tight tabular-nums">
            {value === null ? "Unknown" : formatValue(value, 4)}
            {value !== null && field.unit !== "none" && <small className="ml-2 text-base text-muted">{field.unit}</small>}
          </div>
          <Confidence text={field.confidence} />
        </div>
        <div className="text-sm wrap-anywhere">
          <div className="mb-2 flex gap-5 border-b border-line">
            {["Evidence", "Formula"].map((label, index) => (
              <button key={label} aria-pressed={formula === (index === 1)} onClick={() => setFormula(index === 1)}
                className="border-b-2 border-transparent pb-1 text-muted aria-pressed:border-accent aria-pressed:text-ink">{label}</button>
            ))}
          </div>
          <p>{formula ? <code>{field.formula || "Unknown"}</code> : field.evidence}</p>
          <p className="mt-1 text-xs text-muted">{formula ? fieldPosition(field) : INDEPENDENT[field.independent]}</p>
        </div>
      </div>
      <div className="mt-2 overflow-hidden rounded-md border border-line bg-surface">
        <Chart
          label={`${info.label} of each live record, with the stretches in Earth's shadow shaded`}
          option={chart}
          height={160}
        />
      </div>
      <p className="mt-2 text-xs text-muted">
        One dot per record that was received live, {formatAmount(strip.count, "record")} in the order of time. The gaps
        between two passes are left out, so the steps are not equal in time. Dark stretches: the satellite was in
        Earth's shadow when the records were received. The white line is the chosen moment.
        {empty > 0 && ` Small marks at the bottom: ${formatAmount(empty, "record")} without this value.`}
        {strip.outside > 0 && ` ${formatAmount(strip.outside, "value")} far outside the drawn range.`}
        {strip.count > WINDOW && ` ${WINDOW} records are drawn at a time.`}
      </p>
    </div>
  );
}

/** Never carry an earlier measurement into a message with no matching record. */
export function messageValue(strip: Strip, time: number, frame: number): number | null {
  for (let i = positionAt(strip, time); i >= 0 && strip.time[i] === time; i--) {
    if (strip.frameRow[i] === frame) return strip.value[i];
  }
  return null;
}
