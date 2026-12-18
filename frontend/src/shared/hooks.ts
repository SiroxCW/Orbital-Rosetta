import { useCallback, useEffect, useState } from "react";

import { getSatellites, getStatus, startCheck, startDecode } from "./api";
import type { SatelliteList, Status } from "./api";

/** How often a running satellite is asked for its status (contracts/README.md, section 5). */
export const POLL_MS = 2000;

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export interface StatusHook {
  /** Null until the first answer arrived. */
  status: Status | null;
  /** The last call failed. The status shown is the last one that arrived. */
  error: string | null;
  /** For the "Decode" and "Try again" buttons. */
  decode: () => void;
  check: () => void;
}

/**
 * The status of one satellite. While the state is "running" it is asked
 * again every 2 seconds. A failed call does not stop the asking: during a
 * deployment the server is away for a moment while the run goes on.
 */
export function useStatus(norad: number): StatusHook {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);

  const take = useCallback((next: Status) => {
    setStatus(next);
    setError(null);
  }, []);
  const fail = useCallback((problem: unknown) => {
    if (!isAbort(problem)) {
      setError(messageOf(problem));
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setStatus(null);
    setError(null);
    getStatus(norad, controller.signal).then(take, fail);
    return () => controller.abort();
  }, [norad, take, fail]);

  const running = status?.state === "running";
  useEffect(() => {
    if (!running) {
      return;
    }
    const controller = new AbortController();
    const timer = setInterval(() => {
      getStatus(norad, controller.signal).then(take, fail);
    }, POLL_MS);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [norad, running, take, fail]);

  const decode = useCallback(() => {
    startDecode(norad).then(take, fail);
  }, [norad, take, fail]);
  const check = useCallback(() => {
    startCheck(norad).then(take, fail);
  }, [norad, take, fail]);

  return { status, error, decode, check };
}

export interface SatellitesHook {
  /** Null until the first answer arrived. */
  list: SatelliteList | null;
  error: string | null;
  /** Asks again now, for example after a button started a run. */
  reload: () => void;
}

/** The shortlist. While a satellite is "running" it is asked again every 2 seconds. */
export function useSatellites(): SatellitesHook {
  const [list, setList] = useState<SatelliteList | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback((signal?: AbortSignal) => {
    getSatellites(signal).then(
      (next) => {
        setList(next);
        setError(null);
      },
      (problem: unknown) => {
        if (!isAbort(problem)) {
          setError(messageOf(problem));
        }
      },
    );
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const anyRunning = list?.satellites.some((satellite) => satellite.state === "running") ?? false;
  useEffect(() => {
    if (!anyRunning) {
      return;
    }
    const controller = new AbortController();
    const timer = setInterval(() => load(controller.signal), POLL_MS);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [anyRunning, load]);

  const reload = useCallback(() => load(), [load]);
  return { list, error, reload };
}
