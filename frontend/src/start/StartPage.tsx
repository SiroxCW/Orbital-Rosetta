import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from "react";

import type { Satellite } from "../shared/api";
import { Button, ButtonLink } from "../shared/Button";
import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc, formatUtcLongDay } from "../shared/format";
import { useSatellites, useStatus } from "../shared/hooks";
import { Notice } from "../shared/Notice";
import { PageHeader } from "../shared/PageHeader";
import { Panel } from "../shared/Panel";
import { Progress } from "../shared/Progress";
import { Stat } from "../shared/Stat";
import { ManualTestBadge, StateBadge } from "../shared/StateBadge";

const Globe = lazy(() => import("./Globe"));

// Keep the shortlist and decode controls usable if WebGL cannot start.
class GlobeBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return <EmptyState title="Globe unavailable">Select a satellite from the shortlist.</EmptyState>;
    }
    return (
      <Suspense fallback={<p role="status" className="text-sm text-muted">Loading globe…</p>}>
        {this.props.children}
      </Suspense>
    );
  }
}

/** A result that a person made by hand. It is shown, but it is not this app's work. */
function isManual(satellite: Satellite): boolean {
  return satellite.result?.source === "reference";
}

function SatelliteCard({ satellite, reload }: { satellite: Satellite; reload: () => void }) {
  const { norad, name, message_count, result } = satellite;
  const { status, error, decode } = useStatus(norad);
  const state = status?.state ?? satellite.state;
  // A result made by hand stays on view while the app has no decoded result
  // of its own: also under a run that is going on, failed or found nothing.
  const manual = isManual(satellite);
  const viewable = state === "decoded" || manual;
  const canStart = state === "not_checked" || state === "ready" || state === "failed";

  // The immediate reload can beat the POST, and only the shortlist has result metadata.
  useEffect(() => {
    if (state !== satellite.state) reload();
  }, [state, satellite.state, reload]);

  function start() {
    decode();
    reload();
  }

  return (
    <Panel
      title={name}
      note={`NORAD ${norad}`}
      aside={
        <span className="flex flex-wrap justify-end gap-2">
          {manual && state === "decoded" && <ManualTestBadge />}
          <StateBadge state={state} />
        </span>
      }
    >
      <div className="space-y-4 text-sm wrap-anywhere" aria-live="polite">
        <dl className="space-y-2">
          <div className="flex justify-between gap-2">
            <dt className="text-muted">Messages</dt>
            <dd>{formatCount(message_count)}</dd>
          </div>
          {viewable && result && (
            <>
              <div className="flex justify-between gap-2">
                <dt className="text-muted">Source</dt>
                <dd>{result.source}</dd>
              </div>
              <div className="flex flex-wrap justify-between gap-2">
                <dt className="text-muted">Generated</dt>
                <dd><time dateTime={result.generated}>{formatUtc(result.generated)}</time></dd>
              </div>
            </>
          )}
        </dl>
        {error && <ErrorNote>{error}</ErrorNote>}
        {state === "running" && status && <Progress status={status} />}
        {state === "failed" && status?.message && <ErrorNote>{status.message}</ErrorNote>}
        {state === "not_decodable" && (
          <div>
            <p className="font-semibold">Nothing to decode</p>
            {status?.message && <p className="mt-1 text-muted">{status.message}</p>}
          </div>
        )}
        {manual && result && (
          <Notice title={`Manual test from ${formatUtcLongDay(result.generated)}`}>
            Made by hand, not by a run of this app.
          </Notice>
        )}
        <div className="flex flex-wrap gap-2">
          {canStart && (
            <Button variant="primary" onClick={start} disabled={!status && !error}>
              {state === "failed" ? "Try again" : "Decode"}
            </Button>
          )}
          {viewable && (
            <ButtonLink variant={canStart ? "secondary" : "primary"} to={`/satellite/${norad}`}>
              View data
            </ButtonLink>
          )}
          {state === "not_decodable" && !viewable && (
            <ButtonLink to={`/satellite/${norad}`}>View messages</ButtonLink>
          )}
        </div>
      </div>
    </Panel>
  );
}

export function matchingSatellites(satellites: Satellite[], query: string) {
  const term = query.trim().toLowerCase().replace(/^norad\s+/, "");
  return satellites.filter(({ name, norad }) =>
    name.toLowerCase().includes(term) || String(norad).includes(term)
  );
}

export function StartPage() {
  const { list, error, reload } = useSatellites();
  const [selected, setSelected] = useState<number>();
  const [query, setQuery] = useState("");
  const satellites = list?.satellites ?? [];
  const matches = satellites.length > 1 ? matchingSatellites(satellites, query) : satellites;
  function select(norad: number) {
    setSelected(norad);
    setQuery("");
  }
  const current = satellites.find((satellite) => satellite.norad === selected) ?? satellites[0];
  const decoded = list
    ? satellites.filter((satellite) => satellite.state === "decoded" && !isManual(satellite)).length
    : null;
  const source = "SatNOGS · 15 December 2026";
  return (
    <>
      <PageHeader title="Satellites" subtitle="Choose a satellite to explore its orbit, decode messages or inspect results." />
      <div className="mb-6 grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-3 [&>div]:rounded-none [&>div]:border-0 max-sm:[&>div]:p-3">
        <Stat value={formatCount(1764)} label="Sending messages" note={source} />
        <Stat value={formatCount(210)} label="Already readable" note={source} />
        <Stat value={formatCount(decoded)} label="Decoded by Orbital Rosetta" note="Current shortlist" />
      </div>
      {error && (
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <ErrorNote>{error}</ErrorNote>
          <Button onClick={reload}>Reload shortlist</Button>
        </div>
      )}
      <div className={current ? "grid items-start gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]" : ""}>
        <div className="min-w-0 space-y-4">
          <Panel title="Shortlist" aside={list && (
            <span role="status" className="text-sm tabular-nums text-muted">
              {query && `${formatCount(matches.length)} of `}{formatCount(satellites.length)}
            </span>
          )}>
            {!list && !error && <p role="status" className="text-sm text-muted">Loading shortlist…</p>}
            {!current && (list || error) && (
              <EmptyState>{error ? "The shortlist is unavailable." : "No satellites are on the shortlist."}</EmptyState>
            )}
            {satellites.length > 1 && (
              <input
                type="search"
                aria-label="Find a satellite by name or NORAD ID"
                placeholder="Search by name or NORAD ID"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.nativeEvent.isComposing) return;
                  if (event.key === "Enter" && matches.length) select(matches[0].norad);
                  if (event.key === "Escape") setQuery("");
                }}
                className="mb-3 w-full rounded-md border border-axis bg-page px-3 py-2 text-sm text-ink placeholder:text-muted focus-visible:outline-accent"
              />
            )}
            {current && !matches.length && <p className="text-sm text-muted">No matches. Try a different name or NORAD ID.</p>}
            <ul className="max-h-56 divide-y divide-line overflow-y-auto md:max-h-80">
              {matches.map((satellite) => (
                <li key={satellite.norad}>
                  <button
                    type="button"
                    aria-pressed={satellite.norad === current?.norad}
                    className="flex w-full cursor-pointer flex-wrap items-center justify-between gap-2 border-l-2 border-transparent px-3 py-3 text-left text-sm text-ink hover:bg-raised focus-visible:-outline-offset-2 focus-visible:outline-accent aria-pressed:border-accent aria-pressed:bg-raised motion-safe:transition-colors"
                    onClick={() => select(satellite.norad)}
                  >
                    <span className="wrap-anywhere">
                      <span className="block font-semibold">{satellite.name}</span>
                      <span className="text-xs text-muted">NORAD {satellite.norad}</span>
                    </span>
                    <span className="flex flex-wrap justify-end gap-2">
                      {isManual(satellite) && satellite.state === "decoded" && <ManualTestBadge />}
                      <StateBadge state={satellite.state} />
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          {current && <SatelliteCard key={current.norad} satellite={current} reload={reload} />}
        </div>
        {current && (
          <Panel title="Satellite positions">
            {satellites.some((satellite) => satellite.tle) ? (
              <GlobeBoundary>
                <Globe satellites={satellites} selected={current.norad} select={select} />
              </GlobeBoundary>
            ) : (
              <EmptyState>No orbit records are available for the shortlist.</EmptyState>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}
