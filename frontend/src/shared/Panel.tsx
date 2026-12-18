import type { ReactNode } from "react";

interface PanelProps {
  children: ReactNode;
  title?: string;
  /** Shown at the right end of the title row. */
  aside?: ReactNode;
  /** One line under the title that says what the panel shows. */
  note?: ReactNode;
}

/** A box that groups what belongs together: a card, a chart, a table. */
export function Panel({ children, title, aside, note }: PanelProps) {
  return (
    <section className="rounded-lg border border-line bg-surface p-5">
      {(title !== undefined || aside !== undefined) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title !== undefined && <h2 className="text-base font-semibold">{title}</h2>}
            {note !== undefined && <p className="mt-1 text-sm text-muted">{note}</p>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}
