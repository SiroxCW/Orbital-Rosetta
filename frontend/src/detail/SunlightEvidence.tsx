import { useMemo, useState } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { axisLook, CHART, CHART_TEXT, referenceLineLook, tooltipLook } from "../shared/chartTheme";
import { EmptyState } from "../shared/EmptyState";
import { formatAmount, formatCount, formatValue } from "../shared/format";
import { Panel } from "../shared/Panel";
import { Select } from "../shared/Select";
import type { Field, Table } from "./api";
import { IndependenceNote } from "./IndependenceNote";
import {
  bulkRange,
  illumination,
  isDuplicate,
  isLive,
  median,
  numberAt,
  roundStep,
  textAt,
  timeIsChecked,
  valueColumns,
} from "./records";
import type { ValueColumn } from "./records";

/** About how many bars the range of values is cut into. */
const BARS = 25;

interface Split {
  sunlit: number[];
  eclipse: number[];
  /** Live records in half shadow. Counted, not drawn. */
  penumbra: number;
  /**
   * Records of the kind that carries this value, but with an empty cell. A
   * sensor that gives no reading in the dark shows up here, not as a low value.
   */
  empty: { sunlit: number; eclipse: number };
}

/** What a row is a record of. A message without records counts as one kind. */
function kindOf(table: Table, row: number): string | null {
  return textAt(table, "record_type", row) ?? textAt(table, "frame_type", row);
}

/**
 * Only live records with a checked receive time: for them the lighting at
 * reception is the lighting at the moment of measurement.
 */
function split(table: Table, column: string): Split {
  const result: Split = { sunlit: [], eclipse: [], penumbra: 0, empty: { sunlit: 0, eclipse: 0 } };
  const kinds = new Set<string | null>();
  for (let row = 0; row < table.row_count; row += 1) {
    if (numberAt(table, column, row) !== null) {
      kinds.add(kindOf(table, row));
    }
  }
  for (let row = 0; row < table.row_count; row += 1) {
    if (isDuplicate(table, row) || !isLive(table, row) || !timeIsChecked(table, row)) {
      continue;
    }
    const value = numberAt(table, column, row);
    const light = illumination(table, row);
    if (value === null) {
      if (kinds.has(kindOf(table, row)) && (light === "sunlit" || light === "eclipse")) {
        result.empty[light] += 1;
      }
    } else if (light === "sunlit") {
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

/** The bars of the chart: each covers `step`, the first starts at `start`. */
interface Bars {
  start: number;
  step: number;
  count: number;
}

/** Bars with round edges over the bulk of the values. A few far-off values get no bar. */
function barsFor(groups: Split): Bars {
  const [low, high] = bulkRange([...groups.sunlit, ...groups.eclipse]) ?? [0, 1];
  const step = roundStep((high - low) / BARS);
  const start = Math.floor(low / step) * step;
  return { start, step, count: Math.floor((high - start) / step) + 1 };
}

/** The bar a value falls into, or null when it lies outside all bars. */
function barOf(value: number, bars: Bars): number | null {
  const index = Math.floor((value - bars.start) / bars.step);
  return index >= 0 && index < bars.count ? index : null;
}

/** How many values of both groups have no bar. */
function outsideCount(groups: Split, bars: Bars): number {
  return [...groups.sunlit, ...groups.eclipse].filter((value) => barOf(value, bars) === null).length;
}

/** The share of a group in each bar, in percent of the whole group. */
function shares(values: number[], bars: Bars): number[] {
  const counts = new Array<number>(bars.count).fill(0);
  for (const value of values) {
    const index = barOf(value, bars);
    if (index !== null) {
      counts[index] += 1;
    }
  }
  return counts.map((count) => (values.length === 0 ? 0 : (100 * count) / values.length));
}

/** The top of the share axis: the first of these that holds the tallest bar. */
const AXIS_TOPS = [4, 10, 20, 40, 60, 80, 100];

function option(groups: Split, bars: Bars, valueName: string): EChartsOption {
  const digits = bars.step >= 1 ? 0 : Math.ceil(-Math.log10(bars.step));
  const edges = Array.from({ length: bars.count }, (_, index) => formatValue(bars.start + index * bars.step, digits));
  const rows = [
    { name: "In sunlight", values: groups.sunlit, colour: CHART.sunlit },
    { name: "In shadow", values: groups.eclipse, colour: CHART.eclipse },
  ].map((row) => ({ ...row, shares: shares(row.values, bars) }));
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
      const middleBar = middle === null ? null : barOf(middle, bars);
      return {
        type: "bar" as const,
        name: row.name,
        xAxisIndex: index,
        yAxisIndex: index,
        data: row.shares,
        barMaxWidth: 24,
        itemStyle: { color: row.colour, borderRadius: [4, 4, 0, 0] },
        markLine:
          middle === null || middleBar === null
            ? undefined
            : {
                ...referenceLineLook(),
                data: [{ xAxis: middleBar }],
                label: { ...CHART_TEXT, formatter: `median ${formatValue(middle)}` },
              },
      };
    }),
  };
}

/**
 * In how many records the value is there at all. Shown when some records of
 * the same kind have an empty cell: for a sensor that gives no reading in
 * the dark, this count is the comparison, and the values alone would hide it.
 */
function Readings({ groups }: { groups: Split }) {
  if (groups.empty.sunlit + groups.empty.eclipse === 0) {
    return null;
  }
  const rows = [
    { where: "in sunlight", filled: groups.sunlit.length, all: groups.sunlit.length + groups.empty.sunlit },
    { where: "in shadow", filled: groups.eclipse.length, all: groups.eclipse.length + groups.empty.eclipse },
  ];
  return (
    <p className="mb-2 text-sm">
      {rows.map(({ where, filled, all }, index) => (
        <span key={where}>
          {index === 0 ? "A value is there in " : " and in "}
          <strong>
            {formatCount(filled)} of {formatCount(all)}
          </strong>{" "}
          records {where}
          {all > 0 && ` (${formatValue((100 * filled) / all, 0)} %)`}
        </span>
      ))}
      . The other records of the same kind have an empty cell: no value.
    </p>
  );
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
  const bars = useMemo(() => (groups === null ? null : barsFor(groups)), [groups]);
  const outside = groups === null || bars === null ? 0 : outsideCount(groups, bars);

  return (
    <Panel
      title="Evidence: sunlight against shadow"
      note="Where the satellite was is known for every message, so it is known whether it was in sunlight. A solar reading is high in sunlight, and low or missing in Earth's shadow."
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
      {groups === null || info === undefined || bars === null ? (
        <EmptyState>This result has no decoded values.</EmptyState>
      ) : (
        <>
          <IndependenceNote fields={[info.field]} />
          <Readings groups={groups} />
          {groups.sunlit.length === 0 || groups.eclipse.length === 0 ? (
            <EmptyState>
              There are {formatCount(groups.sunlit.length)} live records with this value in sunlight and{" "}
              {formatCount(groups.eclipse.length)} in shadow. Both are needed to compare the values.
            </EmptyState>
          ) : (
            <>
              <p className="mb-2 text-sm">
                Median in sunlight: <strong>{formatValue(median(groups.sunlit) ?? 0)}</strong>. Median in shadow:{" "}
                <strong>{formatValue(median(groups.eclipse) ?? 0)}</strong>. Live records with a checked receive time
                only, duplicates left out
                {groups.penumbra > 0 && `, ${formatCount(groups.penumbra)} records in half shadow not shown`}
                {outside > 0 && `, ${formatAmount(outside, "far-off value")} counted but not drawn`}.
              </p>
              <Chart
                label={`How often each value of ${info.label} occurs in sunlight and in shadow`}
                option={option(groups, bars, info.label)}
                height={410}
              />
            </>
          )}
        </>
      )}
    </Panel>
  );
}
