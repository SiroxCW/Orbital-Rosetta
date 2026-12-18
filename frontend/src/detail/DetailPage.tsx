import { Activity, useState } from "react";
import { useParams } from "react-router-dom";

import type { Status } from "../shared/api";
import { Button, DownloadLink } from "../shared/Button";
import { Deferred } from "../shared/Deferred";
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
  return <SatelliteDetail norad={Number(norad)} />;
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
    <div className="satellite-detail">
      <div className="satellite-heading">
        <PageHeader
          title={satellite.name}
          subtitle={<span className="font-mono text-xs"><Messages detail={detail} /></span>}
        />
        {fields !== null && <Summary fields={fields} running={!manual && status.state === "running"} />}
        <div className="run-controls">
          <div className="flex flex-wrap gap-3">
            {standsIn && <ManualTestBadge />}
            <StateBadge state={status.state} />
          </div>
          {status.state === "decoded" && <Button onClick={decode}>Run again</Button>}
        </div>
      </div>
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
      {detail.fields_problem !== null && <ErrorNote>{detail.fields_problem}</ErrorNote>}
      {(manual || fields !== null) && (
        <div className="result-strip">
          {manual && (
            <Notice title={manualTestLabel(detail.reference_generated)}>
              Made by hand, not by a run of this app.
              {!sources.pipeline && " No pipeline result yet."}
            </Notice>
          )}
          {fields !== null && (
            <div className="result-notes">
              <p>{manual ? "Made by hand" : status.state === "running" ? "Last change" : "Result made"} · <time>{formatUtc(fields.generated)}</time></p>
              <p>Field meanings are hypotheses pending confirmation by the satellite’s team.</p>
            </div>
          )}
        </div>
      )}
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
  return (
    <>
      NORAD {satellite.norad} · {formatCount(satellite.message_count)} messages ·{" "}
      <span className="whitespace-nowrap">
        {formatUtcDay(satellite.first_message_utc)} to {formatUtcDay(satellite.last_message_utc)}
      </span>
    </>
  );
}

/** One radial mark per field, in the same order as the field table. */
function Summary({ fields, running }: { fields: FieldsFile; running: boolean }) {
  const found = fields.fields.length;
  const known = fields.fields.filter(meaningIsKnown).length;
  return (
    <div className="field-summary">
      <svg viewBox="-61 -52 122 104" aria-hidden="true">
        <ellipse rx="60" ry="17" fill="none" stroke="var(--color-ink)" strokeWidth="2" transform="rotate(-36)" />
        <circle r="40" fill="var(--color-page)" />
        {fields.fields.map((field, index) => (
          <path
            key={index}
            transform={`rotate(${(360 * index) / found})`}
            d="M0 -47V-34"
            stroke={meaningIsKnown(field) ? "var(--color-accent)" : "var(--color-axis)"}
            strokeWidth={Math.min(7, 170 / found)}
          />
        ))}
      </svg>
      <div>
        <span className="readout text-accent">{formatCount(known)}</span>
        <span className="readout"> / {formatCount(found)}</span>
        <p>Known meanings / fields found{running && " so far"}</p>
      </div>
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
  const [expanded, setExpanded] = useState(false);
  const canInspect = hasList || hasOrbit || has.report || has.log || has.decoder;
  const hasOverview = hasOrbit || wantsDecoded;
  const showDetails = canInspect && (expanded || !hasOverview);
  return (
    <>
      {decoded.error !== null && <ErrorNote>{decoded.error}</ErrorNote>}
      {wantsDecoded && decoded.error === null && values === null && (
        <p className="text-sm text-muted">Loading the decoded values.</p>
      )}
      {orbit.error !== null && <ErrorNote>{orbit.error}</ErrorNote>}
      {canInspect && hasOverview && (
        <div className="view-switch">
          <Choice
            label="View"
            navigation
            single
            options={[{ value: "overview", label: "Overview" }, { value: "details", label: "Details" }]}
            values={[showDetails ? "details" : "overview"]}
            onChange={([view]) => {
              const next = view === "details";
              if (next !== showDetails) {
                setExpanded(next);
                // A section link can leave the viewport many screens below the new tab.
                window.scrollTo(0, 0);
              }
            }}
          />
          <div className="flex flex-wrap gap-4 text-sm text-muted">
            {showDetails ? (
              <>
                {hasList && <a href="#fields">Fields</a>}
                {values && hasList && <a href="#timeline">Health timeline</a>}
                {hasOrbit && <a href="#magnetic">Magnetic map</a>}
                {values && hasList && <a href="#message">Decoded message</a>}
                {has.report && <a href="#report">Report</a>}
                {has.log && <a href="#log">Agent log</a>}
                {has.decoder && <a href="#decoder">Decoder</a>}
              </>
            ) : hasOrbit && <a href="#replay">Orbit replay ↓</a>}
          </div>
        </div>
      )}
      <Activity mode={showDetails ? "hidden" : "visible"}>
        <div>
          {list !== null && values !== null && (
            <div className="proofs">
              <SumEvidence key={`sum ${shown}`} fields={list} table={values} />
              <SunlightEvidence key={`sunlight ${shown}`} fields={list} table={values} />
            </div>
          )}
          {hasOrbit && (
            <div id="replay">
              <OrbitReplay table={orbit.value} fields={values === null ? null : list} decoded={values} />
            </div>
          )}
        </div>
      </Activity>

      {/* The timeline alone draws a chart per field. Build these only on demand. */}
      {showDetails && (
        <div className="inspection space-y-6">
          {fields !== null && hasList && (
            <Panel id="fields" title="Fields" note={<FieldsNote fields={fields} manual={manual} />}>
              <FieldTable fields={fields.fields} />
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
          {list !== null && values !== null && <Timeline fields={list} table={values} />}
          {hasOrbit && (
            <Deferred id="magnetic" height={640}>
              <MagneticMap orbit={orbit.value} fields={values === null ? null : list} decoded={values} />
            </Deferred>
          )}
          {list !== null && values !== null && (
            <Deferred id="message" height={480}>
              <DecodeReveal norad={norad} fields={list} table={values} />
            </Deferred>
          )}
          <TextPanel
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
          />
          <TextPanel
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
          />
          {has.decoder && (
            <Panel
              title="Decoder"
              id="decoder"
              note="A Kaitai Struct file, the format SatNOGS uses for decoders. The report says whether it was tested on all messages."
            >
              <DownloadLink href={decoderAddress(norad, shown)}>Download decoder.ksy</DownloadLink>
            </Panel>
          )}
        </div>
      )}
    </>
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
