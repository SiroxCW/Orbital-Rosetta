import { useMemo, useState } from "react";

import { Chart } from "../shared/Chart";
import type { EChartsOption } from "../shared/Chart";
import { axisLook, CHART, CHART_TEXT, tooltipLook } from "../shared/chartTheme";
import { EmptyState } from "../shared/EmptyState";
import { formatCount, formatValue } from "../shared/format";
import { Panel } from "../shared/Panel";
import { Choice, Select } from "../shared/Select";
import type { Field, Table } from "./api";
import { IndependenceNote } from "./IndependenceNote";
import { isDuplicate, numberAt, valueColumns } from "./records";
import type { ValueColumn } from "./records";

/** How far the sum may be from the total and still count as equal: 1 %. */
const TOLERANCE = 0.01;

interface Fit {
  /** One point per record: the sum of the parts and the total. */
  points: [number, number, number][];
  equal: number;
  largestDifference: number;
}

function fit(table: Table, parts: string[], total: string): Fit {
  const points: [number, number, number][] = [];
  let equal = 0;
  let largestDifference = 0;
  for (let row = 0; row < table.row_count; row += 1) {
    if (isDuplicate(table, row)) {
      continue;
    }
    const totalValue = numberAt(table, total, row);
    const partValues = parts.map((part) => numberAt(table, part, row));
    if (totalValue === null || partValues.some((value) => value === null)) {
      continue;
    }
    const sum = partValues.reduce<number>((left, right) => left + (right ?? 0), 0);
    const difference = Math.abs(sum - totalValue);
    if (difference <= TOLERANCE * Math.abs(totalValue)) {
      equal += 1;
    }
    largestDifference = Math.max(largestDifference, difference);
    points.push([sum, totalValue, numberAt(table, "frame_row", row) ?? row]);
  }
  return { points, equal, largestDifference };
}

function share(result: Fit): number {
  return result.points.length === 0 ? 0 : result.equal / result.points.length;
}

/**
 * What the chart starts with: a field that has several columns (the parts)
 * and the other column whose values come closest to their sum. The numbers
 * decide, not the names.
 */
function startingPick(columns: ValueColumn[], table: Table): { parts: string[]; total: string | null } {
  const byField = new Map<Field, string[]>();
  for (const { column, field } of columns) {
    byField.set(field, [...(byField.get(field) ?? []), column]);
  }
  let best: { parts: string[]; total: string; share: number } | null = null;
  for (const parts of byField.values()) {
    if (parts.length < 2) {
      continue;
    }
    for (const { column } of columns) {
      if (parts.includes(column)) {
        continue;
      }
      const candidate = share(fit(table, parts, column));
      if (best === null || candidate > best.share) {
        best = { parts, total: column, share: candidate };
      }
    }
  }
  return best === null ? { parts: [], total: null } : { parts: best.parts, total: best.total };
}

function option(result: Fit, sumName: string, totalName: string): EChartsOption {
  const values = result.points.flatMap(([sum, total]) => [sum, total]);
  const low = Math.min(...values);
  const high = Math.max(...values);
  return {
    grid: { left: 70, right: 30, top: 20, bottom: 50 },
    tooltip: {
      ...tooltipLook(),
      trigger: "item",
      formatter: (item) => {
        const [sum, total, row] = (Array.isArray(item) ? item[0].value : item.value) as number[];
        return `Sum of the parts: ${formatValue(sum)}<br>Total: ${formatValue(total)}<br>Message row ${row}`;
      },
    },
    xAxis: { type: "value", scale: true, ...axisLook(sumName), nameGap: 30 },
    yAxis: { type: "value", scale: true, ...axisLook(totalName), nameGap: 50 },
    series: [
      {
        type: "line",
        data: [
          [low, low],
          [high, high],
        ],
        symbol: "none",
        silent: true,
        lineStyle: { color: CHART.muted, width: 1.5, type: [6, 4] },
        endLabel: { show: true, formatter: "sum = total", ...CHART_TEXT, offset: [-70, -10] },
        tooltip: { show: false },
      },
      {
        type: "scatter",
        data: result.points,
        symbolSize: 7,
        itemStyle: { color: CHART.accent, opacity: 0.7 },
        progressive: 4000,
      },
    ],
  };
}

interface SumEvidenceProps {
  fields: Field[];
  table: Table;
}

/** The first main proof: values that add up to another value in the same record. */
export function SumEvidence({ fields, table }: SumEvidenceProps) {
  const columns = useMemo(() => valueColumns(fields, table), [fields, table]);
  const start = useMemo(() => startingPick(columns, table), [columns, table]);
  const [parts, setParts] = useState<string[] | null>(null);
  const [total, setTotal] = useState<string | null>(null);
  const pickedParts = parts ?? start.parts;
  const pickedTotal = total ?? start.total;
  const result = useMemo(
    () => (pickedParts.length >= 2 && pickedTotal !== null ? fit(table, pickedParts, pickedTotal) : null),
    [table, pickedParts, pickedTotal],
  );
  const labels = new Map(columns.map(({ column, label }) => [column, label]));
  const shown = new Set(pickedTotal === null ? pickedParts : [...pickedParts, pickedTotal]);
  const shownFields = [...new Set(columns.filter(({ column }) => shown.has(column)).map(({ field }) => field))];
  const choices = columns.map(({ column }) => ({ value: column, label: column }));

  return (
    <Panel
      title="Evidence: parts that add up"
      note="A battery pack is the sum of its cells. Each dot is one record: the sum of the parts against the total. Dots on the dashed line add up."
    >
      {columns.length < 3 ? (
        <EmptyState>This result has fewer than three decoded values, so nothing can add up.</EmptyState>
      ) : (
        <>
          <div className="mb-4 space-y-2">
            <Choice label="Parts" options={choices} values={pickedParts} onChange={setParts} />
            {pickedTotal !== null && (
              <Select
                label="Total"
                value={pickedTotal}
                options={choices.filter((choice) => !pickedParts.includes(choice.value))}
                onChange={setTotal}
              />
            )}
          </div>
          {result === null || pickedTotal === null ? (
            <EmptyState title="Nothing picked">Pick at least two parts and a total.</EmptyState>
          ) : result.points.length === 0 ? (
            <EmptyState>No record holds all of these values.</EmptyState>
          ) : (
            <>
              <IndependenceNote fields={shownFields} />
              <p className="mb-2 text-sm">
                In <strong>{formatCount(result.equal)}</strong> of {formatCount(result.points.length)} records the
                parts add up to the total within 1 %. Largest difference: {formatValue(result.largestDifference)}.
                Duplicates are left out.
              </p>
              <Chart
                label={`Sum of ${pickedParts.join(" and ")} against ${pickedTotal}, one dot per record`}
                option={option(
                  result,
                  `Sum of ${pickedParts.join(" + ")}`,
                  labels.get(pickedTotal) ?? pickedTotal,
                )}
                height={360}
              />
            </>
          )}
        </>
      )}
    </Panel>
  );
}
