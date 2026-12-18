import { useParams } from "react-router-dom";

import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { useStatus } from "../shared/hooks";
import { NotFoundPage } from "../shared/NotFoundPage";
import { PageHeader } from "../shared/PageHeader";
import { Panel } from "../shared/Panel";
import { Progress } from "../shared/Progress";
import { StateBadge } from "../shared/StateBadge";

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
    <div className="space-y-6">
      <PageHeader
        title={`Satellite ${norad}`}
        aside={status !== null ? <StateBadge state={status.state} /> : undefined}
      />
      {error !== null && <ErrorNote>{error}</ErrorNote>}
      {status !== null && status.state === "running" && (
        <Panel title="Progress">
          <Progress status={status} />
        </Panel>
      )}
      {status !== null && status.state !== "running" && status.message !== "" && (
        <Panel title="Last run">
          <p className="text-sm">{status.message}</p>
        </Panel>
      )}
      <Panel title="Decoded data">
        <EmptyState>The detail view is not built yet.</EmptyState>
      </Panel>
    </div>
  );
}
