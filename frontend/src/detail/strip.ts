// The records that carry one value, laid out for the plot below the replay map.

import { utcMillis } from "../shared/format";
import type { Table } from "./api";
import { bulkRange, numberAt, textAt } from "./records";
import { recordsOf } from "./sunlight";
import type { LiveRows } from "./sunlight";

/** At most this many records are drawn at once. With more, the plot moves along with the replay. */
export const WINDOW = 600;

/** The live records that carry one value, oldest first. */
export interface Strip {
  count: number;
  time: number[];
  timeText: string[];
  value: (number | null)[];
  light: (string | null)[];
  frameRow: (number | null)[];
  /** Stretches of records that were received in Earth's shadow: first and last position. */
  shadow: [number, number][];
  /** The range of values that is drawn. Null when no record has a value. */
  range: [number, number] | null;
  outside: number;
}

export function readStrip(table: Table, column: string, live: LiveRows): Strip {
  const records = recordsOf(table, column, live)
    .map((record) => {
      const timeText = textAt(table, "frame_utc", record.row) ?? "";
      return { ...record, timeText, time: utcMillis(timeText) };
    })
    .sort((left, right) => left.time - right.time);
  const shadow: [number, number][] = [];
  records.forEach((record, position) => {
    if (record.light !== "eclipse") {
      return;
    }
    const last = shadow[shadow.length - 1];
    if (last !== undefined && last[1] === position - 1) {
      last[1] = position;
    } else {
      shadow.push([position, position]);
    }
  });
  const values = records.flatMap((record) => (record.value === null ? [] : [record.value]));
  const range = bulkRange(values);
  return {
    count: records.length,
    time: records.map((record) => record.time),
    timeText: records.map((record) => record.timeText),
    value: records.map((record) => record.value),
    light: records.map((record) => record.light),
    frameRow: records.map((record) => numberAt(table, "frame_row", record.row)),
    shadow,
    range,
    outside: range === null ? 0 : values.filter((value) => value < range[0] || value > range[1]).length,
  };
}

/** The last record that was received at or before `time`. -1 when all are later. */
export function positionAt(strip: Strip, time: number): number {
  let low = 0;
  let high = strip.count;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (strip.time[middle] <= time) {
      low = middle + 1;
    } else {
      high = middle;
    }
  }
  return low - 1;
}

/** The first record that is drawn: all of them, or the stretch around the chosen moment. */
export function windowStart(strip: Strip, position: number): number {
  if (strip.count <= WINDOW) {
    return 0;
  }
  return Math.max(0, Math.min(strip.count - WINDOW, position - WINDOW / 2));
}
