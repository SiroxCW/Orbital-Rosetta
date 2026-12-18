import type { ReactNode } from "react";

interface EmptyStateProps {
  /** Why there is nothing to show, in one sentence. */
  children?: ReactNode;
  title?: string;
}

/** Where there is no data, the app says so. It never fills the gap. */
export function EmptyState({ children, title = "No data" }: EmptyStateProps) {
  return (
    <div className="rounded-md border border-dashed border-axis px-4 py-8 text-center">
      <p className="text-sm font-semibold text-muted">{title}</p>
      {children !== undefined && <p className="mt-1 text-sm text-muted">{children}</p>}
    </div>
  );
}
