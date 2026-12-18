// Reads the decoded table (decoded.csv as one list per column) for the charts.

import type { Cell, Field, Table } from "./api";

/** A column of decoded.csv that holds the numbers of a field. */
export interface ValueColumn {
  column: string;
  field: Field;
  /** For axis titles and pickers: the name of the field, and the column when the field has several. */
  label: string;
}

export type Illumination = "sunlit" | "penumbra" | "eclipse";

/**
 * Whether the result says what a field means. It does not when the
 * confidence is "none", or when the name says that the meaning is unknown
 * (contracts/README.md, section 4, fields.json).
 */
export function meaningIsKnown(field: Field): boolean {
  return !field.confidence.startsWith("none") && !/\bunknown\b/i.test(field.name);
}

function cells(table: Table, column: string): Cell[] {
  const found = table.columns[column];
  if (found === undefined) {
    throw new Error(`decoded.csv has no column "${column}".`);
  }
  return found;
}

/** Keep the declared record names intact. Several message types can share a single plotted column. */
export function fieldLabel(field: Field, fields: Field[], column?: string): string {
  const matching = fields.filter((candidate) => candidate.name === field.name);
  if (matching.length < 2) return field.name;
  if (column === undefined) return `${field.name} · ${field.record}`;
  const records = matching.filter((candidate) => candidate.columns.includes(column)).map((candidate) => candidate.record);
  return `${field.name} · ${[...new Set(records)].join(" / ")}`;
}

/** Every column that fields.json names and that holds at least one number. */
export function valueColumns(fields: Field[], table: Table): ValueColumn[] {
  const result: ValueColumn[] = [];
  const seen = new Set<string>();
  for (const field of fields) {
    for (const column of field.columns) {
      const values = table.columns[column];
      // Two fields may share a column. It is listed once, under the first.
      if (values === undefined || seen.has(column) || !values.some((value) => typeof value === "number")) {
        continue;
      }
      seen.add(column);
      const label = fieldLabel(field, fields, column);
      const name = field.columns.length > 1 ? `${label} · ${column}` : label;
      result.push({ column, field, label: field.unit === "" ? name : `${name} (${field.unit})` });
    }
  }
  return result;
}

export function numberAt(table: Table, column: string, row: number): number | null {
  const value = cells(table, column)[row];
  return typeof value === "number" ? value : null;
}

export function textAt(table: Table, column: string, row: number): string | null {
  const value = cells(table, column)[row];
  return value === null || value === undefined ? null : String(value);
}

/** The same transmission heard by a second station. Counted once. */
export function isDuplicate(table: Table, row: number): boolean {
  return numberAt(table, "duplicate", row) === 1;
}

/**
 * A live record was measured when it was received. A stored record carries
 * its own clock, so the lighting at reception says nothing about it.
 */
export function isLive(table: Table, row: number): boolean {
  return textAt(table, "record_utc", row) === null;
}

/** The time a value belongs to (contracts/README.md, decoded.csv). */
export function valueTime(table: Table, row: number): string {
  const time = textAt(table, "record_utc", row) ?? textAt(table, "frame_utc", row);
  if (time === null) {
    throw new Error(`decoded.csv, row ${row}: frame_utc is empty.`);
  }
  return time;
}

/** The receive time passed the check against the orbit, as it is or corrected. */
export function timeIsChecked(table: Table, row: number): boolean {
  const quality = textAt(table, "time_quality", row);
  return quality === "ok" || (quality !== null && quality.startsWith("fixed_"));
}

/** The satellite was below the horizon: this row's time and position cannot be trusted. */
export function timeIsBad(table: Table, row: number): boolean {
  return textAt(table, "time_quality", row) === "bad";
}

export function illumination(table: Table, row: number): Illumination | null {
  const value = textAt(table, "rx_illum", row);
  return value === "sunlit" || value === "penumbra" || value === "eclipse" ? value : null;
}

export function median(values: number[]): number | null {
  if (values.length === 0) {
    return null;
  }
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

/** The next round number: 1, 2 or 5 times a power of ten. */
export function roundStep(size: number): number {
  const power = 10 ** Math.floor(Math.log10(size));
  const unit = size / power;
  return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power;
}

/**
 * The range a chart is drawn in when a few wild values would squeeze all
 * others into one line: the values without the lowest and the highest 1 %,
 * widened to round numbers. A value just outside that is still taken in, so
 * only what lies far off is cut. Charts say how many values they do not draw.
 */
export function bulkRange(values: number[]): [number, number] | null {
  if (values.length === 0) {
    return null;
  }
  const sorted = [...values].sort((a, b) => a - b);
  const last = sorted.length - 1;
  const low = sorted[Math.floor(0.01 * last)];
  const high = sorted[Math.ceil(0.99 * last)];
  if (low === high) {
    // No bulk to tell from the rest: everything is drawn.
    return sorted[0] === sorted[last] ? [low - 1, high + 1] : [sorted[0], sorted[last]];
  }
  const step = roundStep((high - low) / 5);
  let bottom = Math.floor(low / step) * step;
  let top = Math.ceil(high / step) * step;
  if (sorted[0] >= bottom - step) {
    bottom = Math.floor(sorted[0] / step) * step;
  }
  if (sorted[last] <= top + step) {
    top = Math.ceil(sorted[last] / step) * step;
  }
  return [bottom, top];
}

export function isWithin(value: number, range: [number, number]): boolean {
  return value >= range[0] && value <= range[1];
}
