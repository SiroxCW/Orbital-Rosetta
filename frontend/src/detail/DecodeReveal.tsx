import { useMemo, useState } from "react";

import { Button } from "../shared/Button";
import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { formatCount, formatUtc, formatValue } from "../shared/format";
import { Panel } from "../shared/Panel";
import { Table, Td, Th, Tr } from "../shared/Table";
import { getFrame } from "./api";
import type { Cell, Field, Frame, Table as DataTable } from "./api";
import { fieldPosition } from "./FieldTable";
import { useLoaded } from "./hooks";
import { numberAt, textAt } from "./records";

const BYTES_PER_LINE = 16;

/** Which rows of decoded.csv belong to which message, and which messages hold values. */
interface Messages {
  /** Rows of decoded.csv by the row number of their message in frames.csv. */
  records: Map<number, number[]>;
  /** The messages in which at least one field has a value, in ascending order. */
  withValues: number[];
  /** The highest row number of a message. */
  last: number;
}

function valueAt(table: DataTable, column: string, row: number): Cell {
  return table.columns[column]?.[row] ?? null;
}

function readMessages(fields: Field[], table: DataTable): Messages {
  const columns = [...new Set(fields.flatMap((field) => field.columns))];
  const records = new Map<number, number[]>();
  const withValues = new Set<number>();
  let last = 0;
  for (let row = 0; row < table.row_count; row += 1) {
    const message = numberAt(table, "frame_row", row);
    if (message === null) {
      continue;
    }
    records.set(message, [...(records.get(message) ?? []), row]);
    last = Math.max(last, message);
    if (columns.some((column) => valueAt(table, column, row) !== null)) {
      withValues.add(message);
    }
  }
  return { records, withValues: [...withValues].sort((left, right) => left - right), last };
}

/** The bytes in lines of 16: where the line starts, the bytes, and the bytes as text. */
function hexLines(hex: string): string[] {
  const bytes = hex.match(/../g) ?? [];
  const lines: string[] = [];
  for (let start = 0; start < bytes.length; start += BYTES_PER_LINE) {
    const line = bytes.slice(start, start + BYTES_PER_LINE);
    const text = line
      .map((byte) => {
        const code = Number.parseInt(byte, 16);
        return code >= 32 && code < 127 ? String.fromCharCode(code) : ".";
      })
      .join("");
    lines.push(
      `${String(start).padStart(4, " ")}  ${line.join(" ").toUpperCase().padEnd(BYTES_PER_LINE * 3 - 1, " ")}  ${text}`,
    );
  }
  return lines;
}

function Received({ frame }: { frame: Frame }) {
  return (
    <div>
      <h3 className="text-sm font-semibold">As it was received</h3>
      <p className="mt-1 text-xs text-muted">
        {formatUtc(frame.received)} by {frame.observer === "" ? "an unnamed station" : frame.observer}
        {frame.observation_id !== null && `, SatNOGS observation ${frame.observation_id}`}. {frame.hex.length / 2}{" "}
        bytes, radio header included. Left: the position of the first byte of each line, counted from 0. Right: the
        same bytes read as text.
      </p>
      <pre className="mt-3 overflow-x-auto rounded-md bg-page p-3 font-mono text-xs leading-5">
        {hexLines(frame.hex).join("\n")}
      </pre>
    </div>
  );
}

function shown(value: Cell): string {
  return typeof value === "number" ? formatValue(value, 4) : String(value);
}

function Record({ fields, table, row }: { fields: Field[]; table: DataTable; row: number }) {
  const found = fields.flatMap((field) =>
    field.columns
      .map((column) => ({ field, column, value: valueAt(table, column, row) }))
      .filter((entry) => entry.value !== null),
  );
  const made = textAt(table, "record_utc", row);
  const kind = textAt(table, "record_type", row);
  return (
    <div className="mt-3">
      <p className="text-xs text-muted">
        {kind === null ? "Record" : `Record of type ${kind}`}
        {made !== null && `, made on board at ${formatUtc(made)}`}
      </p>
      {found.length === 0 ? (
        <p className="mt-1 text-sm text-muted">No identified field has a value in this record.</p>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Field</Th>
              <Th numeric>Value</Th>
              <Th>Unit</Th>
              <Th>Where in the message</Th>
            </tr>
          </thead>
          <tbody>
            {found.map(({ field, column, value }) => (
              <Tr key={column}>
                <Td>
                  {field.name}
                  {field.columns.length > 1 && <span className="ml-2 font-mono text-xs text-muted">{column}</span>}
                </Td>
                <Td numeric>{shown(value)}</Td>
                <Td>{field.unit === "none" ? "" : field.unit}</Td>
                <Td>
                  <span className="text-xs text-muted">
                    {fieldPosition(field)}
                    {field.formula !== "" && (
                      <>
                        , formula <span className="font-mono">{field.formula}</span>
                      </>
                    )}
                  </span>
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
    </div>
  );
}

interface DecodeRevealProps {
  norad: number;
  fields: Field[];
  table: DataTable;
}

/** One real message as it was received, next to the values decoded from it. */
export function DecodeReveal({ norad, fields, table }: DecodeRevealProps) {
  const messages = useMemo(() => readMessages(fields, table), [fields, table]);
  const start = messages.withValues[messages.withValues.length - 1] ?? messages.last;
  const [picked, setPicked] = useState<number | null>(null);
  const message = picked === null ? start : Math.min(picked, messages.last);
  const frame = useLoaded(table.row_count === 0 ? null : (signal) => getFrame(norad, message, signal), [
    norad,
    message,
    table.row_count === 0,
  ]);
  const records = messages.records.get(message) ?? [];
  const earlier = messages.withValues.filter((candidate) => candidate < message).pop();
  const later = messages.withValues.find((candidate) => candidate > message);

  if (table.row_count === 0) {
    return (
      <Panel title="One message, decoded">
        <EmptyState>No message of this satellite was decoded.</EmptyState>
      </Panel>
    );
  }
  return (
    <Panel
      title="One message, decoded"
      note="A message exactly as a station received it, and what the identified fields read from it. Previous and Next step through the messages that hold at least one value."
      aside={
        <div className="flex flex-wrap items-center gap-2">
          <Button disabled={earlier === undefined} onClick={() => setPicked(earlier ?? message)}>
            Previous
          </Button>
          <label className="inline-flex items-center gap-2 text-sm text-muted">
            Message row
            <input
              type="number"
              min={0}
              max={messages.last}
              value={message}
              onChange={(event) => {
                const row = Number(event.target.value);
                if (Number.isInteger(row) && row >= 0) {
                  setPicked(row);
                }
              }}
              className="w-24 rounded-md border border-axis bg-raised px-2 py-1 text-sm text-ink"
            />
            of {formatCount(messages.last)}
          </label>
          <Button disabled={later === undefined} onClick={() => setPicked(later ?? message)}>
            Next
          </Button>
        </div>
      }
    >
      <div className="grid gap-x-8 gap-y-6 xl:grid-cols-2">
        {frame.error !== null ? (
          <ErrorNote>{frame.error}</ErrorNote>
        ) : frame.value === null ? (
          <p className="text-sm text-muted">Loading the message.</p>
        ) : (
          <Received frame={frame.value} />
        )}
        <div>
          <h3 className="text-sm font-semibold">What was read from it</h3>
          {records.length === 0 ? (
            <p className="mt-1 text-sm text-muted">The decoded values have no entry for this message.</p>
          ) : (
            <>
              <p className="mt-1 text-xs text-muted">
                Message type {textAt(table, "frame_type", records[0]) ?? "unknown"}
                {numberAt(table, "duplicate", records[0]) === 1 &&
                  ". The same transmission was heard by another station just before, so charts count this copy as a duplicate"}
                .
              </p>
              {records.map((row) => (
                <Record key={row} fields={fields} table={table} row={row} />
              ))}
            </>
          )}
        </div>
      </div>
    </Panel>
  );
}
