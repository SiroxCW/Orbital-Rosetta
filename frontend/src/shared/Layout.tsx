import { useEffect, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

/** The frame around every page: the name on top, the data credit below. */
export function Layout({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  useEffect(() => {
    if (!window.location.hash) window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname]);

  return (
    <div className="flex min-h-screen flex-col">
      <a href="#content" className="sr-only focus:not-sr-only focus:p-3">Skip to content</a>
      <header className="border-b border-line">
        <div className="mx-auto flex w-full max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <Link to="/" className="inline-flex items-center gap-3 text-lg font-semibold tracking-tight text-ink">
            <svg aria-hidden="true" viewBox="0 0 32 32" className="size-8" fill="none" stroke="currentColor" strokeWidth="1.6">
              <circle cx="16" cy="16" r="10" />
              <ellipse cx="16" cy="16" rx="16" ry="5" transform="rotate(-35 16 16)" className="text-accent-strong" />
            </svg>
            Orbital Rosetta
          </Link>
          {pathname !== "/" && <Link to="/" className="text-sm text-accent-strong hover:underline">← All satellites</Link>}
        </div>
      </header>
      <main id="content" className="mx-auto w-full max-w-7xl flex-1 px-4 py-5 sm:px-6 sm:py-8">{children}</main>
      <footer className="border-t border-line">
        <p className="mx-auto w-full max-w-7xl px-6 py-4 text-sm text-muted">
          Satellite data:{" "}
          <a href="https://satnogs.org" className="text-accent underline-offset-2 hover:underline">
            SatNOGS
          </a>
          , licensed{" "}
          <a
            href="https://creativecommons.org/licenses/by-sa/4.0/"
            className="text-accent underline-offset-2 hover:underline"
          >
            CC BY-SA 4.0
          </a>
          .
        </p>
      </footer>
    </div>
  );
}
