import { useMemo, useState } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { axisLook, CHART, CHART_TEXT, referenceLineLook, tooltipLook } from "../shared/chartTheme";
import { EmptyState } from "../shared/EmptyState";
import { formatCount, formatValue } from "../shared/format";
import { Panel } from "../shared/Panel";
import { Select } from "../shared/Select";
import type { Field, Table } from "./api";
import { IndependenceNote } from "./IndependenceNote";
import { illumination, isDuplicate, isLive, median, numberAt, timeIsChecked, valueColumns } from "./records";
import type { ValueColumn } from "./records";

const BINS = 30;

interface Split {
  sunlit: number[];
  eclipse: number[];
  /** Live records in half shadow. Counted, not drawn. */
  penumbra: number;
}

/**
 * Only live records with a checked receive time: for them the lighting at
 * reception is the lighting at the moment of measurement.
 */
function split(table: Table, column: string): Split {
  const result: Split = { sunlit: [], eclipse: [], penumbra: 0 };
  for (let row = 0; row < table.row_count; row += 1) {
    const value = numberAt(table, column, row);
    if (value === null || isDuplicate(table, row) || !isLive(table, row) || !timeIsChecked(table, row)) {
      continue;
    }
    const light = illumination(table, row);
    if (light === "sunlit") {
      result.sunlit.push(value);
    } else if (light === "eclipse") {
      result.eclipse.push(value);
    } else if (light === "penumbra") {
      result.penumbra += 1;
    }
  }
  return result;
}

/** How far apart the two groups are, measured in their own spread. */
function separation(groups: Split): number {
  const sunlit = median(groups.sunlit);
  const eclipse = median(groups.eclipse);
  if (sunlit === null || eclipse === null) {
    return 0;
  }
  const all = [...groups.sunlit, ...groups.eclipse];
  const centre = median(all) ?? 0;
  const spread = median(all.map((value) => Math.abs(value - centre))) ?? 0;
  return Math.abs(sunlit - eclipse) / (spread === 0 ? 1 : spread);
}

/**
 * The chart starts with the value the pipeline named as solar. Without such
 * a name it starts with the value that differs most between sunlight and
 * shadow.
 */
function startingColumn(columns: ValueColumn[], table: Table): string | null {
  const solar = columns.find(({ field }) => /solar|sun/i.test(field.name));
  if (solar !== undefined) {
    return solar.column;
  }
  let best: { column: string; separation: number } | null = null;
  for (const { column } of columns) {
    const candidate = separation(split(table, column));
    if (best === null || candidate > best.separation) {
      best = { column, separation: candidate };
    }
  }
  return best?.column ?? null;
}

function shares(values: number[], low: number, width: number): number[] {
  const counts = new Array<number>(BINS).fill(0);
  for (const value of values) {
    counts[Math.min(BINS - 1, Math.floor((value - low) / width))] += 1;
  }
  return counts.map((count) => (values.length === 0 ? 0 : (100 * count) / values.length));
}

/** The top of the share axis: the first of these that holds the tallest bar. */
const AXIS_TOPS = [4, 10, 20, 40, 60, 80, 100];

function option(groups: Split, valueName: string): EChartsOption {
  const all = [...groups.sunlit, ...groups.eclipse];
  const low = Math.min(...all);
  const high = Math.max(...all);
  const width = high === low ? 1 : (high - low) / BINS;
  const edges = Array.from({ length: BINS }, (_, index) => formatValue(low + index * width, 1));
  const binOf = (value: number) => Math.min(BINS - 1, Math.floor((value - low) / width));
  const rows = [
    { name: "In sunlight", values: groups.sunlit, colour: CHART.sunlit },
    { name: "In shadow", values: groups.eclipse, colour: CHART.eclipse },
  ].map((row) => ({ ...row, shares: shares(row.values, low, width) }));
  // Both charts share one scale, so their bars can be compared.
  const tallest = Math.max(...rows.flatMap((row) => row.shares));
  const top = AXIS_TOPS.find((candidate) => candidate >= tallest) ?? 100;
  return {
    tooltip: {
      ...tooltipLook(),
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (value) => `${formatValue(Number(value), 1)} % of these records`,
    },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    // The line between a title and its chart is kept free for the median label.
    grid: [
      { left: 60, right: 30, top: 46, height: 120 },
      { left: 60, right: 30, top: 236, height: 120 },
    ],
    title: rows.map((row, index) => ({
      text: `${row.name}, ${formatCount(row.values.length)} records`,
      left: 60,
      top: index === 0 ? 2 : 192,
      textStyle: { ...CHART_TEXT, color: CHART.ink, fontWeight: 600 as const },
    })),
    xAxis: rows.map((_, index) => ({
      type: "category" as const,
      gridIndex: index,
      data: edges,
      ...axisLook(index === 1 ? valueName : undefined),
      nameGap: 30,
      axisLabel: { ...CHART_TEXT, hideOverlap: true, show: index === 1 },
    })),
    yAxis: rows.map((_, index) => ({
      type: "value" as const,
      gridIndex: index,
      ...axisLook(),
      axisLabel: { ...CHART_TEXT, formatter: "{value} %" },
      min: 0,
      max: top,
      interval: top / 2,
    })),
    series: rows.map((row, index) => {
      const middle = median(row.values);
      return {
        type: "bar" as const,
        name: row.name,
        xAxisIndex: index,
        yAxisIndex: index,
        data: row.shares,
        barMaxWidth: 24,
        itemStyle: { color: row.colour, borderRadius: [4, 4, 0, 0] },
        markLine:
          middle === null
            ? undefined
            : {
                ...referenceLineLook(),
                data: [{ xAxis: binOf(middle) }],
                label: { ...CHART_TEXT, formatter: `median ${formatValue(middle)}` },
              },
      };
    }),
  };
}

interface SunlightEvidenceProps {
  fields: Field[];
  table: Table;
}

/** The second main proof: a value that differs between sunlight and Earth's shadow. */
export function SunlightEvidence({ fields, table }: SunlightEvidenceProps) {
  const columns = useMemo(() => valueColumns(fields, table), [fields, table]);
  const start = useMemo(() => startingColumn(columns, table), [columns, table]);
  const [picked, setPicked] = useState<string | null>(null);
  const column = picked ?? start;
  const groups = useMemo(() => (column === null ? null : split(table, column)), [table, column]);
  const info = columns.find((candidate) => candidate.column === column);

  return (
    <Panel
      title="Evidence: sunlight against shadow"
      note="Where the satellite was is known for every message, so it is known whether it was in sunlight. A solar reading is high in sunlight and near zero in Earth's shadow."
      aside={
        column !== null && (
          <Select
            label="Value"
            value={column}
            options={columns.map((candidate) => ({ value: candidate.column, label: candidate.label }))}
            onChange={setPicked}
          />
        )
      }
    >
      {groups === null || info === undefined ? (
        <EmptyState>This result has no decoded values.</EmptyState>
      ) : groups.sunlit.length === 0 || groups.eclipse.length === 0 ? (
        <EmptyState>
          There are {formatCount(groups.sunlit.length)} live records of this value in sunlight and{" "}
          {formatCount(groups.eclipse.length)} in shadow. Both are needed to compare.
        </EmptyState>
      ) : (
        <>
          <IndependenceNote fields={[info.field]} />
          <p className="mb-2 text-sm">
            Median in sunlight: <strong>{formatValue(median(groups.sunlit) ?? 0)}</strong>. Median in shadow:{" "}
            <strong>{formatValue(median(groups.eclipse) ?? 0)}</strong>. Live records with a checked receive time
            only, duplicates left out
            {groups.penumbra > 0 && `, ${formatCount(groups.penumbra)} records in half shadow not shown`}.
          </p>
          <Chart
            label={`How often each value of ${info.label} occurs in sunlight and in shadow`}
            option={option(groups, info.label)}
            height={410}
          />
        </>
      )}
    </Panel>
  );
}
