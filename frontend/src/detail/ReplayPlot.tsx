import { useMemo, useRef, useState } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { axisLook, CHART, CHART_TEXT, tooltipLook } from "../shared/chartTheme";
import { formatAmount, formatUtc, formatUtcDay, formatValue, utcMillis } from "../shared/format";
import { Confidence } from "./Confidence";
import { FieldPicker } from "./FieldPicker";
import { fieldPosition, INDEPENDENT } from "./FieldTable";
import type { Field, Table } from "./api";
import { LIGHTS } from "./Lights";
import { isDuplicate, isLive, meaningIsKnown, numberAt, textAt, timeIsChecked, valueColumns } from "./records";
import { positionAt, readStrip, WINDOW, windowStart } from "./strip";
import type { Strip } from "./strip";
import { liveRows, sunlightColumns } from "./sunlight";

function option(strip: Strip, range: [number, number], first: number): EChartsOption {
  const last = Math.min(strip.count, first + WINDOW) - 1;
  const sameDay = formatUtcDay(strip.timeText[first]) === formatUtcDay(strip.timeText[last]);
  const drawn = Array.from({ length: last - first + 1 }, (_, offset) => first + offset);
  return {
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
        formatter: (at: number) => {
          if (!Number.isInteger(at) || at < 0 || at >= strip.count) return "";
          return sameDay ? formatUtc(strip.timeText[at]).slice(11, 16) : formatUtcDay(strip.timeText[at]);
        },
      },
    },
    yAxis: { type: "value", min: range[0], max: range[1], ...axisLook() },
    series: [
      {
        // Do not connect observations across long reception gaps.
        type: "line",
        showSymbol: false,
        silent: true,
        lineStyle: { color: CHART.accent, width: 1.5, opacity: 0.75 },
        areaStyle: { color: CHART.accent, opacity: 0.09 },
        data: drawn.flatMap((at) => {
          const gap = at > first && strip.time[at] - strip.time[at - 1] > 120_000;
          return [...(gap ? [[at - 0.5, null]] : []), [at, strip.value[at]]];
        }),
      },
      {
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
      },
      ...LIGHTS.map((light) => ({
        type: "scatter" as const,
        name: light.name,
        data: drawn
          .filter((at) => strip.value[at] !== null && (strip.light[at] ?? "unknown") === light.key)
          .map((at) => [at, strip.value[at]]),
        symbolSize: drawn.length > 100 ? 3 : 6,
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
  seekFrame: (frame: number) => void;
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
export function ReplayPlot({ fields, table, time, frame, seekFrame }: ReplayPlotProps) {
  const live = useMemo(() => liveRows(table), [table]);
  const plot = useRef<HTMLDivElement>(null);
  const rows = useMemo(() => indexMessages(table), [table]);
  const records = rows.get(frame)?.filter((row) => utcMillis(String(table.columns.frame_utc[row])) === time) ?? [];
  const columns = useMemo(
    () =>
      valueColumns(fields, table).filter(({ column }) =>
        live.rows.some((row) => numberAt(table, column, row) !== null),
      ),
    [fields, table, live],
  );
  const start = useMemo(
    () => sunlightColumns(columns, table, live).find(({ info }) => meaningIsKnown(info.field))?.info.column
      ?? columns.find((candidate) => meaningIsKnown(candidate.field))?.column ?? columns[0]?.column ?? null,
    [columns, table, live],
  );
  const [picked, setPicked] = useState<string | null>(null);
  const column = columns.some((candidate) => candidate.column === picked) ? picked : start;
  const info = columns.find((candidate) => candidate.column === column);
  const strip = useMemo(() => (column === null ? null : readStrip(table, column, live)), [table, column, live]);
  const position = strip === null ? -1 : positionAt(strip, time);
  const first = strip ? windowStart(strip, position) : 0;
  const empty = useMemo(() => strip?.value.filter((value) => value === null).length ?? 0, [strip]);
  const chart = useMemo(
    () => (strip === null || strip.range === null ? null : option(strip, strip.range, first)),
    [strip, first],
  );
  if (strip === null || info === undefined || chart === null) {
    return <p className="my-4 text-sm text-muted">No numeric live records with checked reception times. Open Details to inspect the decoded messages.</p>;
  }
  const value = messageValue(table, records, info.column);
  const { field } = info;
  const count = Math.min(strip.count, WINDOW);
  const cursor = Math.max(0, (position - first + 0.5) / count);

  return (
    <div className="mt-4">
      <div className="my-3 flex flex-wrap items-center justify-between gap-2">
        <FieldPicker label="Decoded field" columns={columns} value={info.column} onChange={setPicked} />
        <div className="field-readout text-3xl font-medium tracking-tight tabular-nums" key={column}>
          {value === null ? <span className="text-base">No single reading in this message</span> : formatValue(value, 4)}
          {value !== null && field.unit !== "none" && <small className="ml-2 text-base text-muted">{field.unit}</small>}
        </div>
      </div>
      {records.some((row) => isDuplicate(table, row)) && <p className="text-xs text-muted">Duplicate reception · counted once in chart</p>}
      <div className="relative mt-2 cursor-crosshair touch-pan-y overflow-hidden rounded-md border border-line bg-surface"
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId);
          seek(event.clientX);
        }}
        onPointerMove={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId)) seek(event.clientX);
        }}>
        <Chart
          label={`${info.label} of each live record, with the stretches in Earth's shadow shaded`}
          option={chart}
          height={175}
        />
        <div ref={plot} className="pointer-events-none absolute top-[14px] right-[20px] bottom-[28px] left-[60px]">
          <div className="pointer-events-none absolute inset-y-0 w-px bg-ink motion-safe:transition-[left] motion-safe:duration-100"
            style={{ left: `${cursor * 100}%` }} />
        </div>
      </div>
      <p className="mt-2 text-xs text-muted">
        Drag to seek · Dark bands show eclipse · UTC, gaps compressed
        {empty > 0 && ` Small marks at the bottom: ${formatAmount(empty, "record")} without this value.`}
        {strip.outside > 0 && ` ${formatAmount(strip.outside, "value")} far outside the drawn range.`}
        {strip.count > WINDOW && ` ${WINDOW} records are drawn at a time.`}
      </p>
      <details className="mt-3 space-y-2 text-sm wrap-anywhere text-muted">
        <summary>Evidence &amp; formula</summary>
        <p className="text-ink">{field.evidence}</p>
        <Confidence text={field.confidence} />
        <p>{INDEPENDENT[field.independent]}</p>
        <code className="block text-ink">{field.formula || "Unknown"}</code>
        <p>{fieldPosition(field)} · {formatAmount(strip.count, "live record")}</p>
      </details>
    </div>
  );

  function seek(x: number) {
    const rect = plot.current?.getBoundingClientRect();
    if (!rect?.width) return;
    const offset = Math.floor(count * (x - rect.left) / rect.width);
    const row = strip?.frameRow[first + Math.min(count - 1, Math.max(0, offset))];
    if (row != null) seekFrame(row);
  }
}

/** Receptions are inspectable even when their transmission is counted only once on the plot. */
export function indexMessages(table: Table) {
  const rows = new Map<number, number[]>();
  for (let row = 0; row < table.row_count; row++) {
    const frame = numberAt(table, "frame_row", row);
    if (frame === null || !isLive(table, row) || !timeIsChecked(table, row) || !textAt(table, "frame_utc", row)) continue;
    const group = rows.get(frame) ?? [];
    group.push(row);
    rows.set(frame, group);
  }
  return rows;
}

export function messageValue(table: Table, rows: number[], column: string) {
  const values = new Set(rows.map((row) => numberAt(table, column, row)).filter((v) => v !== null));
  return values.size === 1 ? [...values][0] : null;
}
