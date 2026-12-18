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
import { bulkRange, fieldLabel, isDuplicate, isWithin, numberAt, valueColumns } from "./records";
import type { ValueColumn } from "./records";

/** How far the sum may be from the total and still count as equal: 1 %. */
const TOLERANCE = 0.01;
/**
 * The panel is shown when the parts add up in at least this share of the
 * records. Below that there is nothing here that proves anything.
 */
const HOLDS = 0.9;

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
    // Most records are of a different message type. Skip those before collecting the parts.
    const totalValue = numberAt(table, total, row);
    if (totalValue === null || isDuplicate(table, row)) {
      continue;
    }
    const partValues = parts.map((part) => numberAt(table, part, row));
    if (partValues.some((value) => value === null)) {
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
function startingPick(columns: ValueColumn[], table: Table): { parts: string[]; total: string | null; share: number } {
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
  return best === null ? { parts: [], total: null, share: 0 } : best;
}

interface View {
  points: [number, number, number][];
  range: [number, number];
  /** Records that lie far outside the range and are not drawn. */
  outside: number;
}

/** The part of the records the chart draws: the bulk, without a few far-off ones. */
function view(result: Fit): View | null {
  const range = bulkRange(result.points.flatMap(([sum, total]) => [sum, total]));
  if (range === null) {
    return null;
  }
  const points = result.points.filter(([sum, total]) => isWithin(sum, range) && isWithin(total, range));
  return { points, range, outside: result.points.length - points.length };
}

function option(shown: View, sumName: string, totalName: string): EChartsOption {
  const [low, high] = shown.range;
  return {
    grid: { left: 80, right: 30, top: 20, bottom: 50 },
    tooltip: {
      ...tooltipLook(),
      trigger: "item",
      formatter: (item) => {
        const [sum, total, row] = (Array.isArray(item) ? item[0].value : item.value) as number[];
        return `Sum of the parts: ${formatValue(sum)}<br>Total: ${formatValue(total)}<br>Message row ${row}`;
      },
    },
    xAxis: { type: "value", min: low, max: high, ...axisLook(sumName.length > 58 ? "Sum of selected parts" : sumName), nameGap: 30 },
    yAxis: { type: "value", min: low, max: high, ...axisLook(totalName.length > 25 ? "Selected total" : totalName), nameGap: 58 },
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
        data: shown.points,
        symbolSize: 5,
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

/**
 * The first main proof: values that add up to another value in the same
 * record. When the result holds no such values, the panel is not shown.
 */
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
  const shown = useMemo(() => (result === null ? null : view(result)), [result]);
  const labels = new Map(columns.map(({ column, label }) => [column, label]));
  const partsField = fields.find((field) =>
    field.columns.length === pickedParts.length && field.columns.every((column) => pickedParts.includes(column)),
  );
  const sumName = partsField
    ? `Sum of ${fieldLabel(partsField, fields)}${partsField.unit ? ` (${partsField.unit})` : ""}`
    : `Sum of ${pickedParts.join(" + ")}`;
  const choices = columns.map(({ column, label }) => ({ value: column, label }));

  if (start.total === null || start.share < HOLDS) {
    return null;
  }

  return (
    <Panel id="sum" title="Parts and total">
      {result === null || pickedTotal === null ? (
        <EmptyState title="Nothing picked">Pick at least two parts and a total.</EmptyState>
      ) : shown === null ? (
        <EmptyState title="Nothing to compare">No record holds all of these values.</EmptyState>
      ) : (
        <>
          <IndependenceNote fields={fields} columns={[...pickedParts, pickedTotal]} />
          <p className="evidence-count text-sm">
            <strong>{formatCount(result.equal)} / {formatCount(result.points.length)}</strong>{" "}
            records match the total within 1%.
          </p>
          <Chart
            label={`${sumName} against ${labels.get(pickedTotal) ?? pickedTotal}, one dot per record`}
            option={option(shown, sumName, labels.get(pickedTotal) ?? pickedTotal)}
            height="clamp(235px, 34vh, 410px)"
          />
          <p className="text-sm">
            Each dot is a record. Agreement along the dashed line supports the byte positions and scale.
          </p>
          <p className="mt-2 text-xs text-muted">
            Largest difference <span className="font-mono">{formatValue(result.largestDifference)}</span>. Duplicates excluded.
            {shown.outside > 0 &&
              ` ${formatCount(shown.outside)} out-of-range ${shown.outside === 1 ? "record" : "records"} counted but omitted from the plot.`}
          </p>
        </>
      )}
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-muted hover:text-ink">Try other values</summary>
        <div className="mt-3 space-y-2">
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
      </details>
    </Panel>
  );
}
