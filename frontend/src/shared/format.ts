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

/** 25330 becomes "25,330". Null becomes "unknown". */
export function formatCount(count: number | null): string {
  return count === null ? "unknown" : count.toLocaleString("en-US");
}

/** A measured value with at most `digits` decimals: 7412.123 becomes "7,412.12". */
export function formatValue(value: number, digits = 2): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: digits });
}
