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
    <div className="counter">
      <p className="readout">{value}</p>
      <p className="counter-label">{label}</p>
      {note !== undefined && <p className="counter-source">{note}</p>}
    </div>
  );
}
