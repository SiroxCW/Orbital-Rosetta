import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import type { Status } from "../shared/api";
import { Button, DownloadLink } from "../shared/Button";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc, formatUtcDay, formatUtcLongDay } from "../shared/format";
import { NotFoundPage } from "../shared/NotFoundPage";
import { Notice } from "../shared/Notice";
import { PageHeader } from "../shared/PageHeader";
import { Panel } from "../shared/Panel";
import { Progress } from "../shared/Progress";
import { Choice } from "../shared/Select";
import { ManualTestBadge, StateBadge } from "../shared/StateBadge";
import { decoderAddress, getDecoded, getOrbit } from "./api";
import type { Detail, FieldsFile, Source } from "./api";
import { DecodeReveal } from "./DecodeReveal";
import { FieldTable } from "./FieldTable";
import { useDetail, useLoaded } from "./hooks";
import { MagneticMap } from "./MagneticMap";
import { NothingToDecode } from "./NothingToDecode";
import { OrbitReplay } from "./OrbitReplay";
import { meaningIsKnown } from "./records";
import { SumEvidence } from "./SumEvidence";
import { SunlightEvidence } from "./SunlightEvidence";
import { TextPanel } from "./TextPanel";
import { Timeline } from "./Timeline";

/** The detail view of one satellite. Owner: Adrian (WORK.md, section 4). */
export function DetailPage() {
  const { norad } = useParams();
  if (norad === undefined || !/^[0-9]+$/.test(norad)) {
    return <NotFoundPage />;
  }
  return <SatelliteDetail key={norad} norad={Number(norad)} />;
}

// The page tells one story from top to bottom: whose result this is, how
// much was found, the two proofs, and the satellite on its orbit with one
// value. Everything else waits under "Details". A part that has nothing to
// show is left out.
function SatelliteDetail({ norad }: { norad: number }) {
  // The result the reader picked. Null leaves the choice to the app.
  const [picked, setPicked] = useState<Source | null>(null);
  const { detail, error, decode } = useDetail(norad, picked);
  if (detail === null) {
    return (
      <div className="space-y-6">
        <PageHeader title={`Satellite ${norad}`} />
        {error !== null ? <ErrorNote>{error}</ErrorNote> : <p className="text-sm text-muted">Loading.</p>}
      </div>
    );
  }
  const { satellite, status, fields, has, shown, sources } = detail;
  const manual = shown === "reference";
  // Without any run of the app, the manual test stands in for the state.
  const standsIn = satellite.result?.source === "reference" && status.state === "decoded";
  // Texts and tables are loaded again when the run moved on.
  const version = `${status.state} ${status.step} ${status.fields_found} ${status.message} ${fields?.generated}`;
  return (
    <div className="mission space-y-4">
      <PageHeader
        title={satellite.name}
        subtitle={<Messages detail={detail} />}
        aside={
          <div className="flex flex-wrap items-center gap-3">
            {fields !== null && <Summary fields={fields} manual={manual} running={!manual && status.state === "running"} />}
            {standsIn && <ManualTestBadge />}
            <StateBadge state={status.state} />
          </div>
        }
      />
      {error !== null && <ErrorNote>{error}</ErrorNote>}
      {status.state === "not_decodable" ? (
        <NothingToDecode norad={norad} status={status} hasMessages={has.frames} />
      ) : (
        <RunPanel status={status} decode={decode} />
      )}
      {has.run_log && (
        <TextPanel
          norad={norad}
          what="run-log"
          source="pipeline"
          title="Agent log of this run"
          note="The decisions of the agent in the order it made them."
          exists
          version={version}
          followEnd
        />
      )}
      {sources.pipeline && sources.reference && (
        <Choice
          label="Result shown"
          single
          options={[
            { value: "pipeline", label: "Pipeline run" },
            { value: "reference", label: manualTestLabel(detail.reference_generated) },
          ]}
          values={[shown]}
          onChange={(values) => setPicked(values[0] as Source)}
        />
      )}
      {manual && (
        <Notice
          title={`This result is a manual test${detail.reference_generated === null ? "" : ` from ${formatUtcLongDay(detail.reference_generated)}`}`}
          aside={
            standsIn ? (
              <Button variant="primary" onClick={decode}>
                Decode with the pipeline
              </Button>
            ) : undefined
          }
        >
          It was worked out by hand, not by a run of this app.
          {!sources.pipeline && " It is shown because the pipeline has no result for this satellite."}
        </Notice>
      )}
      {detail.fields_problem !== null && <ErrorNote>{detail.fields_problem}</ErrorNote>}
      <Result norad={norad} detail={detail} version={version} />
    </div>
  );
}

function manualTestLabel(generated: string | null): string {
  return generated === null ? "Manual test" : `Manual test (${formatUtcLongDay(generated)})`;
}

function Messages({ detail }: { detail: Detail }) {
  const { satellite } = detail;
  if (satellite.message_count === null) {
    return <>NORAD {satellite.norad}. No messages downloaded yet.</>;
  }
  const first = formatUtcDay(satellite.first_message_utc);
  const last = formatUtcDay(satellite.last_message_utc);
  return <>NORAD {satellite.norad} · {formatCount(satellite.message_count)} messages · {first}{last !== first && ` – ${last}`}</>;
}

/** How much was found, in one line. */
function Summary({ fields, manual, running }: { fields: FieldsFile; manual: boolean; running: boolean }) {
  const found = fields.fields.length;
  const known = fields.fields.filter(meaningIsKnown).length;
  return (
    <div className="text-sm">
      <p><strong>{formatCount(known)} / {formatCount(found)}</strong> fields interpreted{running && " so far"}</p>
      <p className="mt-1 text-xs text-muted">{manual ? "Manual test" : "Unconfirmed hypotheses"} · {formatUtc(fields.generated)}</p>
    </div>
  );
}

/** The result that is shown: the proofs and the replay, then everything else under "Details". */
function Result({ norad, detail, version }: { norad: number; detail: Detail; version: string }) {
  const { fields, has, satellite, status, shown } = detail;
  const manual = shown === "reference";
  // decoded.csv is complete once it exists, and the pipeline replaces it as
  // a whole. The time of the result tells when that happened.
  const wantsDecoded = has.decoded && fields !== null;
  // The table is kept together with the result it belongs to: after a switch
  // the old one stays loaded for a moment and must not be drawn with the
  // fields of the other result.
  const decoded = useLoaded(
    wantsDecoded ? async (signal) => ({ of: shown, table: await getDecoded(norad, shown, signal) }) : null,
    [norad, shown, fields?.generated],
  );
  // orbit_context.csv is written anew when messages were downloaded again.
  // It is complete when the run has moved on from the orbit stage.
  const orbit = useLoaded(has.orbit ? (signal) => getOrbit(norad, signal) : null, [
    norad,
    has.orbit,
    satellite.message_count,
    status.stage,
  ]);
  const list = fields?.fields ?? null;
  const values = wantsDecoded && decoded.value?.of === shown ? decoded.value.table : null;
  const hasList = list !== null && list.length > 0;
  const hasOrbit = has.orbit && orbit.error === null;
  const location = useLocation();
  const navigate = useNavigate();
  const frameMatch = /^#bits\/(\d+)$/.exec(location.hash);
  const picked = frameMatch ? "bits" : location.hash.slice(1);
  const sections = detailSections(detail, hasOrbit, values !== null);
  const active = sections.some(({ id }) => id === picked) ? picked : sections[0]?.id;
  const ready = Boolean(active && (!wantsDecoded || values || decoded.error) && (!hasOrbit || orbit.value));
  useEffect(() => {
    if (ready && (picked === "data" || picked === active)) {
      document.getElementById("data")?.scrollIntoView({ behavior: "instant" });
    }
  }, [ready, picked, active, location.key]);
  return (
    <>
      {active && (
        <nav aria-label="Explore satellite" className="flex flex-wrap gap-x-5 gap-y-2 text-sm font-medium">
          <Link className="text-accent-strong hover:underline" to="#data">Satellite data ↓</Link>
          {values && has.frames && <Link className="text-orchid hover:underline" to="#bits">Bit explorer ↓</Link>}
          {hasOrbit && <Link className="text-sunlit hover:underline" to="#magnetic">Magnetic map ↓</Link>}
        </nav>
      )}
      {decoded.error !== null && <ErrorNote>{decoded.error}</ErrorNote>}
      {wantsDecoded && decoded.error === null && values === null && (
        <p className="text-sm text-muted">Loading the decoded values.</p>
      )}
      {orbit.error !== null && <ErrorNote>{orbit.error}</ErrorNote>}
      {hasOrbit && (
        <div id="orbit">
          <OrbitReplay norad={norad} table={orbit.value} fields={values === null ? null : list} decoded={values} />
        </div>
      )}
      {list !== null && values !== null && (
        <div className="evidence-grid grid gap-4 min-[940px]:grid-cols-2">
          <SumEvidence key={`sum ${shown}`} fields={list} table={values} />
          <SunlightEvidence key={`sunlight ${shown}`} fields={list} table={values} />
        </div>
      )}

      {active && (
        <section id="data" className="data-browser min-w-0 border-t border-line pt-6">
          <h2 className="text-2xl font-semibold tracking-tight">Satellite data</h2>
          <DetailNavigation detail={detail} hasOrbit={hasOrbit} hasValues={values !== null} active={active}
            select={(id) => navigate(`#${id}`, { replace: true })} />
          {list !== null && values !== null && (
            <div hidden={active !== "measurements"}>
              <Timeline key={`${shown}-${fields?.generated}`} fields={list} table={values}
                inspect={has.frames ? (row) => navigate(`#bits/${row}`) : undefined} />
            </div>
          )}
          {active === "fields" && fields !== null && hasList && (
            <Panel id="fields" title="Fields" note={<FieldsNote fields={fields} manual={manual} />}>
              <FieldTable key={shown} fields={fields.fields} />
              {fields.layout_notes.length > 0 && (
                <div className="mt-4 text-sm text-muted">
                  <p className="font-semibold">Notes on the layout of the messages</p>
                  <ul className="mt-1 list-disc pl-5">
                    {fields.layout_notes.map((note, index) => (
                      <li key={index}>{note}</li>
                    ))}
                  </ul>
                </div>
              )}
            </Panel>
          )}
          {active === "magnetic" && <MagneticMap orbit={orbit.value} fields={values === null ? null : list} decoded={values} />}
          {active === "bits" && list !== null && values !== null && (
            <div id="values"><DecodeReveal key={location.hash} norad={norad} fields={list} table={values}
              initialRow={frameMatch ? Number(frameMatch[1]) : undefined} /></div>
          )}
          {active === "report" && <TextPanel
            norad={norad}
            what="report"
            source={shown}
            title="Report"
            note={
              manual
                ? "The summary that belongs to the manual test."
                : "The summary the pipeline wrote, with what stayed unknown."
            }
            exists={has.report}
            version={version}
          />}
          {active === "log" && <TextPanel
            norad={norad}
            what="log"
            source={shown}
            title="Agent log"
            note={
              manual
                ? "The log that belongs to the manual test."
                : "The decisions of the agent in the order it made them."
            }
            exists={has.log}
            version={version}
            followEnd
          />}
          {active === "decoder" && (
            <Panel
              id="decoder"
              title="Decoder"
              note="A Kaitai Struct file, the format SatNOGS uses for decoders. The report says whether it was tested on all messages."
            >
              <DownloadLink href={decoderAddress(norad, shown)}>Download decoder.ksy</DownloadLink>
            </Panel>
          )}
        </section>
      )}
    </>
  );
}

function detailSections(detail: Detail, hasOrbit: boolean, hasValues: boolean) {
  const { has, fields } = detail;
  return [
    { id: "measurements", label: "Measurements", show: hasValues },
    { id: "fields", label: "Field definitions", show: fields?.fields.length },
    { id: "bits", label: "Messages & bits", show: hasValues && has.frames },
    { id: "magnetic", label: "Magnetic map", show: hasOrbit },
    { id: "report", label: "Report", show: has.report },
    { id: "log", label: "Agent log", show: has.log },
    { id: "decoder", label: "Decoder", show: has.decoder },
  ].filter((section) => section.show);
}

export function DetailNavigation({ detail, hasOrbit, hasValues, active, select }: {
  detail: Detail;
  hasOrbit: boolean;
  hasValues: boolean;
  active: string;
  select: (section: string) => void;
}) {
  const sections = detailSections(detail, hasOrbit, hasValues);
  if (!sections.length) return null;
  return (
    <nav aria-label="Satellite sections" className="sticky top-0 z-20 my-4 flex flex-wrap items-center gap-x-5 border-b border-line bg-page text-sm">
      {detail.shown === "reference" && <ManualTestBadge />}
      {sections.map(({ id, label }) => (
        <button key={id} aria-pressed={active === id} onClick={() => select(id)}
          className="border-b-2 border-transparent py-3 font-medium text-muted hover:text-ink aria-pressed:border-accent aria-pressed:text-accent-strong">
          {label}
        </button>
      ))}
      <a href={hasOrbit ? "#orbit" : "#content"} className="ml-auto py-2 text-accent-strong">↑ {hasOrbit ? "Replay" : "Overview"}</a>
    </nav>
  );
}

/** Says when the result was made, and what kind of claim it is. */
function FieldsNote({ fields, manual }: { fields: FieldsFile; manual: boolean }) {
  return (
    <>
      {manual ? "Made by hand: " : "Last change: "}
      {formatUtc(fields.generated)}. Method: {fields.method}. These are well-supported hypotheses until the satellite's
      team confirms them.
    </>
  );
}

function RunPanel({ status, decode }: { status: Status; decode: () => void }) {
  if (status.state === "running") {
    return (
      <Panel title="Progress">
        <Progress status={status} />
      </Panel>
    );
  }
  if (status.state === "decoded" || status.state === "not_decodable") {
    // A decoded run speaks through its result, and "nothing to decode" is
    // shown as a result of its own: see NothingToDecode.
    return null;
  }
  const texts: Record<"not_checked" | "ready" | "failed", { text: string; button: string }> = {
    not_checked: { text: "Nothing was run for this satellite yet.", button: "Decode" },
    ready: { text: "The feasibility check passed. No full run yet.", button: "Decode" },
    failed: { text: "The last run failed.", button: "Try again" },
  };
  const { text, button } = texts[status.state];
  return (
    <Panel
      title="Run"
      aside={
        <Button variant="primary" onClick={decode}>
          {button}
        </Button>
      }
    >
      <p className="text-sm">{text}</p>
      {status.message !== "" && <p className="mt-1 text-sm text-muted">{status.message}</p>}
      {status.finished_at_utc !== null && (
        <p className="mt-1 text-xs text-muted">Ended {formatUtc(status.finished_at_utc)}.</p>
      )}
    </Panel>
  );
}
