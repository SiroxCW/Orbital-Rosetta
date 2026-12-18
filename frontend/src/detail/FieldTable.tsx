import { EmptyState } from "../shared/EmptyState";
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

/** Every field the pipeline found, each with the reason why it is believed. */
export function FieldTable({ fields }: { fields: Field[] }) {
  if (fields.length === 0) {
    return <EmptyState>No field was identified so far.</EmptyState>;
  }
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
            <Td>{field.unit === "" ? <span className="text-muted">none</span> : field.unit}</Td>
            <Td>
              <span className="font-mono text-xs">{field.formula}</span>
            </Td>
            <Td>
              <Confidence text={field.confidence} />
            </Td>
            <Td>
              <p>{field.evidence}</p>
              <p className="mt-1 text-xs text-muted">{INDEPENDENT[field.independent]}</p>
            </Td>
          </Tr>
        ))}
      </tbody>
    </Table>
  );
}
