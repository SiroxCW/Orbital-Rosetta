// The calls of contracts/README.md, section 5, and the shape of their
// answers. The types mirror contracts/schemas/. Change them only together
// with the contract.

export type State = "not_checked" | "running" | "ready" | "not_decodable" | "decoded" | "failed";

export type Stage = "download" | "orbit" | "pipeline";

/** One orbit record (TLE). */
export interface Tle {
  epoch_utc: string;
  line1: string;
  line2: string;
}

export interface Result {
  /**
   * "pipeline": a run of this app made it. "reference": a person made it by
   * hand before the build. A page that shows a reference result must say so.
   */
  source: "pipeline" | "reference";
  generated: string;
  field_count: number;
}

export interface Satellite {
  norad: number;
  name: string;
  state: State;
  message_count: number | null;
  first_message_utc: string | null;
  last_message_utc: string | null;
  /** Null when no orbit record is known. Such a satellite gets no dot on the globe. */
  tle: Tle | null;
  /** Filled only when the state is "decoded". */
  result: Result | null;
}

export interface SatelliteList {
  generated_utc: string;
  satellites: Satellite[];
}

export interface Status {
  norad: number;
  state: State;
  /** Filled while the state is "running", otherwise null. */
  stage: Stage | null;
  /** 1 to 6. Filled only in stage "pipeline", and not before its first step. */
  step: number | null;
  step_name: string | null;
  /** One sentence for the user. "" when there is nothing to say. */
  message: string;
  started_at_utc: string | null;
  finished_at_utc: string | null;
  fields_found: number;
}

/** The API answered with an error. `message` is the sentence it sent. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function errorOf(answer: Response): Promise<ApiError> {
  let message = `The server answered with status ${answer.status}.`;
  try {
    const body: unknown = await answer.json();
    if (typeof body === "object" && body !== null && "error" in body && typeof body.error === "string") {
      message = body.error;
    }
  } catch {
    // Not JSON, for example while the server restarts. The status says enough.
  }
  return new ApiError(answer.status, message);
}

/** Calls the API. Internal calls of other parts of the frontend use it too. */
export async function call<T>(method: "GET" | "POST", path: string, signal?: AbortSignal): Promise<T> {
  const answer = await fetch(`/api${path}`, { method, signal });
  if (!answer.ok) {
    throw await errorOf(answer);
  }
  return (await answer.json()) as T;
}

export function getSatellites(signal?: AbortSignal): Promise<SatelliteList> {
  return call("GET", "/satellites", signal);
}

export function getStatus(norad: number, signal?: AbortSignal): Promise<Status> {
  return call("GET", `/satellites/${norad}/status`, signal);
}

/** Starts download, orbit and the feasibility check. Answers with the status. */
export function startCheck(norad: number): Promise<Status> {
  return call("POST", `/satellites/${norad}/check`);
}

/** Starts whatever is still missing, then the full pipeline. Answers with the status. */
export function startDecode(norad: number): Promise<Status> {
  return call("POST", `/satellites/${norad}/decode`);
}
