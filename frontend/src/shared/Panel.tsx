import type { ReactNode } from "react";

interface PanelProps {
  children: ReactNode;
  title?: string;
  id?: string;
  /** Shown at the right end of the title row. */
  aside?: ReactNode;
  /** One line under the title that says what the panel shows. */
  note?: ReactNode;
}

/** A section that groups what belongs together: a card, a chart, a table. */
export function Panel({ children, title, aside, note, id }: PanelProps) {
  return (
    <section id={id} className="instrument-panel">
      {(title !== undefined || aside !== undefined) && (
        <div className="panel-heading">
          <div>
            {title !== undefined && <h2 className="panel-title">{title}</h2>}
            {note !== undefined && <p className="mt-1 max-w-[95ch] text-sm text-muted">{note}</p>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}
