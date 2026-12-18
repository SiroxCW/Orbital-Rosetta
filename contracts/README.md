# Contracts

The exact format of everything that one part hands to another. WORK.md says
who builds what. This folder says what the handovers look like. If code,
WORK.md and this folder disagree, this folder is right.

```
contracts/
  README.md      the rules (this file)
  examples/      one example per handover, laid out like the real folders
  schemas/       JSON Schema for every JSON handover
```

## 1. Rules for this folder

- **Owner: Adrian.** Nobody else changes anything in `contracts/`. An agent
  changes it only when Adrian tells it to.
- **If a contract is unclear or does not fit what you need: stop and tell your
  human.** Do not work around it. No renamed keys, no extra files, no extra
  columns that another part has to read, no "temporary" second format.
- A change is one commit by Adrian that updates the rule, the example and the
  schema together. After that he tells everyone.
- The examples describe a made-up satellite with the number 99999. They show
  the shape of each file. The numbers are invented and are not test values.
  Do not compare your results with them.

## 2. Rules for every file

- Text files are UTF-8 with `\n` line ends.
- **Times are always UTC.**
  - In JSON: `2026-12-18T13:05:00Z`
  - In CSV: `2026-12-18 13:05:00`
  - No other form. No local time, no time zone offset, no fractions of a
    second.
- **CSV columns are found by name, never by position.** The only exception is
  `frames.csv`, which has no header row.
- An empty CSV cell means "no value". Never write `NaN`, `null`, `None` or
  `-`.
- Numbers use a dot as decimal separator and no thousands separator. A whole
  number may appear as `7` or `7.0`. Readers must accept both.
- JSON keys are written exactly as in the examples. Every key is always
  present. A missing value is `null`. No additional keys.
- The unit is part of the name: `_utc`, `_deg`, `_km`, `_nt`, `_days`.
- A satellite is identified by its NORAD number: an integer in JSON, plain
  digits in folder names.
- Folders: `data/<norad>/` and `results/<norad>/` in the repository root.
  `data/` and `results/` can be moved with the environment variables
  `ROSETTA_DATA_DIR` and `ROSETTA_RESULTS_DIR`. Tests use this to write into
  a temporary folder.
- **Write files in one step.** Write to a temporary name in the same folder,
  then rename. A reader must never see a half-written file.

## 3. Commands

Each backend part is a command. The real command lines depend on the stack.
Adrian writes them into WORK.md.

| Command | Owner | Reads | Writes |
|---------|-------|-------|--------|
| `shortlist` | Max | `satellites.json` | `data/shortlist.json` |
| `fetch <norad>` | Max | SatNOGS, SatChecker | `data/<norad>/frames.csv`, `tle_history.json`, `meta.json` |
| `orbit <norad>` | Simon | `frames.csv`, `tle_history.json` | `data/<norad>/orbit_context.csv` |
| `pipeline <norad> check` | Philipp | `frames.csv`, `orbit_context.csv` | `results/<norad>/status.json`, `log.md` |
| `pipeline <norad>` | Philipp | `frames.csv`, `orbit_context.csv`, `name` from `meta.json` | everything in `results/<norad>/` |

- Exit code 0 means: finished, and every file it writes is complete and
  valid. Any other exit code means failure, with the reason in one line on
  the error output.
- A command writes only its own files.
- Running a command twice is safe. The second run gives the same files.
- A command does not call another part's command. Only the API runs the
  chain.

## 4. Files

### `satellites.json` (Max writes, the `shortlist` command reads)

The shortlist, committed in the repository root. A list of NORAD numbers.
Example: `examples/satellites.json`. Schema: `schemas/satellites.schema.json`.

### `data/shortlist.json` (Max writes, the API reads)

Name and newest orbit record for every satellite in `satellites.json`, in the
same order. `tle` is `null` when no orbit record was found.
Example: `examples/data/shortlist.json`. Schema: `schemas/shortlist.schema.json`.

### `data/<norad>/frames.csv` (Max writes; Simon, Philipp and the API read)

Example: `examples/data/99999/frames.csv`.

- No header row. Parts are separated by `|`. Every row has exactly four parts.
- Part 1: receive time as SatNOGS delivers it, `YYYY-MM-DD HH:MM:SS`. It is
  never corrected in this file, also when a station's clock was wrong.
- Part 2: the message as hex, exactly as SatNOGS delivers it, radio header
  included. An even number of hex digits. Upper or lower case, readers accept
  both. Some stations add a 2-byte checksum at the end. It stays in.
- Part 3: the observation id (digits). May be empty.
- Part 4: the station, as `<name>-<locator>`. The locator is the text after
  the last `-`, for example `JN88ee`. It may be missing. Readers must cope
  with that.
- **Row numbers are identities.** The first row is row 0. Once a row is
  written, it never moves and never changes. New messages are added at the
  end. Other files point to a message by its row number.
- The first write puts the oldest message first. After that, readers must
  not rely on the order.
- Nothing is removed. Duplicates stay in. Cleaning is the pipeline's job.
- An export file from the SatNOGS website already has these four parts. The
  `fetch` command stores it under this name, oldest message first.

### `data/<norad>/tle_history.json` (Max writes; Simon reads)

Example: `examples/data/99999/tle_history.json`.
Schema: `schemas/tle_history.schema.json`.

- A list of orbit records, sorted by `epoch_utc`, oldest first. At least one.
- No two records with the same `epoch_utc`.
- `line1` and `line2` are the two lines of the orbit record, 69 characters
  each, unchanged.
- `epoch_utc` is the time stored inside `line1`, rounded to the second.
- `source` is `satchecker`, `satnogs_network` or `satnogs_db`.
- The satellite number inside the two lines can differ from the folder's
  number, because a satellite carries a temporary number right after
  launch. Readers do not filter by it.
- A record that the orbit library rejects is skipped. The next closest one
  is used instead.

### `data/<norad>/meta.json` (Max writes; the API reads; the pipeline reads `name`)

Example: `examples/data/99999/meta.json`. Schema: `schemas/meta.schema.json`.

- `message_count` equals the number of rows in `frames.csv`.
- `first_message_utc` and `last_message_utc` are the earliest and the latest
  time in `frames.csv`.
- `source` is `api` or `export`.
- The pipeline reads this file for one purpose only: it copies `name` into
  the key `satellite` of `fields.json`. It reads no other key, and it never
  gives the name to the model. If the file is missing or `name` is empty,
  the pipeline writes `NORAD <number>` instead, for example `NORAD 61784`.

### `data/<norad>/orbit_context.csv` (Simon writes; Philipp and the API read)

Example: `examples/data/99999/orbit_context.csv`.

One row for every row of `frames.csv`, in the same order, with a header row.
Exactly these columns:

| Column | Meaning |
|--------|---------|
| `row` | Row number in `frames.csv`, starting at 0 |
| `export_utc` | Part 1 of that row, unchanged |
| `observer` | Part 4 of that row, unchanged |
| `frame_utc` | The receive time that every later step uses. Equal to `export_utc`, unless the station's clock was found to be wrong. Then it is the corrected time |
| `rx_illum` | `sunlit`, `penumbra` or `eclipse` at `frame_utc` |
| `rx_lat` | Latitude of the satellite in degrees, north positive, -90 to 90 |
| `rx_lon` | Longitude in degrees, east positive, -180 to 180 |
| `rx_alt_km` | Height above the ground in km |
| `mag_expected_nt` | Expected total strength of Earth's magnetic field at that point (IGRF model), in nanotesla |
| `station_elev_deg` | How high the satellite stood above the station's horizon at `frame_utc`, in degrees. Negative means below. Empty when the station position is unknown |
| `tle_age_days` | Time between `frame_utc` and the orbit record that was used, in days, never negative |
| `time_quality` | See the next table |

| `time_quality` | Meaning |
|----------------|---------|
| `ok` | At the delivered time the satellite was above the station's horizon, or at most 2 degrees below it |
| `fixed_<shift>` | At the delivered time it was not, but the station's clock was off by a whole number of hours. `frame_utc` holds the corrected time. `<shift>` is what was added, for example `fixed_-2h` or `fixed_+1h` |
| `bad` | The satellite was more than 2 degrees below the horizon and no correction was found. The `rx_` values of this row cannot be trusted. Readers leave such rows out of charts and statistics |
| `unchecked` | The station position is unknown, so nothing could be tested |

- For each row, the orbit record closest in time is used.
- Finding wrong station clocks is optional. A version that never writes
  `fixed_...` is valid.
- From here on, `frame_utc` means the same thing in every file: the receive
  time after correction, if there was one.

### `results/<norad>/status.json` (the API and Philipp write; the API reads)

Example: `examples/results/99999/status.json`.
Schema: `schemas/status.schema.json`.

| `state` | Meaning | Written by |
|---------|---------|------------|
| `not_checked` | Nothing on disk yet | Nobody. The API reports it when there is no `status.json` |
| `running` | A command of the chain is running. `stage` says which | API (stages `download` and `orbit`), pipeline (stage `pipeline`) |
| `ready` | The feasibility check passed. No full run yet | Pipeline |
| `not_decodable` | The check says it cannot be decoded. `message` gives the reason | Pipeline |
| `decoded` | A full run finished or stopped at its time limit. All result files are complete | Pipeline |
| `failed` | A command broke. `message` says which one and why | Whoever noticed |

- `stage` is `download`, `orbit` or `pipeline` while `state` is `running`.
  Otherwise it is `null`.
- `step` and `step_name` are filled only in stage `pipeline`:

  | `step` | `step_name` |
  |--------|-------------|
  | 1 | Load data |
  | 2 | Check feasibility |
  | 3 | Sort messages |
  | 4 | Match against physics |
  | 5 | Write outputs |
  | 6 | Test decoder |

- Right before it starts the pipeline, the API writes `running` with stage
  `pipeline` and with `step` and `step_name` `null`, which the pipeline then
  replaces with step 1.
- `message` is one plain sentence for the user. It is `""` when there is
  nothing to say.
- `fields_found` is the number of entries in `fields.json` at this moment.
- The API writes this file before the pipeline starts and when a command
  fails. The pipeline writes it while it runs. Never both at the same time.

### `results/<norad>/fields.json` (Philipp writes; the API reads)

Example: `examples/results/99999/fields.json`.
Schema: `schemas/fields.schema.json`.

- The file is valid at every moment of a run. The list `fields` grows while
  the pipeline works, so the first fields can be shown early.
- `generated` is the time of the last change. This key has no `_utc`
  ending.
- `record` names the block of bytes the field sits in, for example
  `status body (16 B, starts after the radio header)`. `layout_notes` say
  where each block starts inside the message.
- `offset` counts from the first byte of that block, starting at 0. It does
  not count from the start of the message. It is `null` when the value has
  no fixed position, for example a number inside a text.
- `type` is short free text such as `u8`, `u16 LE`, `i16 LE`, `2 x u16 LE`.
- `confidence` starts with `high`, `medium`, `low` or `none`. A short note
  in brackets may follow. `none` means: the value exists, its meaning is
  unknown.
- `evidence` says in plain words why the field is believed. It is never
  empty.
- `independent` says whether the evidence is free of circular reasoning:
  - `yes`: none of the stated evidence rests on something that was fitted
    to this same field.
  - `partly`: some of it does, and at least one piece does not.
  - `no`: all of it does.

  The pipeline always writes one of these three.
- `columns` lists the columns of `decoded.csv` that hold this field's values.
  Usually one. Several when a field has parts, such as x, y and z. Empty
  when the field has no column.
  - A listed column holds the value after `formula`, in `unit`. If only the
    raw number is stored, `formula` is `raw` and `unit` describes the raw
    number, or the column is not listed.
  - Two fields may list the same column when the same quantity appears in
    two kinds of record. `record_type` in `decoded.csv` tells the rows
    apart.
  - Column names use lower case letters, digits and `_`. Ending the name
    with the unit is recommended (`batt_mv`, `temp_c`).
- If the meaning is unknown, `name` says so: `status flags (meaning unknown)`.
  No guessed names.
- `plot` is `""`. Charts are drawn by the detail view.
  Readers ignore this key.

### `results/<norad>/decoded.csv` (Philipp writes; the API reads)

Example: `examples/results/99999/decoded.csv`.

One row per record, with a header row. A message that holds several records
gives several rows. Every message gets at least one row, also when nothing in
it could be decoded.

These columns are always present:

| Column | Meaning |
|--------|---------|
| `frame_row` | Row number of the message in `frames.csv`, starting at 0. This is the link back to the original bytes |
| `frame_utc` | Receive time of the message, copied from `frame_utc` in `orbit_context.csv` (corrected if the station's clock was wrong) |
| `observer` | The station, copied from `frames.csv` |
| `time_quality` | Copied from `orbit_context.csv` |
| `duplicate` | `1` when the same payload (the message without radio header and trailing checksum) was already received in the 30 seconds before, by any station. That is one transmission heard twice. Otherwise `0` |
| `frame_len` | Length in bytes of the message as the pipeline used it, radio header included. It is shorter than in `frames.csv` when a trailing checksum was removed |
| `frame_type` | The pipeline's label for this kind of message. Letters, digits and `_` |
| `record_type` | Label of the record inside the message. May be empty |
| `record_index` | Position of the record inside its message, starting at 0. May be empty |
| `record_utc` | The time the record was made on board, when it carries its own clock. Otherwise empty |
| `rx_illum`, `rx_lat`, `rx_lon`, `rx_alt_km` | Copied from `orbit_context.csv`. They describe the moment of reception |

- Every other column holds decoded values. Every name listed under `columns`
  in `fields.json` exists here. Extra columns are allowed. Readers ignore
  columns they do not know.
- The time a value belongs to is `record_utc` when it is filled, otherwise
  `frame_utc`.
- A record cannot be made after it was received. When a calculated
  `record_utc` is more than 10 minutes later than `frame_utc`, the cell
  stays empty.
- Never join this file to `frames.csv` or `orbit_context.csv` by time. Use
  `frame_row`.
- The file may be missing until step 5. Once it exists, it is complete.

### `results/<norad>/log.md`, `report.md`, `decoder.ksy` (Philipp writes)

- `log.md`: the agent's decisions in order, in plain words. Free form. New
  entries are added at the end.
- `report.md`: plain-language summary, the table of fields, and what stayed
  unknown. Free form.
- `decoder.ksy`: a Kaitai Struct file that compiles with version 0.11 of the
  compiler.

### `reference/<norad>/` (made by hand; only the API reads)

A result that a person made by hand before the build. It gives a satellite
something to show as long as the pipeline has no decoded result for it. It
has the files and formats of `results/<norad>/`, without `status.json`.
`fields.json` must be there. The other files may be missing.

- The API serves it in place of the result files in `results/<norad>/` as
  long as the app's own state is not `decoded`. A run that is going on, that
  failed or that ended `not_decodable` never takes it away.
- The list entry then has `result.source` `reference` instead of `pipeline`.
  `result.generated` is the `generated` of the reference `fields.json`.
- What `state` and the status say depends on whether the app has run:
  - No `results/<norad>/status.json`: `state` is `decoded`. The status is
    made up by the API and says in `message` that it is a manual test.
  - Otherwise `state` and the status are the app's own (`running`, `ready`,
    `failed` or `not_decodable`), and `result` is filled all the same. The
    pages show that status at the top and the reference result below it.
- Every page that shows such a result says that it is a manual test and when
  it was made. It is never presented as a run of the app.
- No command reads or writes this folder. It is not committed. It lies in the
  repository root and can be moved with `ROSETTA_REFERENCE_DIR`.

## 5. API (Adrian writes; Simon's start page reads)

| Call | Answer |
|------|--------|
| `GET /api/satellites` | 200. Example `examples/api/satellites.json`, schema `schemas/api_satellites.schema.json` |
| `GET /api/satellites/<norad>/status` | 200. A status object (same schema as `status.json`) |
| `POST /api/satellites/<norad>/check` | 202. Starts download, orbit and the feasibility check. Answers with a status object |
| `POST /api/satellites/<norad>/decode` | 202. Starts whatever is still missing, then the full pipeline. Answers with a status object |

- When a run for that satellite is already active, `check` and `decode` do
  not start a second one. They answer 200 with the current status.
- A satellite that is not on the shortlist: 404 with the body of
  `examples/api/error.json`. Any other failure: 500 with the same body shape.
- While `state` is `running`, the start page asks for the status every
  2 seconds.
- Pages: the start page is `/`. The detail view of a satellite is
  `/satellite/<norad>`.
- What the start page shows for each state:

  | `state` | Button | Also shown |
  |---------|--------|------------|
  | `not_checked` | "Decode" (calls `decode`) | |
  | `ready` | "Decode" (calls `decode`) | |
  | `running` | none | `step_name` and `message` |
  | `decoded` | "View data" (opens `/satellite/<norad>`) | `result.source`, `result.generated` |
  | `not_decodable` | "View messages" (opens `/satellite/<norad>`) | The words "Nothing to decode" and `message` |
  | `failed` | "Try again" (calls `decode`) | `message` |

- `not_decodable` is a result, not a failure. Pages call it "Nothing to
  decode". The name of the state does not change.
- When `result` is filled while `state` is not `decoded`, it is a reference
  result (section 4, `reference/<norad>/`). The start page then shows "View
  data", `result.source` and `result.generated` in addition to what the
  table says for the state.

- `result.source` is `pipeline` for a result of the app and `reference` for a
  result made by hand (section 4, `reference/<norad>/`).
- Everything the detail view needs beyond this is internal to Adrian's part
  and not a contract.

## 6. How to check

A contract that nobody checks gets broken. So:

- **If your part writes a contract file:** add a test that runs your code and
  checks the output against this folder.
- **If your part reads a contract file:** build and test against the file in
  `contracts/examples/`. Never write your own sample of someone else's file.
- **Never import code from another person's folder.** Parts meet only
  through these files and the API.

What "checks against this folder" means:

- JSON files: validate against the schema in `schemas/` (JSON Schema, draft
  2020-12). Every common language has a library for that.
- `frames.csv`: every row has exactly four parts, part 1 is a valid time and
  part 2 is hex with an even number of digits.
- `orbit_context.csv`: the header is exactly the list in section 4, the
  number of rows equals `frames.csv`, `row`, `export_utc` and `observer`
  match that row, `rx_illum` and `time_quality` hold only allowed values,
  and `frame_utc` differs from `export_utc` only in `fixed_...` rows, by
  exactly the stated shift.
- `decoded.csv`: all fixed columns are present, the allowed values hold,
  every `frame_row` is a row of `frames.csv`, every row of `frames.csv`
  appears at least once, no `record_utc` is more than 10 minutes later than
  its `frame_utc`, and every column named in `fields.json` exists.
- `meta.json`: `message_count` equals the number of rows in `frames.csv`.

Adrian adds one check command to the repository in the first commit. It runs
these checks on a satellite folder and exits with 0 or an error. The
automatic build runs it on `contracts/examples/` and runs every part's tests
on each merge into `main`.
