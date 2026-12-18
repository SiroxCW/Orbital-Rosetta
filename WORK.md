# WORK.md

Who builds what at the hackathon on Friday, 18 December 2026, 12:00 to 18:00 CET.

Read these files in this order:

1. AGENTS.md: the rules (branches, merging, secrets, contracts).
2. This file: which part is yours.
3. contracts/README.md: the exact format of everything you hand to someone
   else or receive from someone else.
4. README.md and README-detailed.md: what the product is.

## 0. Start here

### For Simon, Max and Philipp

1. Install git, uv and Node.js 20 or newer. Clone the repository and open it
   with your AI agent. Your agent can do the installing for you.
2. Tell your agent exactly this, with your own name:

   > Read AGENTS.md and follow it. I am Max.

3. The agent sets up the project, writes a plan and stops. Read the plan. If
   it makes sense to you, tell your agent: "The plan is approved. Build it."
   You can ask Adrian for a second look, but you do not have to.
4. After every merge, look at the Actions tab on GitHub. If the newest run is
   red, tell your agent to fix that before anything else.
5. Stuck for more than 15 minutes: ask Adrian.

What you need on your own machine, in a file called `config.json` in the
repository root. This file is never committed.

| Person  | Needs |
|---------|-------|
| Max     | The SatNOGS DB token. Adrian gives it to you |
| Philipp | The Grok API key and the model name. Adrian gives you both at 12:00 |
| Simon   | Nothing |

```
{
  "satnogs": "the SatNOGS DB token",
  "grok": "your Grok API key",
  "grok_model": "the model name Adrian announces"
}
```

The pipeline can ask Claude in place of Grok. These entries of `config.json`
choose the model:

| Entry | Meaning |
|-------|---------|
| `provider` | `grok` or `claude`: the model the pipeline asks. Without this entry it is Grok |
| `claude` | The Claude API key. Needed when `provider` is `claude` |
| `claude_model` | The name of the Claude model, as the Claude API expects it. Needed when `provider` is `claude` |
| `claude_effort` | Optional. `low`, `medium`, `high`, `xhigh` or `max`. It is sent to Claude as the effort level. Without it the model's own default applies. Which levels a model accepts is decided by the API |

```
{
  "satnogs": "the SatNOGS DB token",
  "provider": "claude",
  "claude": "your Claude API key",
  "claude_model": "the name of the Claude model",
  "claude_effort": "low"
}
```

`claude` is a token like `satnogs` and `grok`: never print it, never log it,
never commit it. The agent log and the report of every run name the
provider, the model and the effort.

Simon and Philipp also need the real SamSat data. Adrian sends you
`samsat-data.zip`. Unzip it in the repository root, so that
`data/61784/frames.csv` exists.

### For AI agents

Your human told you who they are. Do this, in this order:

1. Read the files listed at the top of this file.
2. Work only on your human's part and inside that person's folders (section
   2). If you need a change in someone else's folder or in `contracts/`, tell
   your human instead of making it yourself.
3. Check that the first commit is on `main`: `pyproject.toml` and
   `frontend/package.json` must exist. If they do not, tell your human that
   Adrian's first commit is missing, and wait.
4. Set up: `uv sync`, then `cd frontend && npm install`. Run
   `uv run pytest -q` to see that the project works.
5. Check that your human has what the table above lists for them. If
   something is missing, say exactly what and stop until it is there. Never
   print a token.
6. Create your branch and write your plan into `plans/<name>.md`: what you
   will build and in which order, which contract files you read and write,
   how you test it, and your open questions. Push the branch. Then stop and
   ask your human to read the plan. **Write no product code before your human
   says the plan is approved.**
7. Build in the order given in your part (section 4). After every step: run
   the tests and the contract check, then merge into `main` as AGENTS.md
   describes. Small merges, often.
8. After every merge, ask your human whether the run on GitHub is green. A
   red run comes first.
9. When the "Done when" list of your part is met, tell your human and take
   the next item from section 7.

## 1. What must work at 18:00

1. The start page shows our shortlist of satellites on a globe and in a list.
2. Picking a satellite that is already decoded and pressing "View data" opens
   the detail view.
3. Picking another satellite and pressing "Decode" downloads its messages, runs
   the decoding pipeline, shows progress and ends in the detail view.

## 2. Who does what

| Person  | Part | Folders and files |
|---------|------|-------------------|
| Simon   | Start page, orbit calculations | `frontend/src/start/`, `backend/orbit/` |
| Max     | Data download | `backend/fetch/`, `satellites.json` |
| Philipp | Decoding pipeline (the AI agent) | `backend/pipeline/` |
| Adrian  | Detail views, look of the whole app, API between frontend and backend, contracts, deployment, final review | `frontend/src/detail/`, `frontend/src/shared/`, everything else in `frontend/`, `backend/api/`, `backend/check/`, `contracts/`, `deploy/`, `.github/`, files in the repository root |

Tests live next to the code, in a `tests/` folder inside your own folder.
They run on every merge into `main`, so they must be fast and must not use
the network.

How the parts connect:

```
Start page (Simon)
  |-- "View data" ---------------------------------------------> Detail view (Adrian)
  |-- "Decode" --> Download (Max) --> Orbit (Simon) --> Pipeline (Philipp) --> Detail view (Adrian)
```

## 3. Handovers

**The exact formats are in contracts/README.md, with an example file and a
schema for each one. That folder is the only place where formats are defined.**
This section is only the overview.

Each backend part is a command. It takes a satellite number (NORAD number, for
example 61784), reads files and writes files. It runs on its own from the
command line, so it can be tested without the other parts. Adrian's API runs
the commands in order when someone presses "Decode".

| Command | Owner | Reads | Writes |
|---------|-------|-------|--------|
| `shortlist` | Max | `satellites.json` | `data/shortlist.json` |
| `fetch <norad>` | Max | SatNOGS, SatChecker | `data/<norad>/frames.csv`, `tle_history.json`, `meta.json` |
| `orbit <norad>` | Simon | `frames.csv`, `tle_history.json` | `data/<norad>/orbit_context.csv` |
| `pipeline <norad> check` | Philipp | `frames.csv`, `orbit_context.csv` | `results/<norad>/status.json`, `log.md` |
| `pipeline <norad>` | Philipp | `frames.csv`, `orbit_context.csv` | everything in `results/<norad>/` |

Stack:

- Backend: Python 3.12, FastAPI, packages managed with `uv`.
- Frontend: one React app with TypeScript, Vite and Tailwind CSS. three.js
  through react-three-fiber for the globe. ECharts for charts.
- One process serves the API and the built frontend on port 8010.

Real command lines, all from the repository root:

```
shortlist:   uv run python -m backend.fetch shortlist
fetch:       uv run python -m backend.fetch 61784
orbit:       uv run python -m backend.orbit 61784
pipeline:    uv run python -m backend.pipeline 61784          (add "check" to stop after the feasibility check)
check:       uv run python -m backend.check 61784             (contract check for data/61784 and results/61784)
             uv run python -m backend.check shortlist         (contract check for satellites.json and data/shortlist.json)
tests:       uv run pytest -q
backend:     uv run uvicorn backend.api.main:app --reload --port 8010
frontend:    cd frontend && npm install && npm run dev
```

`data/` and `results/` are created while the app runs. They are not committed.

`reference/<norad>/` holds a result that was made by hand before the build.
For 61784 it is a manual test from 16 December 2026. The API shows it as long
as a satellite has no decoded result of its own, also under a run that is
going on or has failed, and every page marks it as a manual test. It is not
committed either. Details: contracts/README.md, section 4.

When a command fails after "Decode" was pressed, the status shows the last
line of its error output. Everything else the command printed is in
`results/.runs/<norad>.log`.

How a mismatch is prevented:

- If you write a contract file, your tests check your output against
  `contracts/`.
- If you read a contract file, you build and test against the example in
  `contracts/examples/`. You never write your own sample of someone else's
  file.
- Nobody imports code from another person's folder.
- The automatic build runs these checks on every merge into `main`.
- Only Adrian changes a contract. If one does not fit, stop and tell him.

### The test instance

Every merge into `main` goes live on the shared test instance on its own
(deploy/README.md). A merge whose tests fail, or whose app does not start,
is not deployed: the run turns red on GitHub and the last working version
stays online. If your merge turns the run red, fix it before anything else.

### Sample data

- Nobody waits for another part. Everyone builds against
  `contracts/examples/` and, for real data, against SamSat-Ionosphere
  (satellite 61784). Adrian hands out `data/61784/` with `frames.csv`,
  `tle_history.json` and `meta.json`, so orbit and pipeline can run on real
  data from the first minute.
- The detail view shows `results/<norad>/` when a finished run exists. It
  always says when the result was made.

## 4. The parts

### Simon: start page and orbit calculations

**A. Start page** (`frontend/src/start/`)

- A list of the shortlist satellites and a globe showing the same satellites.
  Data comes from `GET /api/satellites`.
- Clicking a row or a dot opens a card: name, number of messages, state and
  one button. Which button belongs to which state is in contracts/README.md,
  section 5.
- After "Decode", ask for the status every 2 seconds and show the progress.
  When the state is `decoded`, link to `/satellite/<norad>`.
- Three counters on top: satellites sending messages (1,764), already readable
  (210), decoded by Orbital Rosetta (counted from the API answer). The first
  two are from the SatNOGS statistics of 15 December 2026. Show that date.
- Dots on the globe are real positions, calculated from the orbit record in
  the API answer. A satellite without an orbit record gets no dot. No
  decorative dots.
- Until the API exists, build against `contracts/examples/api/satellites.json`.

**B. Orbit calculations** (`backend/orbit/`)

- Command `orbit <norad>`: writes `orbit_context.csv`.
- For every message: where the satellite was, whether it was in sunlight or
  shadow, the expected strength of Earth's magnetic field at that point (IGRF
  model), and how high above the horizon the satellite was for the receiving
  station. The station position comes from the locator at the end of the
  station name.
- For each message, use the orbit record closest in time. Never one record
  for the whole period.
- `time_quality` is `bad` when the satellite was more than 2 degrees below the
  station's horizon. That means the timestamp is wrong.
- Optional, after everything else works: find stations whose clock is off by
  whole hours, correct the time and mark the row `fixed_...`. The contract
  describes how.
- This is plain code with tests. No AI model at runtime.

Order: first version of the start page (list, card, buttons), then B, then the
globe. The pipeline needs B for its sunlight test, so aim for 14:00.

Done when:
- All three flows in section 1 can be started from the start page.
- `orbit 99999` on the example data passes the contract check.
- For SamSat-Ionosphere, most messages have the satellite above the horizon.

### Max: data download

Folder `backend/fetch/`. Two commands: `shortlist` and `fetch <norad>`.

Sources:
- Messages: `https://db.satnogs.org/api/telemetry/?satellite=<norad>&format=json`
  with the header `Authorization: Token <the token>`. The answer comes in
  pages and the service slows you down when you ask too fast.
- Orbit history: `https://satchecker.cps.iau.org/tools/get-tle-data/?id=<norad>&id_type=catalog`
  (no login).
- Gaps in the orbit history: SatNOGS Network observations,
  `https://network.satnogs.org/api/observations/?norad_cat_id=<norad>`. Each
  observation carries the orbit record that was used. About 60 requests per
  hour are allowed.
- Newest orbit records for the shortlist: `https://db.satnogs.org/api/tle/`.

Steps:
1. Put the SatNOGS DB token that Adrian gives you into your local
   `config.json`. This file is never committed. Never print or log the token.
   The test instance uses the same token, so both share one request limit.
2. Download the messages for 61784 (about 25,000) and measure how long it
   takes. Tell the team the result as soon as you have it.
3. Save every answer to disk. Running the command again downloads only what is
   new.
4. If `data/<norad>/` already holds an export file from the SatNOGS website,
   use it and set `source` to `export`. This is the fallback when the API is
   too slow.
5. Write `frames.csv` sorted by time, oldest first. Do not remove or change
   any message.
6. Download the orbit history. If the first message is older than the first
   orbit record, fill the gap from SatNOGS Network. For 61784 the messages
   start on 5 November 2024 and SatChecker starts on 6 December 2024.
7. Maintain `satellites.json`, the shortlist: 61784, 69872, 69939, 54364,
   41783. More candidates if there is time: 98197, 60957, 60952, 100892,
   53807, 43743, 39427, 35932. The `shortlist` command writes the name and
   the newest orbit record of each one into `data/shortlist.json`.

Done when:
- `fetch 61784` writes all three files, with about 25,000 messages, and they
  pass the contract check.
- A second run makes no request for data that is already on disk.
- It works for one more satellite from the shortlist.
- No token appears in git, in logs or in any output.

### Philipp: decoding pipeline

Folder `backend/pipeline/`. Command `pipeline <norad>`: writes
`results/<norad>/`. With the extra word `check` it stops after the feasibility
check. This is the AI agent, the core of the product. It runs on Grok.

Before building: have your agent write the plan. Asking Adrian for a look is
worth it for this part.

Build in this order. Merge after every step. The step numbers are the ones
shown to the user as progress.

1. **Load data.** Read `frames.csv` and `orbit_context.csv`, make one call to
   a Grok model, write `status.json` and `log.md`. This proves that credits
   and access work.
2. **Check feasibility.** Is the data random noise (encrypted)? Is it already
   plain text? Are there enough messages? Result: `ready` or `not_decodable`
   with the reason. This takes minutes, not an hour.
3. **Sort messages.** Mark duplicates, remove the radio header, separate
   message types, find where values start and end. Code does the statistics,
   the model judges.
4. **Match against physics**, in this order:
   1. Values that add up (battery cells add up to the pack).
   2. Values that follow sunlight and shadow.
   3. Temperatures and other slow values.
   4. Magnetic field.
   Write each confirmed field into `fields.json` right away, with its
   evidence, so the detail view can show the first fields while the run goes
   on.
5. **Write outputs.** `decoded.csv` and `report.md`.
6. **Test decoder.** Write `decoder.ksy`, compile it, run it on all messages
   and compare with `decoded.csv`.

Must have: steps 1 to 4 with the first two tests. Everything after that makes
the result better.

Rules (details in AGENTS.md, section 5):
- Unknown stays unknown. No guessed names.
- Every field is stored with its evidence.
- For anything that depends on time, leave out rows where `time_quality` is
  `bad` or `unchecked`.
- Link every decoded row to its message with `frame_row`. Never join files
  by time.
- Some satellites replay stored records next to live messages. Stored records
  carry their own clock. For sunlight statistics use live messages only.
- A decoder that compiles is not a tested decoder.
- Add a time limit, so a demo run can stop cleanly and keep what it found.

Done when:
- `pipeline 61784` finishes and every file it wrote passes the contract
  check.
- `pipeline 99999 check` on the example data ends with a valid `status.json`.

### Adrian: detail views, look, API, contracts, deployment, review

Before 12:00:
- Decide the tech stack.
- Have `data/61784/` ready to hand out: `frames.csv`, `tle_history.json` and
  `meta.json` in the contract format.
- Set up deployment as described in deploy/README.md and test it with a
  push. Tokens stay on the server, not in the repository.

At 12:00:
- Put the Grok API key and the model name into `config.json` on the server
  (`~/services/Orbital-Rosetta/shared/config.json`) and give both to Philipp.
- Send `samsat-data.zip` to Simon and Philipp.

At 12:00, the first commit on `main`, before anyone else branches. It is the
empty frame of the app. The deployment switches from its placeholder page to
the real app as soon as `backend/api/main.py` exists, so all of this has to be
in one commit:

- `pyproject.toml` in the repository root: Python 3.12 with FastAPI, uvicorn,
  pytest and a JSON Schema library. Plus the lock file.
- `backend/api/main.py` with an object called `app`. It answers `/` with the
  built frontend from `frontend/dist` and serves the API under `/api`.
  **If `/` does not answer with status 200, the deployment goes back to the
  previous version and the run turns red.**
- `backend/fetch/`, `backend/orbit/` and `backend/pipeline/`, each as a
  command that runs and says "not built yet". The owners fill them in.
- `backend/check/`: the contract check from contracts/README.md, section 6,
  with a test that runs it on `contracts/examples/`.
- `frontend/`: one React app (TypeScript, Vite, Tailwind) whose `build`
  script writes to `frontend/dist`. Two pages: `/` and `/satellite/<norad>`.
  Folders `src/start/`, `src/detail/` and `src/shared/`. In development,
  calls to `/api` are passed on to port 8010.
- `satellites.json` with the shortlist, and an empty `plans/` folder.

The commit is good when the run on GitHub is green and the test instance
shows the new frame instead of the placeholder. Only then the others branch.

During the build:
1. Answer questions about plans when someone asks.
2. App frame, shared styles and components (`frontend/src/shared/`) and the
   API (`backend/api/`). The others need these first. The API starts the
   commands as separate processes, so a deployment in the middle of a decode
   does not stop it.
3. Detail views (`frontend/src/detail/`): orbit replay with day and night, health
   timeline, magnetic map, decode reveal. Real data only. Where there is no
   data, show "no data".
4. Polish the start page.
5. Final review of all code, then testing with everyone.

## 5. Look and design

One person owns the look, so the app feels like one product. That is Adrian.

- Everyone else: build plain, working pages with the shared styles and
  components from `frontend/src/shared/`.
- No own colours, fonts or UI libraries. Tell your agent the same.
- Ideas for layout or wording are welcome. Tell Adrian.

## 6. Schedule (CET)

| Time  | What |
|-------|------|
| 12:00 | Kickoff. Adrian pushes the first commit. Everyone else logs in to Grok Build, checks that credits work and reads the files listed at the top. |
| 12:15 | Branch from the first commit. Each agent writes a plan for its part into `plans/<name>.md`. Its human approves it. Then build. |
| 14:00 | First integration: everything merged, the chain runs once for 61784 on the test instance. |
| 16:30 | Feature stop. From now on only fixes and polish. |
| 17:00 | Test together on the test instance. Record a backup video of the working flow. |
| 17:30 | Code stop. `main` is the demo. |
| 18:00 | Judging. |

Merge small and often (AGENTS.md). Do not keep work on your branch until the
end.

## 7. When you are done

Tell the team, then take the next open item:

1. Run a second satellite through download, orbit and feasibility check
   (69872, 69939, 54364, 41783).
2. Station clocks: find stations whose timestamps are off by whole hours and
   correct them instead of dropping the rows (the optional point in Simon's
   part B).
3. Empty states and error messages in the UI.
4. Help whoever is furthest from finished.

## 8. If you are stuck

Stuck for more than 15 minutes: say so and ask Adrian. Asking early is faster
than fixing late.
