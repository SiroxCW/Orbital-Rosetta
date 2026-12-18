import { useCallback, useEffect, useRef, useState } from "react";

import { startDecode } from "../shared/api";
import { POLL_MS } from "../shared/hooks";
import { getDetail } from "./api";
import type { Detail, Source } from "./api";

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export interface Loaded<T> {
  /** Null until the first answer arrived, and after a failed call. */
  value: T | null;
  /** The sentence of the failed call, or null. */
  error: string | null;
}

/**
 * Loads something once, and again whenever one of `inputs` changes.
 * `load` is null when there is nothing to load, for example because the
 * file does not exist.
 */
export function useLoaded<T>(load: ((signal: AbortSignal) => Promise<T>) | null, inputs: unknown[]): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({ value: null, error: null });
  const wanted = load !== null;
  useEffect(() => {
    if (load === null) {
      setState({ value: null, error: null });
      return;
    }
    const controller = new AbortController();
    load(controller.signal).then(
      (value) => setState({ value, error: null }),
      (problem: unknown) => {
        if (!isAbort(problem)) {
          setState({ value: null, error: messageOf(problem) });
        }
      },
    );
    return () => controller.abort();
    // `load` is a new function on every render. What it depends on is in `inputs`.
  }, [wanted, ...inputs]);
  return state;
}

export interface DetailHook {
  detail: Detail | null;
  error: string | null;
  /** Starts a run, for the "Decode" and "Try again" buttons. */
  decode: () => void;
}

/**
 * The overview of one satellite. While a run goes on it is asked again
 * every 2 seconds, so the fields appear as the pipeline finds them. A failed
 * call does not stop the asking: during a deployment the server is away for
 * a moment while the run goes on.
 */
export function useDetail(norad: number, source: Source | null): DetailHook {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  // What the timer reads. It must see the newest answer without being set
  // up again after every answer.
  const keepAsking = useRef(true);

  const ask = useCallback(
    (signal?: AbortSignal) => {
      getDetail(norad, source, signal).then(
        (next) => {
          keepAsking.current = next.status.state === "running";
          setDetail(next);
          setError(null);
        },
        (problem: unknown) => {
          if (!isAbort(problem)) {
            setError(messageOf(problem));
          }
        },
      );
    },
    [norad, source],
  );

  // Another satellite starts with an empty page. Another pick of the result
  // keeps the page as it is until the new answer is there.
  useEffect(() => setDetail(null), [norad]);

  useEffect(() => {
    const controller = new AbortController();
    keepAsking.current = true;
    setError(null);
    ask(controller.signal);
    const timer = setInterval(() => {
      if (keepAsking.current) {
        ask(controller.signal);
      }
    }, POLL_MS);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [ask]);

  const decode = useCallback(() => {
    startDecode(norad).then(
      () => {
        keepAsking.current = true;
        ask();
      },
      (problem: unknown) => setError(messageOf(problem)),
    );
  }, [norad, ask]);

  return { detail, error, decode };
}
