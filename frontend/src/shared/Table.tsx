import type { ReactNode } from "react";

/** A table in the look of the app. Scrolls sideways when it is too wide. */
export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">{children}</table>
    </div>
  );
}

interface CellProps {
  children?: ReactNode;
  /** Numbers stand at the right and line up digit under digit. */
  numeric?: boolean;
}

export function Th({ children, numeric = false }: CellProps) {
  return (
    <th
      scope="col"
      className={`border-b border-axis px-3 py-2 text-xs font-semibold tracking-wide text-muted uppercase ${
        numeric ? "text-right" : ""
      }`}
    >
      {children}
    </th>
  );
}

export function Td({ children, numeric = false }: CellProps) {
  return (
    <td className={`border-b border-line px-3 py-2 align-top ${numeric ? "text-right tabular-nums" : ""}`}>
      {children}
    </td>
  );
}

interface TrProps {
  children: ReactNode;
  /** Makes the row something to click, for example to pick a satellite. */
  onClick?: () => void;
  /** Marks the row that is picked. */
  selected?: boolean;
}

export function Tr({ children, onClick, selected = false }: TrProps) {
  const look = `${selected ? "bg-raised" : ""} ${onClick !== undefined ? "cursor-pointer hover:bg-raised" : ""}`;
  return (
    <tr className={look} onClick={onClick} aria-selected={onClick !== undefined ? selected : undefined}>
      {children}
    </tr>
  );
}
