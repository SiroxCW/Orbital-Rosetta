# Adrian: API, shared frame, detail views

Plan for WORK.md, section 4, "Adrian", "During the build", items 2 and 3.
Approved by Adrian on 18 December at about 13:15, with the changes and
answers that are worked in below.

Folders: `backend/api/`, `backend/check/`, `frontend/` without
`frontend/src/start/`, files in the repository root.

## Order

Every step is one small branch and one merge into `main`. The times are
targets, counted from an approval at about 13:15.

| Step | What | Target |
|------|------|--------|
| 0 | Fix: tests fail on Windows checkouts (line ends). Ready on `fix/line-endings` | at once |
| 1 | API, reading: `GET /api/satellites`, `GET /api/satellites/<norad>/status`. The frontend's API client and the 2-second status hook | 13:40 |
| 2 | API, running: `POST .../check`, `POST .../decode`, the chain as its own process | 14:20 |
| 3 | Shared frame: colours, layout, components | 14:55 |
| 4 | Detail view, base: header, field table with evidence, live progress, report, log, decoder download | 15:30 |
| 5 | The two evidence charts, then the health timeline | 15:55 |
| 6 | Orbit replay with day and night, then the magnetic map | 16:30 |
| 7 | Decode reveal: one message as bytes next to its decoded values | if time is left |

At 16:30 I stop adding features. What is not merged by then is left out.
The magnetic map is the first thing to drop, then the table from its end.
Every step leaves `main` working.

## Step 0: line ends on Windows

Max's plan reports 46 failing tests on his machine. Cause: Git for Windows
checks text files out with `\r\n`, the contract allows only `\n`, so the
contract check fails on `contracts/examples/`. Reproduced here with a clone
that uses `core.autocrlf=true`: 36 failed.

- `.gitattributes` with `* text=auto eol=lf`: Git writes `\n` on every
  system.
- The test helpers in `backend/check/tests/` wrote changed files through
  Python's text mode, which writes `\r\n` on Windows too. They now ask for
  `\n`.
- One new test that fails when the Git rule is missing.

After the merge, everyone on Windows has to restore the example files once,
because Git does not rewrite files it already checked out:

```
delete the folder contracts/examples and the file satellites.json
git checkout -- contracts/examples satellites.json
```

In the simulated clone this turned 36 failed into 77 passed. Not tested on a
real Windows machine. Max has to confirm.

## Step 1 and 2: the API

The four calls of contracts/README.md, section 5, with exactly those
answers. Every answer is validated against its schema before it is sent.

**Reading**

- `GET /api/satellites`: one entry for every number in `satellites.json`,
  in that order. Name and orbit record from `data/shortlist.json`, message
  numbers from `meta.json`, state from `status.json`, `result` from
  `fields.json` when the state is `decoded`.
- No `status.json` gives `not_checked`.
- A satellite that is not on the shortlist, or an address that is not a
  number: 404 with `{"error": ...}`. Anything unexpected: 500 with the same
  shape. No other error shape leaves the API.
- A broken file of one satellite does not break the list. That satellite is
  reported as `failed`, and `message` names the file and the problem.

**Running**

- `check` and `decode` start one separate process per satellite, the chain
  runner (`python -m backend.api.chain <norad> check|decode`). It runs
  `backend.fetch`, `backend.orbit` and `backend.pipeline` in order with the
  server's own Python and writes `status.json` between them. It is detached
  from the web server, so a deployment in the middle of a decode stops
  neither the running command nor the rest of the chain.
- A command runs when one of its files is missing or does not pass the
  contract check. `orbit` also runs whenever the download ran. Then
  `pipeline <norad> check` or `pipeline <norad>`.
- After every command the runner runs the contract check on the files of
  that command. Exit code 0 with a broken file ends the run as `failed`, and
  `message` names the file and the first problem.
- A command that fails ends the run as `failed` with
  `The download failed: <last line of its error output>`.
- "Already active" is decided by a file lock that the runner holds while it
  lives. It survives a restart of the web server and cannot be left behind
  by a crash. A run that died without a final state is reported as `failed`.
- The whole output of the commands goes to `results/.runs/<norad>.log`. The
  API never serves that file.
- New dependency: `filelock` (file locks that also work on Windows).
- When the web server starts and `data/shortlist.json` is missing or does
  not fit `satellites.json`, it starts the `shortlist` command in the
  background. A failure does not stop the app.

**For the frontend (in step 1, so Simon can use it at once)**

- `frontend/src/shared/api.ts`: the types of the API answers and one
  function for each of the four calls.
- `frontend/src/shared/hooks.ts`: hooks that ask again every 2 seconds
  while the state is `running`.

## Step 3: shared frame

Everything in `frontend/src/shared/`, so Simon's page and mine look like one
product.

- Colours and fonts as Tailwind theme values in `src/index.css`: surfaces,
  text, one accent, one colour for each of the six states, and sunlit,
  penumbra and eclipse. System fonts, no downloads from other servers.
- Components: `Layout`, `Button`, `Panel`, `StateBadge`, `Stat` (the
  counters on the start page), `Progress` (step, step name, message),
  `EmptyState` ("No data"), `ErrorNote`.
- `format.ts`: times shown as UTC, numbers.
- `README.md` in that folder: one usage line per component, for Simon's
  agent.

## Step 4 to 7: detail view

One page, `/satellite/<norad>`. It works for every state: it shows what is
on disk and "No data" for the rest. It always says when the result was made
and that the fields are hypotheses until the satellite's team confirms them.

Data comes from calls that are internal to my part (not a contract):
`/api/satellites/<norad>/fields`, `/decoded`, `/orbit`, `/frames/<row>`,
`/log`, `/report`, `/decoder`.

- **Base (step 4).** Name, number, state, time of the result. Field table:
  name, unit, type, position, confidence, evidence, independent or not.
  While the state is `running`: step, message and the fields as they
  arrive. `report.md` and `log.md` as text. Download of `decoder.ksy` when
  the file exists.
- **Evidence charts (step 5, first).** The two main proofs for the demo,
  live records only: the battery cells summed against the pack voltage,
  and the solar reading in sunlight against shadow.
- **Health timeline (step 5).** One chart per field with a column in
  `decoded.csv`, value over time (`record_utc` when filled, otherwise
  `frame_utc`). Points are coloured by `rx_illum`. Stored records
  (`record_utc` filled) are not coloured, because `rx_illum` describes the
  moment of reception, not the moment of the record. Rows with
  `time_quality` `bad` and duplicates are left out, and the chart says how
  many.
- **Orbit replay (step 6).** World map with every reception point from
  `orbit_context.csv`, coloured by `rx_illum`. A time slider moves through
  the messages, and the night side of the Earth is shaded for that moment.
  The sun's position is calculated in the API (plain code with a test).
  The page says that the shading is night on the ground, not the
  satellite's shadow.
- **Magnetic map (step 6, after the orbit replay, first to drop).** The same map, coloured by `mag_expected_nt`,
  labelled as the IGRF model value. Any decoded number column can be chosen
  instead, to compare a measured value with the model.
- **Decode reveal (step 7).** One real message as hex next to the values
  decoded from it. The message can be chosen.
- New dependencies: `echarts`, `world-atlas` and `topojson-client` (the
  outline of the continents, Natural Earth, public domain).
- Not planned: the reboot map from README-detailed.md. It is not in my list
  in WORK.md.

## Contract files

Read: `satellites.json`, `data/shortlist.json`, `data/<norad>/meta.json`,
`frames.csv`, `orbit_context.csv`, `results/<norad>/status.json`,
`fields.json`, `decoded.csv`, `log.md`, `report.md`, `decoder.ksy`.

Write: `results/<norad>/status.json`, only before a command starts and when
a command failed. Written to a temporary name, then renamed.

Not a contract file: `results/.runs/` (lock, record of the run, log).

## Tests

- pytest, no network. Each test works on a copy of `contracts/examples/` in
  a temporary folder.
- Every API answer is checked against its schema: all six states, no files
  at all, broken files, unknown satellite.
- The chain is tested with stand-in commands in my own test folder. They
  copy the example files into place, so no test runs another person's code.
  Cases: all commands succeed, each command fails, a command exits with 0
  but leaves a broken file, a second start while one runs, a runner that is
  killed.
- After every step the contract check runs on what the chain wrote.
- Frontend: `npm run build` (type check), and the pages opened in headless
  Chrome against the API on the example data. There is no test runner for
  the frontend. Everything that is calculated lives in the API and is
  tested there.
- By hand, once: stop the web server in the middle of a chain and see that
  the chain finishes.

## Assumptions

- `check` skips download and orbit in the same way as `decode` when their
  files are already there and valid.
- A satellite without an entry in `data/shortlist.json` and without
  `meta.json` is named `Satellite <norad>`. The schema asks for a text.
- The orbit record in the list comes only from `data/shortlist.json`.
  Without that file no satellite has a dot on the globe.
- The API does not stop a run and sets no time limit. The pipeline has its
  own.
- A pipeline started by hand in a terminal is not known to the API. Its
  `status.json` is shown as it is.
- For browsing the example satellite 99999, the API reads the shortlist
  from the file named in `ROSETTA_SATELLITES_FILE`. Default: `satellites.json`.

## Decided by Adrian

1. **Status before the pipeline starts.** The API writes `running`, stage
   `pipeline`, `step` and `step_name` `null`, message "Starting the
   pipeline.". One sentence in contracts/README.md says so.
2. **`data/shortlist.json` on the test instance.** The web server starts
   the `shortlist` command once at startup when the file is missing, in the
   background. A failure must not stop the app.
3. **Look.** Dark theme with high contrast.
4. **Orbit replay.** A flat world map. Simon builds his own globe in his
   part.
5. **Decode reveal.** No highlighted bytes today, so no new key in the
   contract.
6. **Real data.** `data/61784/` and `reference/61784/` are copied onto this
   machine by hand. The detail view is built on `reference/61784/`. Neither
   folder is committed.
