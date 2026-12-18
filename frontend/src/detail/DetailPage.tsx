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
import { StateBadge } from "../shared/StateBadge";
import { decoderAddress, getDecoded, getOrbit } from "./api";
import type { Detail } from "./api";
import { DecodeReveal } from "./DecodeReveal";
import { FieldTable } from "./FieldTable";
import { useDetail, useLoaded } from "./hooks";
import { MagneticMap } from "./MagneticMap";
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
  return <SatelliteDetail norad={Number(norad)} />;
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
  // A result that was made by hand, shown while the app has no finished run.
  const manual = satellite.result?.source === "reference" ? satellite.result : null;
  // Texts and tables are loaded again when the run moved on.
  const version = `${status.state} ${status.step} ${status.fields_found} ${status.message} ${fields?.generated}`;
  return (
    <div className="space-y-6">
      <PageHeader
        title={satellite.name}
        subtitle={<Messages detail={detail} />}
        aside={
          <div className="flex flex-wrap items-center gap-2">
            {manual !== null && (
              <span className="rounded-full border border-warning px-2.5 py-0.5 text-xs font-semibold text-warning">
                ▲ Manual test
              </span>
            )}
            <StateBadge state={status.state} />
          </div>
        }
      />
      {error !== null && <ErrorNote>{error}</ErrorNote>}
      {manual !== null && (
        <Notice
          title={`This is a manual test from ${formatUtcLongDay(manual.generated)}`}
          aside={
            <Button variant="primary" onClick={decode}>
              Decode with the pipeline
            </Button>
          }
        >
          Nothing on this page was made by a run of this app. The fields, the decoded values and the texts below
          were worked out by hand in that test. They are shown because the pipeline has not finished a run for this
          satellite yet.
        </Notice>
      )}
      <RunPanel status={status} decode={decode} />

      <Panel title="Fields" note={<FieldsNote detail={detail} />}>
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

      <DataViews norad={norad} detail={detail} />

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

      <Panel
        title="Decoder"
        note="A Kaitai Struct file, the format SatNOGS uses for decoders. The report says whether it was tested on all messages."
      >
        {has.decoder ? (
          <DownloadLink href={decoderAddress(norad)}>Download decoder.ksy</DownloadLink>
        ) : (
          <EmptyState>There is no decoder file for this satellite.</EmptyState>
        )}
      </Panel>
    </div>
  );
}

/** Everything that is drawn from orbit_context.csv and decoded.csv. */
function DataViews({ norad, detail }: { norad: number; detail: Detail }) {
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
  return (
    <>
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
      {formatUtc(fields.generated)}. Method: {fields.method}. These are well-supported hypotheses until the
      satellite's team confirms them.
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
  const texts: Record<Exclude<Status["state"], "running" | "decoded">, { text: string; button: string | null }> = {
    not_checked: { text: "Nothing was run for this satellite yet.", button: "Decode" },
    ready: { text: "The feasibility check passed. No full run yet.", button: "Decode" },
    not_decodable: { text: "The feasibility check says that this satellite cannot be decoded.", button: null },
    failed: { text: "The last run failed.", button: "Try again" },
  };
  const { text, button } = texts[status.state];
  return (
    <Panel title="Run" aside={button !== null ? <Button variant="primary" onClick={decode}>{button}</Button> : undefined}>
      <p className="text-sm">{text}</p>
      {status.message !== "" && <p className="mt-1 text-sm text-muted">{status.message}</p>}
      {status.finished_at_utc !== null && (
        <p className="mt-1 text-xs text-muted">Ended {formatUtc(status.finished_at_utc)}.</p>
      )}
    </Panel>
  );
}
