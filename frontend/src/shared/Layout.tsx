import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** The frame around every page: the name on top, the data credit below. */
export function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-7xl items-baseline gap-4 px-6 py-4">
          <Link to="/" className="text-lg font-semibold tracking-tight text-ink">
            Orbital Rosetta
          </Link>
          <p className="hidden text-sm text-muted sm:block">
            Works out what an undocumented satellite is saying.
          </p>
        </div>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-6 py-8">{children}</main>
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
