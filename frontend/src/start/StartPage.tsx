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
import { ManualTestBadge, StateBadge } from "../shared/StateBadge";

const Globe = lazy(() => import("./Globe"));

// The header of the satellite list and every row share these columns.
const ROW = "grid-cols-[minmax(0,1fr)_auto] gap-x-6 sm:grid-cols-[minmax(0,1fr)_5rem_6rem_11rem]";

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
      <p className="mb-1 text-sm text-muted tabular-nums">NORAD {norad}</p>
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
              View details
            </ButtonLink>
          )}
          {state === "not_decodable" && !viewable && (
            <ButtonLink to={`/satellite/${norad}`}>View messages</ButtonLink>
          )}
          {next && <button type="button" className="px-3 py-2 text-muted hover:text-ink" onClick={next}>Next satellite</button>}
        </div>
      </div>
    </section>
  );
}

function Chapter({ value, text, note }: { value: string; text: string; note: string }) {
  return (
    <div className="grid items-baseline gap-x-10 gap-y-2 border-b border-line py-12 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] md:py-20">
      <p className="text-[clamp(4rem,12vw,10rem)] leading-none font-light tracking-[-0.04em] tabular-nums">{value}</p>
      <div>
        <p className="max-w-xl text-[clamp(1.25rem,2.4vw,2rem)] leading-snug text-ink">{text}</p>
        <p className="mt-3 text-sm text-muted">{note}</p>
      </div>
    </div>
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
      <div className={current ? "grid items-center gap-x-6 md:grid-cols-[minmax(0,4fr)_minmax(0,6fr)]" : ""}>
        {current && <SatelliteCard key={current.norad} satellite={current} reload={reload}
            next={satellites.length > 1 ? () => select(satellites[(satellites.indexOf(current) + 1) % satellites.length].norad) : undefined} />}
        {current && (
          <section className="min-w-0 py-2 text-center text-sm" aria-label="Orbit">
            {hasOrbit ? (
              <GlobeBoundary>
                <Globe satellites={satellites} selected={current.norad} select={select} />
              </GlobeBoundary>
            ) : <p className="text-muted">No orbit records are available for the shortlist.</p>}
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
        <div aria-hidden="true" className={`${ROW} hidden border-b border-line px-3 pb-2 text-xs text-muted sm:mr-48 sm:grid`}>
          <span>Name</span><span>NORAD</span><span className="text-right">Messages</span><span>State</span>
        </div>
        <ul className="max-h-[55vh] divide-y divide-line overflow-y-auto">
          {matches.map((satellite) => (
            <li key={satellite.norad} className="flex items-center">
              <button
                type="button"
                aria-pressed={satellite.norad === current?.norad}
                className={`${ROW} grid min-w-0 flex-1 cursor-pointer items-center gap-y-1 px-3 py-2.5 text-left text-sm text-ink hover:bg-raised focus-visible:-outline-offset-2 focus-visible:outline-accent aria-pressed:bg-raised aria-pressed:shadow-[inset_2px_0_0_var(--color-ink)]`}
                onClick={() => select(satellite.norad)}
              >
                <span className="font-medium wrap-anywhere">{satellite.name}</span>
                <span className="text-muted tabular-nums">{satellite.norad}</span>
                <span className="hidden text-right text-muted tabular-nums sm:block">
                  {satellite.message_count === null ? "–" : formatCount(satellite.message_count)}
                </span>
                <span className="flex flex-wrap gap-3">
                  {isManual(satellite) && satellite.state === "decoded" && <ManualTestBadge />}
                  <StateBadge state={satellite.state} />
                </span>
              </button>
              <span className="flex w-20 shrink-0 justify-end gap-4 px-3 text-sm sm:w-48">
                {(satellite.state === "decoded" || isManual(satellite)) && (
                  <>
                    <Link to={`/satellite/${satellite.norad}#data`} aria-label={`Measurements for ${satellite.name}`}
                      className="hidden text-muted hover:text-ink sm:inline">Measurements</Link>
                    <Link to={`/satellite/${satellite.norad}`} aria-label={`Details for ${satellite.name}`}
                      className="text-ink underline decoration-axis underline-offset-4 hover:decoration-ink">
                      Details
                    </Link>
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      </section>
      <section aria-label="In numbers" className="story mt-16 border-t border-line">
        <Chapter value={formatCount(1764)} text="satellites send messages that SatNOGS stations receive." note={source} />
        <Chapter value={formatCount(210)} text="of them can already be read with a known decoder." note={source} />
        <Chapter value={formatCount(decoded)} text="decoded by Orbital Rosetta on the current shortlist, as hypotheses with evidence." note="Current shortlist" />
      </section>
    </>
  );
}
