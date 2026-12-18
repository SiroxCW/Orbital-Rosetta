const TONES = ["", "bg-accent/50", "bg-accent/75", "bg-accent"];
const LEVELS = ["none", "low", "medium", "high"];

/**
 * The confidence of a field: a word, a bar with up to three parts, and the
 * note the pipeline added in brackets. The text starts with high, medium,
 * low or none (contracts/README.md, section 4).
 */
export function Confidence({ text }: { text: string }) {
  const level = LEVELS.find((candidate) => text.startsWith(candidate));
  if (level === undefined) {
    return <span>{text}</span>;
  }
  const filled = LEVELS.indexOf(level);
  // One note in brackets is shown without them. Anything longer, such as
  // "(rate), medium (absolute)", is shown as the result wrote it.
  const note = text
    .slice(level.length)
    .trim()
    .replace(/^\(([^()]*)\)$/, "$1");
  return (
    <div>
      <div className="flex items-center gap-2">
        <span className="flex gap-0.5" aria-hidden="true">
          {[1, 2, 3].map((part) => (
            <span key={part} className={`h-3 w-1.5 ${part <= filled ? TONES[filled] : "bg-line"}`} />
          ))}
        </span>
        <span className={level === "none" ? "text-muted" : "font-semibold"}>{level}</span>
      </div>
      {note !== "" && <p className="mt-1 text-xs text-muted">{note}</p>}
    </div>
  );
}
