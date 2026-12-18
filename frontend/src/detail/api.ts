// The calls that only the detail view uses. Their shape is defined in
// backend/api/detail.py and is not a contract.

import { call } from "../shared/api";
import type { Satellite, Status } from "../shared/api";

/** One entry of results/<norad>/fields.json (contracts/README.md, section 4). */
export interface Field {
  record: string;
  offset: number | null;
  type: string;
  name: string;
  unit: string;
  formula: string;
  /** Starts with high, medium, low or none. A note in brackets may follow. */
  confidence: string;
  evidence: string;
  columns: string[];
  independent: "yes" | "partly" | "no";
}

export interface FieldsFile {
  satellite: string;
  norad: number;
  method: string;
  /** When the result was last changed, as a UTC time. */
  generated: string;
  layout_notes: string[];
  fields: Field[];
}

export interface Detail {
  satellite: Satellite;
  status: Status;
  fields: FieldsFile | null;
  /** Why fields.json cannot be shown, when it is there but broken. */
  fields_problem: string | null;
  has: {
    frames: boolean;
    orbit: boolean;
    decoded: boolean;
    log: boolean;
    report: boolean;
    decoder: boolean;
  };
}

export type Cell = number | string | null;

/** A CSV file as one list per column. Null is an empty cell: no value. */
export interface Table {
  row_count: number;
  columns: Record<string, Cell[]>;
}

/** orbit_context.csv, with the sun's position at the receive time of every row. */
export interface OrbitTable extends Table {
  /** The point on the ground that had the sun straight overhead, in degrees. */
  sun: { lat: number[]; lon: number[] };
}

/** One message as it was received. */
export interface Frame {
  row: number;
  received: string;
  hex: string;
  observation_id: string | null;
  observer: string;
}

export function getDetail(norad: number, signal?: AbortSignal): Promise<Detail> {
  return call("GET", `/satellites/${norad}/detail`, signal);
}

export function getDecoded(norad: number, signal?: AbortSignal): Promise<Table> {
  return call("GET", `/satellites/${norad}/decoded`, signal);
}

export function getOrbit(norad: number, signal?: AbortSignal): Promise<OrbitTable> {
  return call("GET", `/satellites/${norad}/orbit`, signal);
}

export function getFrame(norad: number, row: number, signal?: AbortSignal): Promise<Frame> {
  return call("GET", `/satellites/${norad}/frames/${row}`, signal);
}

export async function getText(norad: number, what: "log" | "report", signal?: AbortSignal): Promise<string> {
  const answer = await call<{ text: string }>("GET", `/satellites/${norad}/${what}`, signal);
  return answer.text;
}

export function decoderAddress(norad: number): string {
  return `/api/satellites/${norad}/decoder`;
}
