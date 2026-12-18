import type { ReactNode } from "react";

interface NoticeProps {
  /** What the reader must know, in a few words. */
  title: string;
  children: ReactNode;
  /** Shown at the right end, for example a button. */
  aside?: ReactNode;
}

/** Something the reader must not miss and that is not an error. */
export function Notice({ title, children, aside }: NoticeProps) {
  return (
    <div
      role="note"
      className="flex flex-col gap-3 border-l-2 border-accent bg-surface px-4 py-3 text-sm md:flex-row md:items-center md:justify-between"
    >
      <div className="flex gap-3">
        <span aria-hidden="true" className="text-warning">
          ▲
        </span>
        <div>
          <p className="font-semibold text-warning">{title}</p>
          <div className="mt-1 text-muted">{children}</div>
        </div>
      </div>
      {aside !== undefined && <div className="shrink-0">{aside}</div>}
    </div>
  );
}
