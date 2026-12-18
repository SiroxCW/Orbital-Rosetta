import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** The frame around every page: the name on top, the data credit below. */
export function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-white text-neutral-900">
      <header className="border-b border-neutral-200 px-6 py-4">
        <Link to="/" className="text-lg font-semibold">
          Orbital Rosetta
        </Link>
      </header>
      <main className="flex-1 px-6 py-8">{children}</main>
      <footer className="border-t border-neutral-200 px-6 py-4 text-sm text-neutral-600">
        Satellite data:{" "}
        <a href="https://satnogs.org" className="underline">
          SatNOGS
        </a>
        , licensed{" "}
        <a href="https://creativecommons.org/licenses/by-sa/4.0/" className="underline">
          CC BY-SA 4.0
        </a>
        .
      </footer>
    </div>
  );
}
