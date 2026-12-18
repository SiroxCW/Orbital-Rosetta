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

function cells(table: Table, column: string): Cell[] {
  const found = table.columns[column];
  if (found === undefined) {
    throw new Error(`decoded.csv has no column "${column}".`);
  }
  return found;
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
      const name = field.columns.length > 1 ? `${field.name}: ${column}` : field.name;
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
