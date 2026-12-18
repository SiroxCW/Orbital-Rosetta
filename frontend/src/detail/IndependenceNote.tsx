import { fieldLabel } from "./records";
import type { Field } from "./api";

/**
 * A chart is proof only when what it shows was not used to fit the field.
 * fields.json says per field whether that holds, not for which signal, so
 * the note says as much and no more.
 */
export function IndependenceNote({ fields, columns }: { fields: Field[]; columns: string[] }) {
  // A plotted column can have evidence from more than one message type.
  const marked = fields.filter((field) =>
    field.independent !== "yes" && field.columns.some((column) => columns.includes(column)),
  );
  if (marked.length === 0) {
    return null;
  }
  return (
    <p className="mb-2 text-sm text-warning">
      <span aria-hidden="true">▲ </span>
      Read with care: the result marks the evidence for {marked.map((field) => fieldLabel(field, fields)).join(" and ")} as not
      fully independent. If this comparison was used to find the field, it is not proof for it.
    </p>
  );
}
