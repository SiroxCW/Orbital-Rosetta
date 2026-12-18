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
import { bulkRange, median, roundStep, valueColumns } from "./records";
import { liveRows, recordsOf, splitByLight, sunlightColumns } from "./sunlight";
import type { LightSplit } from "./sunlight";

/** About how many bars the range of values is cut into. */
const BARS = 25;

/** The bars of the chart. */
interface Bars {
  /** What is written below each bar: its value, or the value it starts at. */
  labels: string[];
  /** The bar a value falls into, or null when it lies outside all bars. */
  barOf: (value: number) => number | null;
}

/**
 * A value that takes only a few different values, such as a status, gets one
 * bar per value. Otherwise the bars have round edges over the bulk of the
 * values, and a few far-off values get no bar.
 */
function barsFor(groups: LightSplit): Bars {
  const values = [...groups.sunlit, ...groups.eclipse];
  const different = [...new Set(values)].sort((left, right) => left - right);
  if (different.length <= BARS) {
    const position = new Map(different.map((value, index) => [value, index]));
    return { labels: different.map((value) => formatValue(value)), barOf: (value) => position.get(value) ?? null };
  }
  const [low, high] = bulkRange(values) ?? [0, 1];
  const step = roundStep((high - low) / BARS);
  const first = Math.floor(low / step) * step;
  const count = Math.floor((high - first) / step) + 1;
  const digits = step >= 1 ? 0 : Math.ceil(-Math.log10(step));
  return {
    labels: Array.from({ length: count }, (_, index) => formatValue(first + index * step, digits)),
    barOf: (value) => {
      const index = Math.floor((value - first) / step);
      return index >= 0 && index < count ? index : null;
    },
  };
}

/** How many values of both groups have no bar. */
function outsideCount(groups: LightSplit, bars: Bars): number {
  return [...groups.sunlit, ...groups.eclipse].filter((value) => bars.barOf(value) === null).length;
}

/** The share of a group in each bar, in percent of the whole group. */
function shares(values: number[], bars: Bars): number[] {
  const counts = new Array<number>(bars.labels.length).fill(0);
  for (const value of values) {
    const index = bars.barOf(value);
    if (index !== null) {
      counts[index] += 1;
    }
  }
  return counts.map((count) => (values.length === 0 ? 0 : (100 * count) / values.length));
}

/** The top of the share axis: the first of these that holds the tallest bar. */
const AXIS_TOPS = [4, 10, 20, 40, 60, 80, 100];

function option(groups: LightSplit, bars: Bars, valueName: string): EChartsOption {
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
      data: bars.labels,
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
      const middleBar = middle === null ? null : bars.barOf(middle);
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
function Readings({ groups }: { groups: LightSplit }) {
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

/**
 * The second main proof: a value that differs between sunlight and Earth's
 * shadow. It starts with the best-supported value that does. When no value
 * does, there is nothing to prove here and the panel is not shown.
 */
export function SunlightEvidence({ fields, table }: SunlightEvidenceProps) {
  const columns = useMemo(() => valueColumns(fields, table), [fields, table]);
  const live = useMemo(() => liveRows(table), [table]);
  const changing = useMemo(() => sunlightColumns(columns, table, live), [columns, table, live]);
  const [picked, setPicked] = useState<string | null>(null);
  const column = columns.some((candidate) => candidate.column === picked) ? picked : (changing[0]?.info.column ?? null);
  const groups = useMemo(
    () => (column === null ? null : splitByLight(recordsOf(table, column, live))),
    [table, column, live],
  );
  const info = columns.find((candidate) => candidate.column === column);
  const bars = useMemo(() => (groups === null ? null : barsFor(groups)), [groups]);
  if (groups === null || info === undefined || bars === null) {
    return null;
  }
  const outside = outsideCount(groups, bars);

  return (
    <Panel
      title="Evidence: sunlight against shadow"
      note={
        <>
          <strong className="text-ink">What this proves:</strong> this value changes with the sunlight, and the sunlight
          was calculated from the orbit alone, so the field holds something that follows the sun, and the times of the
          messages fit the orbit.
        </>
      }
      aside={
        <Select
          label="Value"
          value={info.column}
          options={columns.map((candidate) => ({ value: candidate.column, label: candidate.label }))}
          onChange={setPicked}
        />
      }
    >
      <IndependenceNote fields={[info.field]} />
      <Readings groups={groups} />
      {groups.sunlit.length === 0 || groups.eclipse.length === 0 ? (
        <EmptyState title="Nothing to compare">
          There are {formatCount(groups.sunlit.length)} live records with this value in sunlight and{" "}
          {formatCount(groups.eclipse.length)} in shadow. Both are needed to compare the values.
        </EmptyState>
      ) : (
        <>
          <p className="mb-2 text-sm">
            Median in sunlight: <strong>{formatValue(median(groups.sunlit) ?? 0)}</strong>. Median in shadow:{" "}
            <strong>{formatValue(median(groups.eclipse) ?? 0)}</strong>. Live records with a checked receive time only,
            duplicates left out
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
    </Panel>
  );
}
