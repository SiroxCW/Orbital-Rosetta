import type { ReactNode } from "react";

/** Something went wrong. Give it the sentence the API sent, or your own. */
export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="flex gap-2 border-l-2 border-critical bg-surface px-4 py-3 text-sm text-critical">
      <span aria-hidden="true">✕</span>
      <span>{children}</span>
    </p>
  );
}
