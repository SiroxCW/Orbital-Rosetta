interface FieldPickerProps {
  label: string;
  columns: { column: string; label: string }[];
  value: string;
  onChange: (column: string) => void;
}

export function FieldPicker({ label, columns, value, onChange }: FieldPickerProps) {
  return (
    <div className="relative inline-flex max-w-full items-center">
      <select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}
        className="field-picker min-w-0 cursor-pointer appearance-none truncate rounded-full border border-line bg-page py-2 pr-9 pl-4 text-sm text-ink hover:border-accent">
        {columns.map((item) => <option key={item.column} value={item.column}>{item.label}</option>)}
      </select>
      <svg aria-hidden="true" className="pointer-events-none absolute right-3 size-4 text-accent-strong"
        viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="m3 6 5 5 5-5" />
      </svg>
    </div>
  );
}
