import { useParams } from "react-router-dom";

import { useStatus } from "../shared/hooks";
import { NotFoundPage } from "../shared/NotFoundPage";

/** The detail view of one satellite. Owner: Adrian (WORK.md, section 4). */
export function DetailPage() {
  const { norad } = useParams();
  if (norad === undefined || !/^[0-9]+$/.test(norad)) {
    return <NotFoundPage />;
  }
  return <SatelliteDetail norad={Number(norad)} />;
}

function SatelliteDetail({ norad }: { norad: number }) {
  const { status, error } = useStatus(norad);
  return (
    <section>
      <h1 className="text-2xl font-semibold">Satellite {norad}</h1>
      {error !== null && <p className="mt-2 text-red-700">{error}</p>}
      {status !== null && (
        <p className="mt-2">
          State: {status.state}
          {status.step_name !== null && `, ${status.step_name}`}
          {status.message !== "" && `. ${status.message}`}
        </p>
      )}
      <p className="mt-2 text-neutral-600">The detail view is not built yet.</p>
    </section>
  );
}
