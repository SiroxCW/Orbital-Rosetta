import { useEffect } from "react";
import { useParams } from "react-router-dom";

import type { Status } from "../shared/api";
import { Button, DownloadLink } from "../shared/Button";
import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc, formatUtcDay, formatUtcLongDay } from "../shared/format";
import { NotFoundPage } from "../shared/NotFoundPage";
import { Notice } from "../shared/Notice";
import { PageHeader } from "../shared/PageHeader";
import { Panel } from "../shared/Panel";
import { Progress } from "../shared/Progress";
import { ManualTestBadge, StateBadge } from "../shared/StateBadge";
import { decoderAddress, getDecoded, getOrbit } from "./api";
import type { Detail } from "./api";
import { DecodeReveal } from "./DecodeReveal";
import { FieldTable } from "./FieldTable";
import { useDetail, useLoaded } from "./hooks";
import { MagneticMap } from "./MagneticMap";
import { NothingToDecode } from "./NothingToDecode";
import { OrbitReplay } from "./OrbitReplay";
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

export function DetailNavigation({ detail, nothing }: { detail: Detail; nothing: boolean }) {
  const { has, fields } = detail;
  const sections = [
    { id: "content", label: "Overview", show: true },
    { id: "fields", label: "Fields", show: !nothing },
    { id: "values", label: "Decoded values", show: !nothing && has.decoded && fields !== null },
    { id: "orbit", label: "Orbit replay", show: has.orbit },
    { id: "report", label: "Report", show: has.report },
    { id: "log", label: "Agent log", show: has.log },
    { id: "decoder", label: "Decoder", show: has.decoder },
  ].filter((section) => section.show);

  // The browser can reach a shared fragment before the API has supplied its panel.
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (id) document.getElementById(id)?.scrollIntoView({ behavior: "instant" });
  }, []);

  if (sections.length === 1) return null;
  return (
    <nav aria-label="Satellite sections" className="sticky top-0 z-20 flex items-center gap-4 border-y border-line bg-page text-sm">
      {detail.satellite.result?.source === "reference" && <ManualTestBadge />}
      <div className="flex gap-5 overflow-x-auto">
        {sections.map(({ id, label }) => (
          <a key={id} href={`#${id}`} className="py-3 font-medium whitespace-nowrap text-ink hover:text-accent-strong focus-visible:-outline-offset-2">
            {label}
          </a>
        ))}
      </div>
    </nav>
  );
}

function SatelliteDetail({ norad }: { norad: number }) {
  const { detail, error, decode } = useDetail(norad);
  if (detail === null) {
    return (
      <div className="space-y-6">
        <PageHeader title={`Satellite ${norad}`} />
        {error !== null ? <ErrorNote>{error}</ErrorNote> : <p className="text-sm text-muted">Loading.</p>}
      </div>
    );
  }
  const { satellite, status, fields, has } = detail;
  // A result that was made by hand, shown while the app has no decoded result of its own.
  const manual = satellite.result?.source === "reference" ? satellite.result : null;
  // Without any run of the app, that result stands in for the state. After a
  // run started, the run's own status is shown above it.
  const standsIn = manual !== null && status.state === "decoded";
  // The pipeline found nothing to decode, and nobody decoded it by hand.
  const nothing = status.state === "not_decodable" && fields === null && detail.fields_problem === null;
  // A manual test and a "nothing to decode" never have all files of a full
  // run. What they lack is left out instead of shown as a gap.
  const sparse = manual !== null || nothing;
  // Texts and tables are loaded again when the run moved on.
  const version = `${status.state} ${status.step} ${status.fields_found} ${status.message} ${fields?.generated}`;
  return (
    <div className="space-y-6">
      <PageHeader
        title={satellite.name}
        subtitle={<Messages detail={detail} />}
        aside={
          <div className="flex flex-wrap items-center gap-2">
            {standsIn && <ManualTestBadge />}
            <StateBadge state={status.state} />
          </div>
        }
      />
      <DetailNavigation detail={detail} nothing={nothing} />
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
          title="Agent log of this run"
          note="The decisions of the agent in the order it made them."
          exists
          version={version}
          followEnd
        />
      )}
      {manual !== null && (
        <Notice
          title={`The result below is a manual test from ${formatUtcLongDay(manual.generated)}`}
          aside={
            standsIn ? (
              <Button variant="primary" onClick={decode}>
                Decode with the pipeline
              </Button>
            ) : undefined
          }
        >
          It was not made by a run of this app. The fields, the decoded values and the texts below were worked out by
          hand in that test. They are shown because the pipeline has no decoded result for this satellite.
        </Notice>
      )}

      {!nothing && (
        <Panel id="fields" title="Fields" note={<FieldsNote detail={detail} />}>
          {detail.fields_problem !== null && <ErrorNote>{detail.fields_problem}</ErrorNote>}
          {fields === null && detail.fields_problem === null && (
            <EmptyState>No run has written fields for this satellite.</EmptyState>
          )}
          {fields !== null && <FieldTable fields={fields.fields} />}
          {fields !== null && fields.layout_notes.length > 0 && (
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

      <DataViews norad={norad} detail={detail} orbitOnly={nothing} />

      {(has.report || !sparse) && (
        <TextPanel
          norad={norad}
          what="report"
          title="Report"
          note={
            manual !== null
              ? "The summary that belongs to the manual test."
              : "The summary the pipeline wrote, with what stayed unknown."
          }
          exists={has.report}
          version={version}
        />
      )}
      {(has.log || !sparse) && (
        <TextPanel
          norad={norad}
          what="log"
          title="Agent log"
          note={
            manual !== null
              ? "The log that belongs to the manual test."
              : "The decisions of the agent in the order it made them."
          }
          exists={has.log}
          version={version}
          followEnd
        />
      )}

      {(has.decoder || !sparse) && (
        <Panel
          id="decoder"
          title="Decoder"
          note="A Kaitai Struct file, the format SatNOGS uses for decoders. The report says whether it was tested on all messages."
        >
          {has.decoder ? (
            <DownloadLink href={decoderAddress(norad)}>Download decoder.ksy</DownloadLink>
          ) : (
            <EmptyState>There is no decoder file for this satellite.</EmptyState>
          )}
        </Panel>
      )}
      {manual !== null && !(has.report && has.log && has.decoder) && (
        <p className="text-sm text-muted">
          The manual test has no {missing(has).join(", no ")}. A run of the pipeline writes them.
        </p>
      )}
    </div>
  );
}

/** The files of a full run that this result does not have, in words. */
function missing(has: Detail["has"]): string[] {
  return [has.report ? null : "report", has.log ? null : "agent log", has.decoder ? null : "decoder file"].filter(
    (name) => name !== null,
  );
}

interface DataViewsProps {
  norad: number;
  detail: Detail;
  /** Only where the satellite was heard: there are no decoded values to draw. */
  orbitOnly: boolean;
}

/** Everything that is drawn from orbit_context.csv and decoded.csv. */
function DataViews({ norad, detail, orbitOnly }: DataViewsProps) {
  const { fields, has, satellite, status } = detail;
  // decoded.csv is complete once it exists, and the pipeline replaces it as
  // a whole. The time of the result tells when that happened.
  const wantsDecoded = has.decoded && fields !== null;
  const decoded = useLoaded(wantsDecoded ? (signal) => getDecoded(norad, signal) : null, [norad, fields?.generated]);
  // orbit_context.csv is written anew when messages were downloaded again.
  // It is complete when the run has moved on from the orbit stage.
  const orbit = useLoaded(has.orbit ? (signal) => getOrbit(norad, signal) : null, [
    norad,
    has.orbit,
    satellite.message_count,
    status.stage,
  ]);
  const values = wantsDecoded && fields !== null ? decoded.value : null;
  if (orbitOnly) {
    return has.orbit ? (
      <div id="orbit">
        {orbit.error !== null ? <ErrorNote>{orbit.error}</ErrorNote> : <OrbitReplay table={orbit.value} missing={null} />}
      </div>
    ) : null;
  }
  return (
    <>
      <div id="values" className="space-y-6">
        {!wantsDecoded ? (
          <Panel title="Decoded values">
            <EmptyState>There are no decoded values for this satellite.</EmptyState>
          </Panel>
        ) : decoded.error !== null ? (
          <ErrorNote>{decoded.error}</ErrorNote>
        ) : values === null || fields === null ? (
          <p className="text-sm text-muted">Loading the decoded values.</p>
        ) : (
          <>
            <DecodeReveal norad={norad} fields={fields.fields} table={values} />
            <SumEvidence fields={fields.fields} table={values} />
            <SunlightEvidence fields={fields.fields} table={values} />
            <Timeline fields={fields.fields} table={values} />
          </>
        )}
      </div>
      <div id="orbit" className="space-y-6">
        {orbit.error !== null ? (
          <ErrorNote>{orbit.error}</ErrorNote>
        ) : (
          <>
            <OrbitReplay
              table={orbit.value}
              missing={has.orbit ? null : "The positions of this satellite have not been calculated yet."}
            />
            <MagneticMap orbit={orbit.value} fields={fields?.fields ?? null} decoded={values} />
          </>
        )}
      </div>
    </>
  );
}

function Messages({ detail }: { detail: Detail }) {
  const { satellite } = detail;
  if (satellite.message_count === null) {
    return <>NORAD {satellite.norad}. No messages downloaded yet.</>;
  }
  return (
    <>
      NORAD {satellite.norad}. {formatCount(satellite.message_count)} messages received from{" "}
      {formatUtcDay(satellite.first_message_utc)} to {formatUtcDay(satellite.last_message_utc)}.
    </>
  );
}

/** Says when the result was made, and what kind of claim it is. */
function FieldsNote({ detail }: { detail: Detail }) {
  const { fields, status } = detail;
  if (fields === null) {
    return <>What the pipeline identified in the messages, each with its evidence.</>;
  }
  return (
    <>
      {status.state === "running"
        ? "Found so far. Last change: "
        : detail.satellite.result?.source === "reference"
          ? "Made by hand: "
          : "Result made: "}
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
  if (status.state === "decoded") {
    return null;
  }
  if (status.state === "not_decodable") {
    // Shown as a result of its own: see NothingToDecode.
    return null;
  }
  const texts: Record<
    Exclude<Status["state"], "running" | "decoded" | "not_decodable">,
    { text: string; button: string }
  > = {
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
