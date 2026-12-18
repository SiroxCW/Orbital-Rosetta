import { useParams } from "react-router-dom";

/** The detail view of one satellite. Owner: Adrian (WORK.md, section 4). */
export function DetailPage() {
  const { norad } = useParams();
  return (
    <section>
      <h1 className="text-2xl font-semibold">Satellite {norad}</h1>
      <p className="mt-2 text-neutral-600">The detail view is not built yet.</p>
    </section>
  );
}
