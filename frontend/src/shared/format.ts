// How times and numbers are written everywhere in the app.

const UTC_TIME = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(:\d{2})?Z?$/;

/**
 * "2026-12-18T13:05:00Z" or "2026-12-18 13:05:00" becomes "2026-12-18 13:05 UTC".
 * Every time in this app is UTC and says so. Null becomes "unknown".
 */
export function formatUtc(time: string | null): string {
  if (time === null) {
    return "unknown";
  }
  const parts = UTC_TIME.exec(time);
  if (parts === null) {
    throw new Error(`"${time}" is not a UTC time of the contract.`);
  }
  return `${parts[1]} ${parts[2]} UTC`;
}

/** The day of a UTC time: "2026-12-18". Null becomes "unknown". */
export function formatUtcDay(time: string | null): string {
  return time === null ? "unknown" : formatUtc(time).slice(0, 10);
}

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

/** The day of a UTC time in words, for a sentence: "16 December 2026". */
export function formatUtcLongDay(time: string): string {
  const [year, month, day] = formatUtc(time).slice(0, 10).split("-").map(Number);
  return `${day} ${MONTHS[month - 1]} ${year}`;
}

/** 25330 becomes "25,330". Null becomes "unknown". */
export function formatCount(count: number | null): string {
  return count === null ? "unknown" : count.toLocaleString("en-US");
}

/** 1 and "duplicate" become "1 duplicate", 3 becomes "3 duplicates". */
export function formatAmount(count: number, thing: string): string {
  return `${formatCount(count)} ${thing}${count === 1 ? "" : "s"}`;
}

/** A measured value with at most `digits` decimals: 7412.123 becomes "7,412.12". */
export function formatValue(value: number, digits = 2): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: digits });
}

/**
 * A UTC time of the contract ("2026-12-18T13:05:00Z" or "2026-12-18 13:05:00")
 * as milliseconds, for chart axes.
 */
export function utcMillis(time: string): number {
  const millis = Date.parse(`${time.replace(" ", "T").replace(/Z$/, "")}Z`);
  if (Number.isNaN(millis)) {
    throw new Error(`"${time}" is not a UTC time of the contract.`);
  }
  return millis;
}
