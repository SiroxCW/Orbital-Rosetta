# Deployment

Every push to `main` goes live on the test instance. Owner: Adrian.

## What happens on a push

1. GitHub starts the workflow `.github/workflows/deploy.yml` on the runner
   that is installed on the server.
2. `deploy/deploy.sh` updates the files, installs packages, builds the
   frontend and runs `deploy/check.sh`.
3. If that worked, the service restarts and the script asks the app whether
   it answers.

A failing build or check is not deployed: the running version keeps running.
A version that does not answer after the restart is replaced by the previous
one. In both cases the run is red on GitHub.

## What the code must provide

The deployment only works when the repository has these. They are part of
the first commit (WORK.md, section 4, Adrian).

- `pyproject.toml` in the repository root, with uvicorn and pytest among the
  packages. `uv sync` installs from it.
- `backend/api/main.py` with an object called `app`. As long as this file
  does not exist, the placeholder page is served instead.
- The app answers `http://127.0.0.1:8010/` with status 200. That is the
  health check. If it fails, the previous version goes back live.
- `frontend/package.json` with a `build` script that writes to
  `frontend/dist`.
- Tests that are fast and do not use the network. `deploy/check.sh` runs
  `uv run pytest -q` before every deployment.

## On the server

```
~/services/Orbital-Rosetta/
  app/       the files of the deployed commit (never edit by hand)
  shared/    survives every deployment
    config.json   tokens
    data/         downloaded messages and orbit data
    results/      pipeline results
```

- The app listens on `127.0.0.1:8010`. The tunnel points to
  `http://localhost:8010`.
- `config.json` is linked into `app/`. `data/` and `results/` are passed
  through `ROSETTA_DATA_DIR` and `ROSETTA_RESULTS_DIR`.
- A restart stops only the web server. A decode that is running at that
  moment keeps going.

## One-time setup

Do all of this as the user that should run the app.

1. Let that user's services run without a login session:
   ```
   sudo loginctl enable-linger "$USER"
   ```
2. Tools this user needs: `git`, `curl`, `python3`, `uv`, Node 20 or newer,
   and for the pipeline Java and the Kaitai compiler.
   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   node --version
   ```
3. Install the runner: on GitHub open the repository, then Settings,
   Actions, Runners, "New self-hosted runner", Linux. Run the commands shown
   there in `~/actions-runner`. Then make it a service:
   ```
   cd ~/actions-runner
   sudo ./svc.sh install "$USER"
   sudo ./svc.sh start
   ```
4. Put the shared files in place:
   ```
   mkdir -p ~/services/Orbital-Rosetta/shared
   cp config.json ~/services/Orbital-Rosetta/shared/
   cp -r data ~/services/Orbital-Rosetta/shared/
   ```
5. Point the tunnel to `http://localhost:8010`.
6. Push to `main`. The first run creates `app/` and the service.

## Daily use

```
systemctl --user status orbital-rosetta          # is it running?
journalctl --user -u orbital-rosetta -f          # live log
git -C ~/services/Orbital-Rosetta/app log -1 --oneline    # which commit is live?
tail -f ~/services/Orbital-Rosetta/shared/results/.runs/61784.log    # what the commands of a run printed
```

The log of a run holds the whole output of download, orbit and pipeline
for that satellite. `shortlist.log` in the same folder is the output of the
shortlist command, which the app starts when `data/shortlist.json` is
missing or does not fit `satellites.json`.

To deploy again without a new commit: on GitHub open Actions, "Deploy main",
"Run workflow".

## Two things to know

- Everything that is merged into `main` runs on this server with the rights
  of the runner's user, and so does every change to the workflow file. A
  separate user without sudo rights keeps that away from other projects on
  the machine.
- Through the tunnel the instance is public. Anyone with the link can start
  a decode, which spends credits. Put a login in front of it or keep the
  link inside the team.
