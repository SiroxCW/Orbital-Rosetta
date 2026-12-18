import type { ReactNode } from "react";

interface PanelProps {
  id?: string;
  children: ReactNode;
  title?: string;
  /** Shown at the right end of the title row. */
  aside?: ReactNode;
  /** One line under the title that says what the panel shows. */
  note?: ReactNode;
}

/** A box that groups what belongs together: a card, a chart, a table. */
export function Panel({ id, children, title, aside, note }: PanelProps) {
  return (
    <section id={id} className="min-w-0 rounded-lg border border-line bg-surface p-4 sm:p-5">
      {(title !== undefined || aside !== undefined) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 wrap-anywhere">
            {title !== undefined && <h2 className="text-lg font-semibold tracking-tight">{title}</h2>}
            {note !== undefined && <p className="mt-1 max-w-prose text-sm leading-relaxed text-muted">{note}</p>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}
