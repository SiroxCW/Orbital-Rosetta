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
    <details className="my-2 text-sm">
      <summary className="text-warning">Not fully independent · not proof</summary>
      <p className="mt-1 text-muted">
        {marked.map((field) => field.name).join(", ")}: evidence used to identify a field cannot also verify it.
      </p>
    </details>
  );
}
