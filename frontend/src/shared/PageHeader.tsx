import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  /** One line below the title. */
  subtitle?: ReactNode;
  /** Shown at the right end, for example a badge or a button. */
  aside?: ReactNode;
}

/** The title of a page. Every page has exactly one. */
export function PageHeader({ title, subtitle, aside }: PageHeaderProps) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle !== undefined && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {aside !== undefined && <div className="flex items-center gap-3">{aside}</div>}
    </div>
  );
}
