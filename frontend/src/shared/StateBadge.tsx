import type { State } from "./api";

interface Look {
  label: string;
  /** A sign besides the colour, so the state can be told without seeing colours. */
  icon: string;
  colour: string;
}

const LOOKS: Record<State, Look> = {
  not_checked: { label: "Not checked", icon: "○", colour: "text-muted border-axis" },
  running: { label: "Running", icon: "", colour: "text-accent-strong border-accent" },
  ready: { label: "Ready to decode", icon: "●", colour: "text-ink border-axis" },
  // A result of the check, not a failure: it gets no warning colour.
  not_decodable: { label: "Nothing to decode", icon: "∅", colour: "text-ink border-axis" },
  decoded: { label: "Decoded", icon: "✓", colour: "text-good border-good" },
  failed: { label: "Failed", icon: "✕", colour: "text-critical border-critical" },
};

/** The words the app uses for the six states. */
export function stateLabel(state: State): string {
  return LOOKS[state].label;
}

/** The state of a satellite as a small label. */
export function StateBadge({ state }: { state: State }) {
  const look = LOOKS[state];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap ${look.colour}`}
    >
      {state === "running" ? <Spinner /> : <span aria-hidden="true">{look.icon}</span>}
      {look.label}
    </span>
  );
}

/**
 * Stands next to the state of a satellite whose result was made by hand
 * and not by a run of this app (`result.source` is "reference").
 */
export function ManualTestBadge() {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-warning px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap text-warning">
      <span aria-hidden="true">▲</span>
      Manual test
    </span>
  );
}

/** A turning ring for "something is in progress". */
export function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-3 animate-spin rounded-full border-2 border-current border-t-transparent"
    />
  );
}
