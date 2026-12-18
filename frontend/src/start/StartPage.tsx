import { Component, lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { loadShortlist, track, type Entry } from "./satellites";

const Globe = lazy(() => import("./Globe"));

// Keep the shortlist and decode controls usable if WebGL cannot start.
class GlobeBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) return <p>Globe unavailable. Select a satellite from the list.</p>;
    return <Suspense fallback={<p role="status">Loading globe…</p>}>{this.props.children}</Suspense>;
  }
}

const labels = {
  not_checked: "Not checked",
  ready: "Ready",
  running: "Running",
  decoded: "Decoded",
  not_decodable: "Not decodable",
  failed: "Failed",
};

export function Counters({ entries }: { entries: Entry[] }) {
  const decoded = entries.filter((entry) => entry.state === "decoded").length;
  return (
    <header>
      <dl className="grid grid-cols-3 gap-3">
        {[
          ["Sending messages", "1,764"],
          ["Already readable", "210"],
          ["Decoded by Orbital Rosetta", entries.length ? String(decoded) : "—"],
        ].map(([label, value]) => (
          <div key={label} className="flex flex-col-reverse justify-end gap-1">
            <dt className="text-sm text-neutral-600">{label}</dt>
            <dd className="text-2xl font-semibold tabular-nums sm:text-4xl">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-sm text-neutral-600">
        Sending and readable counts: <a className="underline" href="https://db.satnogs.org/stats/">SatNOGS</a>
        {" · "}15 December 2026
      </p>
    </header>
  );
}

const action = "inline-block cursor-pointer rounded-lg bg-neutral-900 px-5 py-2 font-semibold text-white disabled:opacity-60";

export function SatelliteCard({ entry, decode }: { entry: Entry; decode: () => void }) {
  const { norad, name, message_count, state, status, result, pending, error } = entry;
  return (
    <section aria-live="polite" className="space-y-4 rounded-xl border border-neutral-200 p-5">
      <div>
        <p className="text-sm text-neutral-600">NORAD {norad}</p>
        <h2 className="text-2xl font-semibold wrap-anywhere">{name}</h2>
      </div>
      <dl className="space-y-2">
        <div className="flex justify-between gap-2">
          <dt>Messages</dt>
          <dd className="tabular-nums">{message_count?.toLocaleString("en-US") ?? "Unknown"}</dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt>State</dt>
          <dd>{labels[state]}</dd>
        </div>
      </dl>
      {state === "running" && (
        <div>
          <progress aria-label="Decoding" className="w-full" />
          <p className="font-semibold">{status?.step_name ?? status?.stage}</p>
        </div>
      )}
      {(state === "running" || state === "not_decodable" || state === "failed") && status?.message && (
        <p className="wrap-anywhere">{status.message}</p>
      )}
      {error && <p role="alert">{error}</p>}
      {state === "decoded" && (
        <>
          {result && (
            <div className="text-sm text-neutral-600">
              <p>Source: {result.source}</p>
              <p>Generated: <time dateTime={result.generated}>{result.generated}</time></p>
            </div>
          )}
          <Link className={action} to={`/satellite/${norad}`}>View data</Link>
        </>
      )}
      {(state === "not_checked" || state === "ready" || state === "failed") && (
        <button className={action} disabled={pending} onClick={decode}>
          {state === "failed" ? "Try again" : "Decode"}
        </button>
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
      {illustrative && <p role="status">Live shortlist unavailable. Showing illustrative example data.</p>}
      <div className="grid items-start gap-6 border-t border-neutral-200 pt-6 md:grid-cols-2 lg:grid-cols-[1fr_1.35fr_1fr]">
        <section className="min-w-0 md:row-span-2">
          <h1 className="mb-3 text-2xl font-semibold">Satellites</h1>
          {!entries.length && <p role="status">Loading shortlist…</p>}
          <ul className="space-y-2">
            {entries.map(({ norad, name, state }) => (
              <li key={norad}>
                <button
                  aria-pressed={norad === selected}
                  className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg border border-neutral-200 px-4 py-3 text-left hover:underline aria-pressed:border-neutral-900 aria-pressed:ring-1"
                  onClick={() => select(norad)}
                >
                  <span className="wrap-anywhere">
                    <span className="block font-semibold">{name}</span>
                    <span className="text-sm text-neutral-600">NORAD {norad}</span>
                  </span>
                  <span className="shrink-0 text-sm">{labels[state]}</span>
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
