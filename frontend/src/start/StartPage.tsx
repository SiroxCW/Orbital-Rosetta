import { Component, lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from "react";

import { Button, ButtonLink } from "../shared/Button";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc, formatUtcLongDay } from "../shared/format";
import { Notice } from "../shared/Notice";
import { Progress } from "../shared/Progress";
import { ManualTestBadge, Spinner, StateBadge } from "../shared/StateBadge";
import { loadShortlist, track, type Entry } from "./satellites";

const Globe = lazy(() => import("./Globe"));

// Keep the shortlist and decode controls usable if WebGL cannot start.
class GlobeBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return <p className="text-sm text-muted">Globe unavailable. Select a satellite from the list.</p>;
    }
    const loading = (
      <p role="status" className="text-sm text-muted">
        Loading globe…
      </p>
    );
    return <Suspense fallback={loading}>{this.props.children}</Suspense>;
  }
}

/** A result that a person made by hand. It is shown, but it is not this app's work. */
function isManual(entry: Entry): boolean {
  return entry.result?.source === "reference";
}

export function Counters({ entries }: { entries: Entry[] }) {
  const decoded = entries.filter((entry) => entry.state === "decoded" && !isManual(entry)).length;
  return (
    <header>
      <dl className="grid gap-3 sm:grid-cols-3">
        {[
          ["Satellites sending messages", "1,764"],
          ["Already readable", "210"],
          ["Decoded by Orbital Rosetta", entries.length ? String(decoded) : "—"],
        ].map(([label, value]) => (
          <div key={label} className="flex flex-col-reverse justify-end gap-1 rounded-lg border border-line bg-surface p-5">
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="text-3xl font-semibold sm:text-4xl">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-sm text-muted">
        Sending and readable counts:{" "}
        <a className="text-accent underline" href="https://db.satnogs.org/stats/">
          SatNOGS
        </a>
        {" · "}15 December 2026
      </p>
    </header>
  );
}

/** Who made the result that "View data" opens, and when. */
function Provenance({ entry }: { entry: Entry }) {
  const { result } = entry;
  if (!result) return null;
  const made = <time dateTime={result.generated}>{formatUtc(result.generated)}</time>;
  if (isManual(entry)) {
    return (
      <p className="rounded-md border border-warning px-3 py-2 text-sm">
        <span className="font-semibold text-warning">
          <span aria-hidden="true">▲ </span>Manual test from {formatUtcLongDay(result.generated)}.
        </span>{" "}
        Made by hand, not by a run of this app. Result made: {made}.
      </p>
    );
  }
  return (
    <p className="text-sm text-muted">
      Decoded by the pipeline of this app. {formatCount(result.field_count)}{" "}
      {result.field_count === 1 ? "field" : "fields"} identified. Result made: {made}.
    </p>
  );
}

export function SatelliteCard({ entry, decode }: { entry: Entry; decode: () => void }) {
  const { norad, name, message_count, state, status, pending, error } = entry;
  return (
    <section aria-live="polite" className="space-y-4 rounded-lg border border-line bg-surface p-5">
      <div>
        <p className="text-sm text-muted">NORAD {norad}</p>
        <h2 className="text-2xl font-semibold wrap-anywhere">{name}</h2>
      </div>
      <dl className="space-y-2 text-sm">
        <div className="flex justify-between gap-2">
          <dt className="text-muted">Messages</dt>
          <dd className="tabular-nums">{message_count?.toLocaleString("en-US") ?? "Unknown"}</dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-muted">State</dt>
          <dd className="flex flex-wrap justify-end gap-2">
            {isManual(entry) && <ManualTestBadge />}
            <StateBadge state={state} />
          </dd>
        </div>
      </dl>
      {state === "running" &&
        (status?.state === "running" ? (
          <Progress status={status} />
        ) : (
          <p role="status" className="flex items-center gap-2 text-sm font-semibold text-accent-strong">
            <Spinner />
            Running
          </p>
        ))}
      {(state === "not_decodable" || state === "failed") && status?.message && (
        <p className="text-sm wrap-anywhere text-muted">{status.message}</p>
      )}
      {error && <ErrorNote>{error}</ErrorNote>}
      {state === "decoded" && (
        <>
          <Provenance entry={entry} />
          <ButtonLink variant="primary" to={`/satellite/${norad}`}>
            View data
          </ButtonLink>
        </>
      )}
      {(state === "not_checked" || state === "ready" || state === "failed") && (
        <Button variant="primary" disabled={pending} onClick={decode}>
          {state === "failed" ? "Try again" : "Decode"}
        </Button>
      )}
    </section>
  );
}

export function StartPage() {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [illustrative, setIllustrative] = useState(false);
  const [selected, select] = useState<number>();
  const [requests] = useState(() => new Map<number, AbortController>());

  const follow = useCallback((entry: Entry, decode: boolean) => {
    const { norad } = entry;
    requests.get(norad)?.abort();
    const controller = new AbortController();
    requests.set(norad, controller);
    void track(entry, decode, controller.signal, (change) => {
      setEntries((rows) => rows.map((row) => row.norad === norad ? { ...row, ...change } : row));
    });
  }, [requests]);

  useEffect(() => {
    const controller = new AbortController();
    loadShortlist(controller.signal).then(({ satellites, illustrative }) => {
      if (controller.signal.aborted) return;
      setEntries(satellites);
      setIllustrative(illustrative);
      select(satellites[0].norad);
      for (const entry of satellites) {
        if (["running", "failed", "not_decodable"].includes(entry.state)) follow(entry, false);
      }
    });
    return () => {
      controller.abort();
      requests.forEach((controller) => controller.abort());
      requests.clear();
    };
  }, [follow, requests]);

  const current = entries.find((entry) => entry.norad === selected);
  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <Counters entries={entries} />
      {illustrative && (
        <Notice title="Illustrative example data">
          Live shortlist unavailable. The satellites below are made-up examples, not real results.
        </Notice>
      )}
      <div className="grid items-start gap-6 border-t border-line pt-6 md:grid-cols-2 lg:grid-cols-[1fr_1.35fr_1fr]">
        <section className="min-w-0 md:row-span-2">
          <h1 className="mb-3 text-2xl font-semibold">Satellites</h1>
          {!entries.length && (
            <p role="status" className="text-sm text-muted">
              Loading shortlist…
            </p>
          )}
          <ul className="space-y-2">
            {entries.map((entry) => (
              <li key={entry.norad}>
                <button
                  type="button"
                  aria-pressed={entry.norad === selected}
                  className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg border border-line bg-surface px-4 py-3 text-left transition-colors hover:bg-raised aria-pressed:border-accent aria-pressed:bg-raised"
                  onClick={() => select(entry.norad)}
                >
                  <span className="wrap-anywhere">
                    <span className="block font-semibold">{entry.name}</span>
                    <span className="text-sm text-muted">NORAD {entry.norad}</span>
                  </span>
                  <span className="flex shrink-0 flex-col items-end gap-1">
                    <StateBadge state={entry.state} />
                    {isManual(entry) && <ManualTestBadge />}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
        {current && (
          <>
            <div className="order-first min-w-0 md:order-none">
              <GlobeBoundary>
                <Globe satellites={entries} selected={current.norad} select={select} />
              </GlobeBoundary>
            </div>
            <SatelliteCard entry={current} decode={() => follow(current, true)} />
          </>
        )}
      </div>
    </div>
  );
}
