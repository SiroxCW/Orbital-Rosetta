import { useEffect, useRef } from "react";

import { ErrorNote } from "../shared/ErrorNote";
import { Panel } from "../shared/Panel";
import { getText } from "./api";
import type { Source, TextKind } from "./api";
import { useLoaded } from "./hooks";

interface TextPanelProps {
  norad: number;
  what: TextKind;
  /** Whose result the text belongs to. */
  source: Source;
  title: string;
  note: string;
  /** Whether the file exists. Without it the panel is not shown. */
  exists: boolean;
  /** The text is loaded again whenever this changes. */
  version: string;
  /** Keeps the newest lines in view, for a text that grows at its end. */
  followEnd?: boolean;
}

/** report.md or log.md of a run, as the pipeline wrote it. */
export function TextPanel({ norad, what, source, title, note, exists, version, followEnd = false }: TextPanelProps) {
  const text = useLoaded(exists ? (signal) => getText(norad, what, source, signal) : null, [
    norad,
    what,
    source,
    version,
  ]);
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (followEnd && box.current !== null) {
      box.current.scrollTop = box.current.scrollHeight;
    }
  }, [followEnd, text.value]);

  if (!exists) {
    return null;
  }
  return (
    <Panel id={what} title={title} note={note}>
      {text.error !== null && <ErrorNote>{text.error}</ErrorNote>}
      {text.value !== null && (
        <pre
          ref={box}
          tabIndex={0}
          aria-label={title}
          className="max-h-[32rem] overflow-auto rounded-md bg-page p-4 font-mono text-sm leading-relaxed wrap-anywhere whitespace-pre-wrap"
        >
          {text.value}
        </pre>
      )}
    </Panel>
  );
}
