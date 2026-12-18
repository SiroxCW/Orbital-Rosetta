import example from "../../../contracts/examples/api/satellites.json";

type State = "not_checked" | "ready" | "running" | "decoded" | "not_decodable" | "failed";

export interface Satellite {
  norad: number;
  name: string;
  message_count: number | null;
  state: State;
  tle: { epoch_utc: string; line1: string; line2: string } | null;
  result: { source: string; generated: string; field_count: number } | null;
}

export interface Status {
  norad: number;
  state: State;
  stage: "download" | "orbit" | "pipeline" | null;
  step_name: string | null;
  message: string;
}

export interface Entry extends Satellite {
  status?: Status;
  pending?: boolean;
  error?: string;
}

const api = "/api/satellites";

async function request(path: string, signal: AbortSignal, method = "GET") {
  const response = await fetch(path, { method, signal });
  const body = await response.json().catch(() => {
    throw new Error("The satellite API is unavailable.");
  });
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status}).`);
  return body;
}

async function shortlist(signal: AbortSignal): Promise<Satellite[]> {
  const { satellites } = await request(api, signal);
  if (!Array.isArray(satellites) || !satellites.length) throw new Error("No shortlist available.");
  return satellites;
}

export async function loadShortlist(signal: AbortSignal) {
  try {
    return { satellites: await shortlist(signal), illustrative: false };
  } catch {
    return { satellites: example.satellites as Satellite[], illustrative: true };
  }
}

async function getStatus(norad: number, signal: AbortSignal, decode: boolean): Promise<Status> {
  const path = `${api}/${norad}/${decode ? "decode" : "status"}`;
  const status = await request(path, signal, decode ? "POST" : "GET");
  if (status.norad !== norad) throw new Error("Status did not match the selected satellite.");
  return status;
}

// A running satellite keeps updating even when the user selects a different one.
export async function track(
  satellite: Satellite,
  decode: boolean,
  signal: AbortSignal,
  update: (change: Partial<Entry>) => void,
) {
  const { norad } = satellite;
  let running = satellite.state === "running";
  let busy = false;
  let timer: ReturnType<typeof setInterval>;

  async function refresh(start: boolean) {
    if (busy) return;
    busy = true;
    try {
      const status = await getStatus(norad, signal, start);
      if (signal.aborted) return;
      running = status.state === "running";
      if (!running) clearInterval(timer);
      update({ state: status.state, status, pending: false, error: undefined });
      if (status.state === "decoded") {
        // Only the shortlist contains result provenance and the updated message count.
        const rows = await shortlist(signal);
        const row = rows.find((item) => item.norad === norad);
        if (signal.aborted) return;
        if (!row) throw new Error("Result details unavailable.");
        update({ result: row.result, message_count: row.message_count });
      }
    } catch (error) {
      if (signal.aborted) return;
      const message = error instanceof Error ? error.message : "Request failed.";
      update({ pending: false, error: running ? "Could not refresh progress. Retrying…" : message });
    } finally {
      busy = false;
    }
  }

  update({ pending: true, error: undefined });
  await refresh(decode);
  if (running && !signal.aborted) {
    timer = setInterval(() => refresh(false), 2000);
    signal.addEventListener("abort", () => clearInterval(timer), { once: true });
  }
}
