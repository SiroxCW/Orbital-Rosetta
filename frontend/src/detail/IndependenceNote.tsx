import type { Field } from "./api";

/**
 * A chart is proof only when what it shows was not used to fit the field.
 * fields.json says per field whether that holds, not for which signal, so
 * the note says as much and no more.
 */
export function IndependenceNote({ fields }: { fields: Field[] }) {
  const marked = fields.filter((field) => field.independent !== "yes");
  if (marked.length === 0) {
    return null;
  }
  return (
    <p className="mb-2 text-sm text-warning">
      <span aria-hidden="true">▲ </span>
      Read with care: the pipeline marks the evidence for {marked.map((field) => field.name).join(" and ")} as not
      fully independent. If this comparison was used to find the field, it is not proof for it.
    </p>
  );
}
