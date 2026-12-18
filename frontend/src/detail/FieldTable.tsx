import { useState } from "react";
import { EmptyState } from "../shared/EmptyState";
import { formatCount } from "../shared/format";
import { Table, Td, Th, Tr } from "../shared/Table";
import type { Field } from "./api";
import { Confidence } from "./Confidence";

// The three answers of the contract to "is the evidence free of circular reasoning?".
const INDEPENDENT: Record<Field["independent"], string> = {
  yes: "Independent evidence: none of it was used to fit this field.",
  partly: "Partly independent: some of this evidence was also used to fit the field.",
  no: "Not independent: all of this evidence was also used to fit the field.",
};

/** Where a field stands in a message, as a few words. */
export function fieldPosition(field: Field): string {
  const offset = field.offset === null ? "no fixed position" : `offset ${field.offset}`;
  return `${field.type}, ${offset} in ${field.record}`;
}

export function filterFields(fields: Field[], query: string) {
  const term = query.trim().toLowerCase();
  return fields.filter((field) =>
    [field.name, field.unit, field.record, field.evidence, ...field.columns].some((value) =>
      value.toLowerCase().includes(term)
    )
  );
}

/** Every field the pipeline found, each with the reason why it is believed. */
export function FieldTable({ fields }: { fields: Field[] }) {
  const [query, setQuery] = useState("");
  if (fields.length === 0) {
    return <EmptyState>No field was identified so far.</EmptyState>;
  }
  const matches = filterFields(fields, query);
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm">
        <input type="search" placeholder="Search fields, units or evidence" aria-label="Search fields, units or evidence"
          className="w-full max-w-sm rounded-md border border-axis bg-page px-3 py-2 placeholder:text-muted"
          value={query} onChange={(event) => setQuery(event.target.value)} />
        <span role="status" className="text-muted tabular-nums">
          {formatCount(matches.length)} of {formatCount(fields.length)} fields
        </span>
      </div>
      {matches.length ? <Results fields={matches} /> : <p className="text-sm">No matching fields. Try another search.</p>}
    </>
  );
}

function Results({ fields }: { fields: Field[] }) {
  return (
    <Table>
      <thead>
        <tr>
          <Th>Field</Th>
          <Th>Unit</Th>
          <Th>Formula</Th>
          <Th>Confidence</Th>
          <Th>Evidence</Th>
        </tr>
      </thead>
      <tbody>
        {fields.map((field, index) => (
          <Tr key={index}>
            <Td>
              <p className="font-semibold">{field.name}</p>
              <p className="mt-1 text-xs text-muted">{fieldPosition(field)}</p>
              {field.columns.length > 0 && (
                <p className="mt-1 font-mono text-xs text-muted">{field.columns.join(", ")}</p>
              )}
            </Td>
            <Td><span className="text-muted lg:hidden">Unit: </span>{field.unit === "" ? <span className="text-muted">none</span> : field.unit}</Td>
            <Td>
              <span className="text-muted lg:hidden">Formula: </span>
              <span className="font-mono text-xs">{field.formula}</span>
            </Td>
            <Td>
              <span className="text-muted lg:hidden">Confidence: </span>
              <Confidence text={field.confidence} />
            </Td>
            <Td>
              <p><span className="text-muted lg:hidden">Evidence: </span>{field.evidence}</p>
              <p className="mt-1 text-xs text-muted">{INDEPENDENT[field.independent]}</p>
            </Td>
          </Tr>
        ))}
      </tbody>
    </Table>
  );
}
