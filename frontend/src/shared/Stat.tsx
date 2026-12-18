import type { ReactNode } from "react";

interface StatProps {
  /** The number, already written as it should be read. Use formatCount(). */
  value: string;
  /** What is counted. */
  label: string;
  /** Where the number comes from and of which date. */
  note?: ReactNode;
}

/** One large number with what it counts, for the counters on the start page. */
export function Stat({ value, label, note }: StatProps) {
  return (
    <div className="rounded-lg border border-line bg-surface p-5">
      <p className="text-3xl font-semibold tracking-tight">{value}</p>
      <p className="mt-1 text-sm text-ink">{label}</p>
      {note !== undefined && <p className="mt-1 text-xs text-muted">{note}</p>}
    </div>
  );
}
