// Which decoded values change between sunlight and Earth's shadow.
//
// Only live records count: they were measured when they were received, so
// the lighting at reception is the lighting at the moment of measurement.

import type { Field, Table } from "./api";
import { illumination, isDuplicate, isLive, numberAt, textAt, timeIsChecked } from "./records";
import type { Illumination, ValueColumn } from "./records";

/** The live records with a checked receive time, each transmission once. */
export interface LiveRows {
  rows: number[];
  light: (Illumination | null)[];
  /** What each row is a record of. A message without records counts as one kind. */
  kind: (string | null)[];
}

export function liveRows(table: Table): LiveRows {
  const live: LiveRows = { rows: [], light: [], kind: [] };
  for (let row = 0; row < table.row_count; row += 1) {
    if (isDuplicate(table, row) || !isLive(table, row) || !timeIsChecked(table, row)) {
      continue;
    }
    live.rows.push(row);
    live.light.push(illumination(table, row));
    live.kind.push(textAt(table, "record_type", row) ?? textAt(table, "frame_type", row));
  }
  return live;
}

/** One record of the kind that carries a value. `value` is null when its cell is empty. */
export interface LiveRecord {
  row: number;
  value: number | null;
  light: Illumination | null;
}

/**
 * The live records that could carry this value: all of the kinds in which
 * the value occurs. A sensor that gives no reading in the dark leaves an
 * empty cell there, and that is part of the picture.
 */
export function recordsOf(table: Table, column: string, live: LiveRows): LiveRecord[] {
  const kinds = new Set<string | null>();
  live.rows.forEach((row, index) => {
    if (numberAt(table, column, row) !== null) {
      kinds.add(live.kind[index]);
    }
  });
  const records: LiveRecord[] = [];
  live.rows.forEach((row, index) => {
    if (kinds.has(live.kind[index])) {
      records.push({ row, value: numberAt(table, column, row), light: live.light[index] });
    }
  });
  return records;
}

export interface LightSplit {
  sunlit: number[];
  eclipse: number[];
  /** Records in half shadow. Counted, not compared. */
  penumbra: number;
  /** Records with an empty cell: no value. */
  empty: { sunlit: number; eclipse: number };
}

export function splitByLight(records: LiveRecord[]): LightSplit {
  const split: LightSplit = { sunlit: [], eclipse: [], penumbra: 0, empty: { sunlit: 0, eclipse: 0 } };
  for (const { value, light } of records) {
    if (light === "penumbra") {
      split.penumbra += 1;
    } else if (light === "sunlit" || light === "eclipse") {
      if (value === null) {
        split.empty[light] += 1;
      } else {
        split[light].push(value);
      }
    }
  }
  return split;
}

/** A comparison needs at least this many records in sunlight and in shadow. */
const ENOUGH = 5;

/**
 * How well the lighting can be told from the value, from 0 (not at all) to
 * 1 (always). It is the chance that a record in sunlight is higher than one
 * in shadow, or lower, whichever is more common, stretched to 0..1. A record
 * without a value counts as lower than every value. Null when there are too
 * few records to compare.
 */
export function lightEffect(split: LightSplit): number | null {
  const sunlitCount = split.sunlit.length + split.empty.sunlit;
  const eclipseCount = split.eclipse.length + split.empty.eclipse;
  if (sunlitCount < ENOUGH || eclipseCount < ENOUGH) {
    return null;
  }
  const shadow = [...split.eclipse].sort((left, right) => left - right);
  // For each record in sunlight: how many records in shadow are lower, and how many are equal.
  const firstNotBelow = (value: number) => {
    let low = 0;
    let high = shadow.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (shadow[middle] < value) {
        low = middle + 1;
      } else {
        high = middle;
      }
    }
    return low;
  };
  let wins = 0;
  for (const value of split.sunlit) {
    const below = firstNotBelow(value);
    let equal = 0;
    while (below + equal < shadow.length && shadow[below + equal] === value) {
      equal += 1;
    }
    wins += split.empty.eclipse + below + equal / 2;
  }
  // A record without a value in sunlight ties with those without a value in shadow.
  wins += (split.empty.sunlit * split.empty.eclipse) / 2;
  return Math.abs((2 * wins) / (sunlitCount * eclipseCount) - 1);
}

const LEVELS = ["none", "low", "medium", "high"];

/** 0 for none up to 3 for high (contracts/README.md, fields.json, `confidence`). */
export function confidenceRank(confidence: string): number {
  return Math.max(
    0,
    LEVELS.findIndex((level) => confidence.startsWith(level)),
  );
}

// Evidence that was also used to fit a field is worth less as a proof (AGENTS.md, section 5).
const INDEPENDENCE: Record<Field["independent"], number> = { yes: 2, partly: 1, no: 0 };

/**
 * From this effect on, a value counts as changing between sunlight and
 * shadow: of 100 pairs of one record in sunlight and one in shadow, the one
 * in sunlight is the higher in 85, or the lower in 85. Below that, the page
 * would show as a proof what is only a tendency.
 */
const CLEAR_EFFECT = 0.7;

export interface SunlightColumn {
  info: ValueColumn;
  effect: number;
}

/**
 * The values that change between sunlight and shadow, the best supported
 * first: by the confidence the result gives the field, then by how
 * independent its evidence is, then by how clearly the value changes.
 */
export function sunlightColumns(columns: ValueColumn[], table: Table, live: LiveRows): SunlightColumn[] {
  const found: SunlightColumn[] = [];
  for (const info of columns) {
    const effect = lightEffect(splitByLight(recordsOf(table, info.column, live)));
    if (effect !== null && effect >= CLEAR_EFFECT) {
      found.push({ info, effect });
    }
  }
  return found.sort(
    (left, right) =>
      confidenceRank(right.info.field.confidence) - confidenceRank(left.info.field.confidence) ||
      INDEPENDENCE[right.info.field.independent] - INDEPENDENCE[left.info.field.independent] ||
      right.effect - left.effect,
  );
}

// Use declared units only. A raw channel or a counter can track the light
// perfectly without telling the viewer how a physical quantity changes.
const REPLAY_UNITS = new Set(["mV", "V", "mA", "A", "°C", "degC", "K", "mAh", "Ah", "mW", "W", "nT", "µT", "T"]);

export function replayDefault(columns: ValueColumn[], table: Table, live: LiveRows): string | null {
  const physical = columns.filter(({ field }) => REPLAY_UNITS.has(field.unit.trim()));
  if (physical.length === 0) {
    return sunlightColumns(columns, table, live)[0]?.info.column ?? columns[0]?.column ?? null;
  }

  let best = physical[0].column;
  let strongest = -1;
  for (const { column } of physical) {
    const effect = lightEffect(splitByLight(recordsOf(table, column, live)));
    if (effect !== null && effect > strongest) {
      best = column;
      strongest = effect;
    }
  }
  return best;
}
