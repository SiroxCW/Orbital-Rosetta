# Plan: decoding pipeline (Philipp)

Folder: `backend/pipeline/`. Command: `uv run python -m backend.pipeline <norad> [check]`.
Written 18 December 2026, 13:10 CET. No product code exists yet.

## 1. What I build

A command that reads `data/<norad>/frames.csv` and `orbit_context.csv` and
writes `results/<norad>/`. Plain code does all parsing and statistics. Grok
judges the results. Every judgment is written to `log.md`.

The rule that keeps the result honest: **the model can only name a field
that passed a test run by code.** The model gets a table of measured
results and answers with a fixed JSON form (name, unit, formula,
confidence). The `evidence` text is built from the measured numbers, not
from the model's wording alone. If the model's answer is not valid JSON in
that form, it is asked once more. If it fails again, the field stays
"meaning unknown".

## 2. Contract files

| File | Read / write | How it is tested |
|------|--------------|------------------|
| `data/<norad>/frames.csv` | read | against `contracts/examples/data/99999/` |
| `data/<norad>/orbit_context.csv` | read, columns by name | against `contracts/examples/data/99999/` |
| `results/<norad>/status.json` | write | test runs the command, then the check command |
| `results/<norad>/log.md` | write | test: exists, grows, never shrinks |
| `results/<norad>/fields.json` | write | check command (schema) after every change of the file |
| `results/<norad>/decoded.csv` | write | check command |
| `results/<norad>/report.md` | write | test: exists, names every field of `fields.json` |
| `results/<norad>/decoder.ksy` | write | compiled and run on all messages (step 6) |

All files are written to a temporary name and then renamed. Folders follow
`ROSETTA_DATA_DIR` and `ROSETTA_RESULTS_DIR`. I import nothing from another
person's folder. The tests call the check command as a separate process.

## 3. Modules

```
backend/pipeline/
  __main__.py     arguments, exit code, one line on the error output on failure
  run.py          runs the steps in order, keeps the time limit
  inputs.py       reads frames.csv and orbit_context.csv
  outputs.py      status.json, log.md, fields.json, decoded.csv, report.md (one-step writes)
  grok.py         one function: prompt in, checked JSON out. Reads config.json
  feasibility.py  step 2
  framing.py      step 3: radio header, checksum, duplicates, message types
  candidates.py   step 3: where values start and end, byte order
  physics.py      step 4: the four tests
  decoder.py      step 6: write, compile and test decoder.ksy
  tests/
```

## 4. Order of work

Each step ends with: tests, check command, merge into `main`. After every
merge `pipeline <norad>` must end with exit code 0 and valid files, so the
demo on `main` never breaks.

| # | Step | What is in it | Target (CET) |
|---|------|---------------|--------------|
| 1 | Load data | Read both files. One call to Grok ("answer with OK"). Write `status.json` and `log.md`. Proves key, credits and the file formats | 13:45 |
| 2 | Check feasibility | Code measures: number of messages, randomness of the bytes after the constant start, share of readable text. Grok gets these numbers and answers `ready` or `not_decodable` with one sentence. Hard limits in code come first: under 1,000 messages is always `not_decodable`. With `check` the command stops here | 14:15 |
| 3 | Sort messages | Remove the radio header (the constant start, checked against the AX.25 layout). Remove a trailing 2-byte checksum only when it verifies as a checksum of the bytes before it. Mark duplicates (same payload within 30 s). Group messages into types by header, length and first bytes. Label text from ground software as its own type. Per type: find where values start and end from how each byte changes. Also write a first `fields.json` (may be empty) and `decoded.csv` with the fixed columns, so a full run already ends in `decoded` | 15:15 |
| 4a | Values that add up | Search each message type for a + b (+ c ...) = d over all messages. Grok names the group | 15:45 |
| 4b | Sunlight and shadow | Compare each candidate in `sunlit` and `eclipse` rows. Live messages only, `time_quality` `ok` or `fixed_...` only, duplicates left out. Grok decides between current, voltage and so on. Each confirmed field goes into `fields.json` at once | 16:30 |
| 4c | Slow values | Values that swing once per orbit: temperatures. Counters and clocks. Only if time is left | after 4b |
| 4d | Magnetic field | Three neighbouring values whose combined size follows `mag_expected_nt`. Only if time is left | after 4c |
| 5 | Write outputs | Decoded values into `decoded.csv`, `report.md` with the field table and what stayed unknown | with 4a |
| 6 | Test decoder | Write `decoder.ksy`, compile it, run it on all messages, compare with `decoded.csv`. If the compiler is missing or the comparison fails, `report.md` says "decoder not tested". It is never called tested without the comparison | if time is left |

Must have by the feature stop at 16:30: steps 1 to 4b and 5.

Time limit: the run checks the clock between tests. When the limit is
reached, it stops testing, writes outputs from what it has and ends in
`decoded`. Default 10 minutes, see question 3.

## 5. Rules I build in

- Unknown stays unknown. A value with no passed test is written as
  `<type> at offset <n> (meaning unknown)` with confidence `none`, or left
  out.
- `independent`: a test that was used to set the scale or the name of a
  field is listed as calibration and does not count as proof. The value is
  `yes`, `partly` or `no` by the rule in the contract.
- Stored records (several records with their own clock in one message) are
  kept apart from live messages. Sunlight statistics use live messages
  only.
- `decoded.csv` is linked by `frame_row` only. Nothing is joined by time.
- Every message gets at least one row in `decoded.csv`, also when nothing in
  it could be decoded.
- The Grok key is read from `config.json` and never printed or logged.
  Requests are capped per run (40) and each one is listed in `log.md`
  without the key.
- Failure: exit code other than 0 and one line on the error output.

## 6. Tests

All tests are offline and fast. Grok is replaced by a fixed answer in tests.

- Contract: run `pipeline 99999 check` and the full `pipeline 99999` into a
  temporary folder, then run `python -m backend.check 99999` on it. The
  example has 7 messages, so `check` must end in `not_decodable` with a
  valid `status.json`.
- To let the 7 example messages pass through steps 3 to 5 in a test, the
  minimum number of messages is a parameter of the function. The command
  line always uses 1,000.
- Unit tests for the statistics (checksum, duplicates, sums, sunlight test)
  use short lists of numbers and bytes written in the test. These are
  inputs of my own functions, not samples of another part's file.
- Real data: `pipeline 61784` run by hand, then the check command. Not part
  of the automatic tests, because `data/` is not committed. The result goes
  into my report at every merge.

## 7. What the real data looks like (measured, `data/61784/frames.csv`)

- 25,330 messages from 75 stations. One station (EU1XX-KO33ru) delivered
  18,943 of them.
- 23,210 messages start with the same 16 bytes ending in `03 F0`, which is
  the AX.25 radio header.
- Most common lengths: 149 bytes (7,406), 17 (6,545), 145 (3,650), 151
  (1,324). So there are several message types.
- 915 messages are the text `Error_CRC` and 770 are `Frame error!`. That is
  text from ground software, not from the satellite.

## 8. Open questions

For Philipp:

1. `config.json` has `"grok_model": "Grok 4.7"`. The API knows the model as
   `grok-4.7`. The key can also use `grok-4.6`, `grok-4.5`, `grok-4.3` and
   `grok-4.20-0309-reasoning`. Which one did Adrian announce? The value has
   to be the id with the hyphen.

For Adrian (contract and deployment):

2. `fields.json` needs the key `satellite` (the name). The contract lets the
   pipeline read only `frames.csv` and `orbit_context.csv`. The name is in
   `meta.json`. May the pipeline read `name` from `meta.json`? Until this is
   answered I cannot fill that key correctly. Steps 1 and 2 do not need it.
3. Time limit: I plan the environment variable `ROSETTA_PIPELINE_MINUTES`,
   default 10. Does the API need to set it, and is 10 minutes right for the
   demo?
4. `started_at_utc`: the API writes `status.json` before the pipeline starts.
   I plan to keep `started_at_utc` from that file when its state is
   `running`, and to use my own start time otherwise. Correct?
5. When the pipeline itself breaks: I plan to write `state: failed` with the
   reason before I exit with a non-zero code. The API may then write the
   same again. Correct?
6. Does the test instance read the Grok key from `config.json` in the
   repository root, the same way as on my machine?
7. Is the Kaitai Struct compiler 0.11 installed on the test instance? It is
   needed for step 6 only.

For Simon:

8. I need `data/61784/orbit_context.csv` to test steps 3 to 5 on real data.
   Steps 1 and 2 work without real orbit data. If it is not there by about
   14:15, I continue on the example data and step 4b cannot be tested on
   real data until it arrives.
