import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

export function Layout({ children }: { children: ReactNode }) {
  const home = useLocation().pathname === "/";
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-line">
        <div className="shell flex items-center justify-between gap-4 py-2">
          <Link to="/" className="wordmark">
            <img src="/rosetta.svg" width="46" height="46" alt="" />
            Orbital Rosetta
          </Link>
          {home ? (
            <p className="hidden font-mono text-xs tracking-widest text-muted uppercase sm:block">
              Satellite telemetry decoder
            </p>
          ) : (
            <Link to="/" className="flex items-center gap-2 text-sm text-muted hover:text-ink">
              <svg width="20" height="16" viewBox="0 0 20 16" fill="none" stroke="currentColor" aria-hidden="true">
                <path d="M19 8H2m6-6L2 8l6 6" />
              </svg>
              Satellites
            </Link>
          )}
        </div>
      </header>
      <main className={home ? "shell home" : "shell flex-1 py-6"}>{children}</main>
      <footer className="border-t border-line">
        <div className="shell flex flex-wrap items-center justify-between gap-2 py-3 font-mono text-xs text-muted">
          <p>
            Satellite data from{" "}
            <a href="https://satnogs.org" className="text-ink hover:underline">SatNOGS</a>
            {" · "}
            <a href="https://creativecommons.org/licenses/by-sa/4.0/" className="hover:underline">CC BY-SA 4.0</a>
          </p>
          <span>All times UTC</span>
        </div>
      </footer>
    </div>
  );
}
