import type { Stage, Status } from "./api";
import { Spinner } from "./StateBadge";

/** The pipeline has six steps (contracts/README.md, section 4). */
const PIPELINE_STEPS = 6;

const STAGE_LABELS: Record<Stage, string> = {
  download: "Download",
  orbit: "Orbit",
  pipeline: "Pipeline",
};

function headline(status: Status): string {
  if (status.stage === null) {
    return "Running";
  }
  if (status.step === null || status.step_name === null) {
    return STAGE_LABELS[status.stage];
  }
  return `Step ${status.step} of ${PIPELINE_STEPS}: ${status.step_name}`;
}

/**
 * What a running satellite is doing right now: the stage or the pipeline
 * step, the message, and one bar segment per pipeline step. Shows nothing
 * for a satellite that is not running.
 */
export function Progress({ status }: { status: Status }) {
  if (status.state !== "running") {
    return null;
  }
  const done = status.step ?? 0;
  return (
    <div role="status">
      <p className="flex items-center gap-2 text-sm font-semibold text-accent-strong">
        <Spinner />
        {headline(status)}
      </p>
      {status.message !== "" && <p className="mt-1 text-sm text-muted">{status.message}</p>}
      <div className="mt-3 flex gap-1" aria-hidden="true">
        {Array.from({ length: PIPELINE_STEPS }, (_, index) => (
          <span
            key={index}
            className={`h-1.5 flex-1 rounded-full ${
              index + 1 < done ? "bg-accent" : index + 1 === done ? "animate-pulse bg-accent" : "bg-line"
            }`}
          />
        ))}
      </div>
      {status.fields_found > 0 && (
        <p className="mt-2 text-xs text-muted">
          {status.fields_found} {status.fields_found === 1 ? "field" : "fields"} found so far
        </p>
      )}
    </div>
  );
}
