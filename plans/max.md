# Max: data download

Plan for `shortlist` and `fetch <norad>`. No product code until this plan is approved.

Owner folders: `backend/fetch/`, `satellites.json`. Tests live in `backend/fetch/tests/`.

## What is already true

- `pyproject.toml` and `frontend/package.json` are on `main`. Adrian's first commit is there.
- `uv sync` and `cd frontend && npm install` both finished.
- `config.json` has a non-empty `satnogs` value. It is not printed here and it will not be committed.
- `satellites.json` already lists 61784, 69872, 69939, 54364, 41783.
- `uv run pytest -q` on this machine: 30 passed, 46 failed. Every failure is `has line ends other than \n` in files Git checked out with Windows line endings. The contract requires `\n`. This is in Adrian's examples and checker, so I will not edit those files. My own writer will emit `\n`, and my tests will check files I wrote, not the checked-out examples.

## Contract files

Read:

- `satellites.json` (the shortlist in the repository root)

Write:

- `data/shortlist.json`
- `data/<norad>/frames.csv`
- `data/<norad>/tle_history.json`
- `data/<norad>/meta.json`

Checked with `uv run python -m backend.check`, run as a separate program. I will not import `backend.check` or any other person's folder.

Shapes I will follow, from `contracts/examples/` and the schemas:

- `frames.csv`: no header, four `|` parts, time `YYYY-MM-DD HH:MM:SS`, hex unchanged, observation id or an empty cell, station unchanged. First write is oldest first. After that, existing rows stay where they are. New rows are appended. Nothing is deleted.
- `tle_history.json`: list, oldest `epoch_utc` first, no duplicate epoch, `line1` and `line2` kept at 69 characters, `source` one of `satchecker`, `satnogs_network`, `satnogs_db`. `epoch_utc` is the epoch stored inside `line1`, rounded to the second.
- `meta.json`: `message_count` equals the row count, first and last times from the file, `source` is `api` or `export`.
- `shortlist.json`: same order as `satellites.json`. `tle` is `null` when no orbit record was found. No extra keys.

Files are written to a temporary name in the same folder, then renamed. `ROSETTA_DATA_DIR` is honoured so tests write to a temporary folder.

## Build order

Each step is its own small branch, merged only when its tests pass.

1. **Turn saved answers into the three data files.** No network. A fake telemetry page, a fake SatChecker answer and a fake Network page (invented numbers, clearly fixtures) become `frames.csv`, `tle_history.json` and `meta.json`. A test runs the check command on that output.
2. **Cache and resume.** Every response is stored under `data/<norad>/cache/` (not a contract file, never committed). A second run reads the cache and makes no request for a page already stored. HTTP 429 waits and retries. A failed page does not publish a half-written contract file.
3. **`fetch <norad>` against the real services, for 61784.** Measure wall time and page count, then tell the team before doing anything else. About 25,000 messages is the expected size. The test instance shares this token's request budget, so this run is the one measurement, then the cache serves repeats.
4. **Orbit history.** SatChecker first. If the oldest message is older than the oldest SatChecker record, fill only that gap from SatNOGS Network (about 60 requests per hour). For 61784 the messages start on 5 November 2024 and SatChecker starts on 6 December 2024. A rate limit stops the command with a one-line error and leaves the cache, so the next run continues. Exit 0 only when `tle_history.json` is complete.
5. **`shortlist`.** Read `satellites.json`. One cached call to `https://db.satnogs.org/api/tle/` supplies the newest orbit record. Write `data/shortlist.json` in that same order.
6. **One more satellite** from the five, after 61784 is cached and checked. Candidates past those five wait until the "Done when" list is met.

## How a message is stored

From the telemetry API (`https://db.satnogs.org/api/telemetry/?satellite=<norad>&format=json`, header `Authorization: Token …`):

- Receive time: the documented `timestamp`, converted from `…Z` to the CSV form. Fractions of a second are truncated, not rounded. A timestamp that is not a real UTC time fails the command. The message is not dropped and the file is not published.
- Hex: the documented `frame`, unchanged.
- Station: the documented `observer`, unchanged.
- Observation id: filled only if the first saved page has a field that the current SatNOGS DB schema names as the observation id. Otherwise the cell stays empty. I will not invent a key.

Pagination: the first saved page decides the mechanism. I will follow a `Link` header with `rel=next`, or a `next` URL in the JSON body, whichever that page actually has. I will not keep using `?page=` if the body uses a cursor. Pages are cached raw. The first `frames.csv` is sorted oldest first only after the last page is in the cache. Later runs append new rows and do not reorder.

## How an orbit record is stored

- SatChecker: `https://satchecker.cps.iau.org/tools/get-tle-data/?id=<norad>&id_type=catalog`. Use `tle_line1`, `tle_line2` from each item in `data`. `source` is `satchecker`.
- Gap fill: `https://network.satnogs.org/api/observations/?norad_cat_id=<norad>`, limited to the gap. `source` is `satnogs_network`. The TLE lines are taken from the field the first saved observation page actually uses for the orbit record that was used. If that field is not obvious, I stop and ask before spending the hourly budget.
- Newest record for the shortlist: `https://db.satnogs.org/api/tle/`. `source` in `tle_history.json` is `satnogs_db` when a fetch stores one. The shortlist object has no `source` key, matching the schema.
- A line that is not 69 characters, or whose epoch cannot be read from `line1`, is skipped and named in the error output. Duplicate epochs: keep one. The satellite number inside the lines is not filtered.

The satellite name comes from the SatNOGS DB satellite record's `name` when that key is present. If it is absent, I stop and ask. I will not take the name from the TLE title line as a substitute unless you say so.

## Export fallback

If the telemetry API is too slow or keeps failing, and `data/<norad>/export.csv` is already there, that file is the SatNOGS website export. It already has the four parts. The first write sorts it oldest first, saves it as `frames.csv`, and sets `meta.json` `source` to `export`. No telemetry requests in that case.

## Tests

No test uses the network. A fake transport records the URLs it was asked for and can return 429.

- Contract check passes on the three files and on `data/shortlist.json`.
- A second run with a warm cache asks the transport for nothing already cached.
- Existing frame rows stay in place when a new page is appended.
- The token string never appears in a written file, in stdout, or in stderr.
- 429 is retried. A still-failing download leaves the previous contract files untouched.

## Assumptions

- HTTP via the Python standard library. No new dependency.
- Cache directory is `data/<norad>/cache/` and `data/cache/` for the shared TLE list. Not committed.
- The website export, when used, is named `export.csv`.
- Fractions of a second on a timestamp are truncated.
- I do not add the extra candidate satellites (98197 and the rest) in the first pass.

## Open questions

1. Is `export.csv` the right name for a website export sitting in `data/<norad>/`?
2. If the telemetry objects have no observation id, is an empty part 3 acceptable for every row? The contract allows an empty cell. I want that confirmed before 61784 is written.
3. For the Network gap, may I add the documented `start` and `end` query parameters so the 60-request budget is spent only on the missing month? The URL in WORK.md has `norad_cat_id` only.
