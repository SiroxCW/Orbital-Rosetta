import type { Status } from "../shared/api";
import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc } from "../shared/format";
import { Panel } from "../shared/Panel";
import { getExamples } from "./api";
import { useLoaded } from "./hooks";

interface NothingToDecodeProps {
  norad: number;
  status: Status;
  /** Whether the messages of the satellite are on disk. */
  hasMessages: boolean;
}

/**
 * The result "nothing to decode": the pipeline looked at the messages and
 * found nothing in them that it could work out. That is a finding about the
 * satellite, not an error of the run. A few messages show what it sends.
 */
export function NothingToDecode({ norad, status, hasMessages }: NothingToDecodeProps) {
  const examples = useLoaded(hasMessages ? (signal) => getExamples(norad, signal) : null, [
    norad,
    status.finished_at_utc,
  ]);
  return (
    <Panel>
      <h2 className="text-xl font-semibold">Nothing to decode</h2>
      <p className="mt-2 text-sm">
        {status.message !== "" ? status.message : "The pipeline gave no reason for this result."}
      </p>
      {status.finished_at_utc !== null && (
        <p className="mt-1 text-xs text-muted">Result of the feasibility check, {formatUtc(status.finished_at_utc)}.</p>
      )}

      <h3 className="mt-6 text-sm font-semibold">Example messages, shown as text</h3>
      {!hasMessages && <EmptyState>The messages of this satellite are not on disk.</EmptyState>}
      {examples.error !== null && <ErrorNote>{examples.error}</ErrorNote>}
      {examples.value !== null && examples.value.messages.length === 0 && (
        <EmptyState>This satellite has no messages.</EmptyState>
      )}
      {examples.value !== null && examples.value.messages.length > 0 && (
        <>
          <p className="mt-1 text-xs text-muted">
            {formatCount(examples.value.messages.length)} of its {formatCount(examples.value.message_count)} messages,
            exactly as they were received and spread over the whole time. One character per byte. A byte that is not a
            letter, digit, sign or space is shown as a dot in mid height.
          </p>
          <ol className="mt-3 space-y-3">
            {examples.value.messages.map((message) => (
              <li key={message.row}>
                <p className="text-xs text-muted">
                  Message row {formatCount(message.row)}, received {formatUtc(message.received)} by {message.observer},{" "}
                  {formatCount(message.byte_count)} bytes
                </p>
                <pre className="mt-1 rounded-md bg-page p-3 font-mono text-xs leading-relaxed break-all whitespace-pre-wrap">
                  {message.text}
                </pre>
              </li>
            ))}
          </ol>
        </>
      )}
    </Panel>
  );
}
