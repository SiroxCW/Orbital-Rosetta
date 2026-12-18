import { useParams } from "react-router-dom";

import type { Status } from "../shared/api";
import { Button, DownloadLink } from "../shared/Button";
import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc, formatUtcDay } from "../shared/format";
import { NotFoundPage } from "../shared/NotFoundPage";
import { PageHeader } from "../shared/PageHeader";
import { Panel } from "../shared/Panel";
import { Progress } from "../shared/Progress";
import { StateBadge } from "../shared/StateBadge";
import { decoderAddress, getDecoded, getOrbit } from "./api";
import type { Detail } from "./api";
import { FieldTable } from "./FieldTable";
import { useDetail, useLoaded } from "./hooks";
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
  // Texts and tables are loaded again when the run moved on.
  const version = `${status.state} ${status.step} ${status.fields_found} ${status.message} ${fields?.generated}`;
  return (
    <div className="space-y-6">
      <PageHeader
        title={satellite.name}
        subtitle={<Messages detail={detail} />}
        aside={<StateBadge state={status.state} />}
      />
      {error !== null && <ErrorNote>{error}</ErrorNote>}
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

      <DecodedCharts norad={norad} detail={detail} />

      <OrbitViews norad={norad} detail={detail} />

      <TextPanel
        norad={norad}
        what="report"
        title="Report"
        note="The summary the pipeline wrote, with what stayed unknown."
        exists={has.report}
        version={version}
      />
      <TextPanel
        norad={norad}
        what="log"
        title="Agent log"
        note="The decisions of the agent in the order it made them."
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
          <EmptyState>The pipeline has not written a decoder file.</EmptyState>
        )}
      </Panel>
    </div>
  );
}

/** The views that are drawn from orbit_context.csv. They need no decoded values. */
function OrbitViews({ norad, detail }: { norad: number; detail: Detail }) {
  const wanted = detail.has.orbit;
  // The file is written anew when messages were downloaded again. It is
  // complete when the run has moved on from the orbit stage.
  const orbit = useLoaded(wanted ? (signal) => getOrbit(norad, signal) : null, [
    norad,
    wanted,
    detail.satellite.message_count,
    detail.status.stage,
  ]);
  if (orbit.error !== null) {
    return <ErrorNote>{orbit.error}</ErrorNote>;
  }
  return (
    <OrbitReplay
      table={orbit.value}
      missing={wanted ? null : "The positions of this satellite have not been calculated yet."}
    />
  );
}

/** The charts that are drawn from decoded.csv. */
function DecodedCharts({ norad, detail }: { norad: number; detail: Detail }) {
  const { fields, has } = detail;
  // The file is complete once it exists, and the pipeline replaces it as a
  // whole. The time of the result tells when that happened.
  const wanted = has.decoded && fields !== null;
  const decoded = useLoaded(wanted ? (signal) => getDecoded(norad, signal) : null, [norad, fields?.generated]);
  if (!wanted) {
    return (
      <Panel title="Decoded values">
        <EmptyState>The pipeline has not written decoded values for this satellite.</EmptyState>
      </Panel>
    );
  }
  if (decoded.error !== null) {
    return <ErrorNote>{decoded.error}</ErrorNote>;
  }
  if (decoded.value === null || fields === null) {
    return <p className="text-sm text-muted">Loading the decoded values.</p>;
  }
  return (
    <>
      <SumEvidence fields={fields.fields} table={decoded.value} />
      <SunlightEvidence fields={fields.fields} table={decoded.value} />
      <Timeline fields={fields.fields} table={decoded.value} />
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
      {status.state === "running" ? "Found so far. Last change: " : "Result made: "}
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
