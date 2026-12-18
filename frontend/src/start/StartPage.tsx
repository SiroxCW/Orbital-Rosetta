import { lazy, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import type { Satellite } from "../shared/api";
import { Button, ButtonLink } from "../shared/Button";
import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc, formatUtcLongDay } from "../shared/format";
import { GlobeBoundary } from "../shared/GlobeBoundary";
import { useSatellites, useStatus } from "../shared/hooks";
import { Notice } from "../shared/Notice";
import { PageHeader } from "../shared/PageHeader";
import { Progress } from "../shared/Progress";
import { Stat } from "../shared/Stat";
import { ManualTestBadge, StateBadge } from "../shared/StateBadge";

const Globe = lazy(() => import("./Globe"));
const SatelliteScene = lazy(() => import("./SatelliteScene"));

/** A result that a person made by hand. It is shown, but it is not this app's work. */
function isManual(satellite: Satellite): boolean {
  return satellite.result?.source === "reference";
}

function SatelliteCard({ satellite, reload, next }: { satellite: Satellite; reload: () => void; next?: () => void }) {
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
    <section className="mission py-3">
      <p className="mb-2 font-mono text-xs tracking-widest text-accent-strong">NORAD {norad}</p>
      <PageHeader title={name} />
      <div className="space-y-4 text-sm wrap-anywhere" aria-live="polite">
        <div className="flex flex-wrap items-center gap-3">
          {manual && state === "decoded" && <ManualTestBadge />}
          <StateBadge state={state} />
          <dl className="flex items-center gap-1.5 text-muted">
            <dt className="order-last">messages</dt>
            <dd className="text-ink tabular-nums">{formatCount(message_count)}</dd>
          </dl>
          {viewable && result && <span className="text-muted">· {formatCount(result.field_count)} fields</span>}
        </div>
        {viewable && result && (
          <p className="text-xs text-muted">
            <span className="capitalize">{result.source}</span> · <time dateTime={result.generated}>{formatUtc(result.generated)}</time>
          </p>
        )}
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
              View details →
            </ButtonLink>
          )}
          {state === "not_decodable" && !viewable && (
            <ButtonLink to={`/satellite/${norad}`}>View messages</ButtonLink>
          )}
          {next && <button type="button" className="px-4 py-2 font-medium hover:text-accent-strong" onClick={next}>Next satellite →</button>}
        </div>
      </div>
    </section>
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
  const [viewer, setViewer] = useState<"model" | "orbit" | null>(null);
  const satellites = list?.satellites ?? [];
  const hasOrbit = satellites.some((satellite) => satellite.tle);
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
      {!current && <PageHeader title="Satellites" />}
      {error && (
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <ErrorNote>{error}</ErrorNote>
          <Button onClick={reload}>Reload shortlist</Button>
        </div>
      )}
      <div className={current ? `flight-deck grid items-center gap-x-6 ${viewer ? "md:grid-cols-[minmax(0,4fr)_minmax(0,6fr)]" : "md:grid-cols-[minmax(0,1fr)_auto]"}` : ""}>
        {current && <SatelliteCard key={current.norad} satellite={current} reload={reload}
            next={satellites.length > 1 ? () => select(satellites[(satellites.indexOf(current) + 1) % satellites.length].norad) : undefined} />}
        {current && (
          <section className="min-w-0 py-2" aria-label="Satellite viewer">
            <div className="flex flex-wrap justify-center gap-3 text-sm">
              {(["model", "orbit"] as const).map((mode) => mode === "orbit" && !hasOrbit ? null : (
                <button key={mode} aria-pressed={viewer === mode} onClick={() => setViewer(viewer === mode ? null : mode)}
                  className="rounded-full border border-axis bg-page/60 px-4 py-2 text-ink hover:border-accent aria-pressed:border-accent aria-pressed:text-accent-strong">
                  {mode === "model" ? "3D satellite" : "Orbit forecast"}
                </button>
              ))}
              {viewer && <button className="text-muted" onClick={() => setViewer(null)}>Close</button>}
            </div>
            {viewer && <GlobeBoundary key={viewer}>
              {viewer === "orbit" && hasOrbit ? <Globe satellites={satellites} selected={current.norad} select={select} /> : <SatelliteScene />}
            </GlobeBoundary>}
            {!hasOrbit && <p className="text-center text-sm text-muted">No orbit records are available for the shortlist.</p>}
          </section>
        )}
      </div>
      <section className="mt-5 border-t border-line pt-4">
        <div className="mb-2 flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-semibold">Satellites</h2>
          {list && (
            <span role="status" className="text-sm tabular-nums text-muted">
              {query && `${formatCount(matches.length)} of `}{formatCount(satellites.length)}
            </span>
          )}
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
              className="w-full rounded-md border border-axis bg-page px-3 py-2 text-sm text-ink placeholder:text-muted focus-visible:outline-accent sm:ml-auto sm:w-72"
            />
          )}
          {current && !matches.length && <p className="text-sm text-muted">No matches. Try a different name or NORAD ID.</p>}
        </div>
        <ul className="max-h-[55vh] divide-y divide-line overflow-y-auto">
          {matches.map((satellite) => (
            <li key={satellite.norad} className="flex items-center">
              <button
                type="button"
                aria-pressed={satellite.norad === current?.norad}
                className="flex min-w-0 flex-1 cursor-pointer flex-wrap items-center justify-between gap-2 border-l-2 border-transparent px-3 py-3 text-left text-sm text-ink hover:bg-raised focus-visible:-outline-offset-2 focus-visible:outline-accent aria-pressed:border-accent aria-pressed:bg-raised motion-safe:transition-colors"
                onClick={() => select(satellite.norad)}
              >
                <span className="flex flex-col wrap-anywhere sm:flex-row sm:items-center sm:gap-6">
                  <span className="block font-semibold sm:min-w-44">{satellite.name}</span>
                  <span className="text-xs text-muted">NORAD {satellite.norad}</span>
                  {satellite.message_count !== null && <span className="hidden text-sm text-muted sm:inline">{formatCount(satellite.message_count)} messages</span>}
                </span>
                <span className="flex flex-wrap justify-end gap-2">
                  {isManual(satellite) && satellite.state === "decoded" && <ManualTestBadge />}
                  <StateBadge state={satellite.state} />
                </span>
              </button>
              {(satellite.state === "decoded" || isManual(satellite)) && (
                    <Link to={`/satellite/${satellite.norad}#data`} aria-label={`Measurements for ${satellite.name}`}
                      className="hidden px-3 py-3 text-sm text-orchid hover:underline sm:inline">Measurements</Link>
                  )}
                  {(satellite.state === "decoded" || isManual(satellite)) && (
                <Link to={`/satellite/${satellite.norad}`} aria-label={`Details for ${satellite.name}`}
                  className="px-3 py-3 text-sm whitespace-nowrap text-accent-strong hover:underline focus-visible:-outline-offset-2">
                  Details →
                </Link>
              )}
            </li>
          ))}
        </ul>
      </section>
      <div className="mission-counts mt-6 grid border-t border-line sm:grid-cols-3 [&>div]:border-0 [&>div]:bg-transparent max-sm:[&>div]:p-3">
        <Stat value={formatCount(1764)} label="Sending messages" note={source} />
        <Stat value={formatCount(210)} label="Already readable" note={source} />
        <Stat value={formatCount(decoded)} label="Decoded by Orbital Rosetta" note="Current shortlist" />
      </div>
    </>
  );
}
