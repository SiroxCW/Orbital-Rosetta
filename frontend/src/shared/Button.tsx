import type { ReactNode } from "react";
import { Link } from "react-router-dom";

type Variant = "primary" | "secondary";

const BASE =
  "inline-flex items-center justify-center gap-2 rounded-md px-4 py-2 text-sm font-semibold " +
  "transition-colors disabled:cursor-not-allowed disabled:opacity-50";

const VARIANTS: Record<Variant, string> = {
  // Dark text on the accent: white on it would be too faint to read.
  primary: "bg-accent text-page hover:bg-accent-strong disabled:hover:bg-accent",
  secondary: "border border-axis text-ink hover:bg-raised disabled:hover:bg-transparent",
};

interface ButtonProps {
  children: ReactNode;
  onClick: () => void;
  /** "primary" for the one main action of a card or page. Default "secondary". */
  variant?: Variant;
  disabled?: boolean;
}

export function Button({ children, onClick, variant = "secondary", disabled = false }: ButtonProps) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} className={`${BASE} ${VARIANTS[variant]}`}>
      {children}
    </button>
  );
}

interface ButtonLinkProps {
  children: ReactNode;
  /** An address inside the app, for example "/satellite/61784". */
  to: string;
  variant?: Variant;
}

/** Looks like a button and opens a page of the app. */
export function ButtonLink({ children, to, variant = "secondary" }: ButtonLinkProps) {
  return (
    <Link to={to} className={`${BASE} ${VARIANTS[variant]}`}>
      {children}
    </Link>
  );
}

interface DownloadLinkProps {
  children: ReactNode;
  /** The address of the file. */
  href: string;
}

/** Looks like a button and downloads a file. */
export function DownloadLink({ children, href }: DownloadLinkProps) {
  return (
    <a href={href} download className={`${BASE} ${VARIANTS.secondary}`}>
      {children}
    </a>
  );
}
