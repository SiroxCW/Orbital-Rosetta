interface Option {
  value: string;
  label: string;
}

interface SelectProps {
  /** What is picked, said in a word or two. Shown in front of the list. */
  label: string;
  value: string;
  options: Option[];
  onChange: (value: string) => void;
}

/** A list to pick one thing from. */
export function Select({ label, value, options, onChange }: SelectProps) {
  return (
    <label className="inline-flex min-w-0 max-w-full items-center gap-2 text-sm text-muted">
      {label}
      <select
        title={options.find((option) => option.value === value)?.label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="min-w-0 max-w-full border border-axis bg-surface px-2 py-1.5 text-xs text-ink"
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

interface ChoiceProps {
  label: string;
  options: Option[];
  /** The values that are picked. */
  values: string[];
  onChange: (values: string[]) => void;
  /** Only one can be picked at a time. Default: any number. */
  single?: boolean;
  navigation?: boolean;
}

/** A row of small buttons to switch things on and off. */
export function Choice({ label, options, values, onChange, single = false, navigation = false }: ChoiceProps) {
  const toggle = (value: string) => {
    if (single) {
      onChange([value]);
    } else if (values.includes(value)) {
      onChange(values.filter((other) => other !== value));
    } else {
      onChange([...values, value]);
    }
  };
  return (
    <div className={navigation ? "flex" : "flex flex-wrap items-center gap-2 text-sm text-muted"} role="group" aria-label={label}>
      {!navigation && label}
      {options.map((option) => {
        const picked = values.includes(option.value);
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={picked}
            onClick={() => toggle(option.value)}
            className={navigation ? "view-button" : `border px-2 py-1 text-sm ${
              picked ? "border-accent bg-raised text-ink" : "border-axis text-muted hover:bg-raised"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
