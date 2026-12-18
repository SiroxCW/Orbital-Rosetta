# Plan: orbit calculations (Simon — `backend/orbit/`)

Folder: `backend/orbit/`. Command: `uv run python -m backend.orbit <norad>`.
Written 18 December 2026, 13:30 CET. No product code exists yet.

*(Note: Simon's Part A — start page in `frontend/src/start/` — is tracked separately so both parts can be built in parallel.)*

## 1. What I build

A deterministic Python command (`python -m backend.orbit <norad>`) that computes orbital context for every received message of a satellite and writes `data/<norad>/orbit_context.csv`. No AI model is used at runtime.

For every row in `data/<norad>/frames.csv` (keeping exact row index and order):

1. **Select orbit record:** pick the TLE in `tle_history.json` whose `epoch_utc` is closest in time to `frame_utc`. If the orbit library rejects a TLE, skip it and use the next closest valid TLE.
2. **Satellite position:** propagate the TLE to `frame_utc` with SGP4 (`sgp4`) and convert ECI (TEME) to ECEF and WGS84 geodetic coordinates (`rx_lat`, `rx_lon`, `rx_alt_km`).
3. **Illumination (`rx_illum`):** compute Sun position in ECI at `frame_utc` and classify Earth's shadow geometry as `sunlit`, `penumbra`, or `eclipse`.
4. **Expected geomagnetic field (`mag_expected_nt`):** evaluate Earth's magnetic field total intensity in nanotesla at `(rx_lat, rx_lon, rx_alt_km, frame_utc)` using the offline IGRF model (`ppigrf`).
5. **Station elevation (`station_elev_deg`):** parse the Maidenhead grid locator after the last `-` in `observer` (when present and valid), compute the satellite's elevation angle above the station's horizon at `frame_utc`, or leave empty when station position is unknown.
6. **TLE age (`tle_age_days`):** `abs(frame_utc - tle_epoch_utc)` in days, never negative.
7. **Timestamp quality (`time_quality`):**
   - `unchecked` when the station position is unknown,
   - `ok` when `station_elev_deg >= -2.0`,
   - `bad` when `station_elev_deg < -2.0`.
   - Optional follow-up after the core works: detect stations whose clock is off by whole hours, shift `frame_utc`, and mark `fixed_<shift>` (e.g. `fixed_-2h`, `fixed_+1h`).

## 2. Contract files

| File | Read / write | How it is tested |
|------|--------------|------------------|
| `data/<norad>/frames.csv` | read (4 pipe-separated parts, no header) | against `contracts/examples/data/99999/frames.csv` |
| `data/<norad>/tle_history.json` | read (sorted list of TLEs) | against `contracts/examples/data/99999/tle_history.json` |
| `data/<norad>/orbit_context.csv` | write (12 columns, exact header, UTF-8, `\n`) | test runs `backend.orbit 99999`, then `backend.check 99999` as a subprocess |

Contract rules followed:
- Respect `ROSETTA_DATA_DIR` (default `data/` in repo root).
- Atomic one-step write: write to a temporary file in `data/<norad>/`, then `os.replace` to `orbit_context.csv`.
- Explicit `\n` line endings (even on Windows), UTF-8 encoding, `.` decimal separator, empty cell (never `NaN`/`None`/`-`) when `station_elev_deg` is unknown.
- UTC timestamps formatted strictly as `YYYY-MM-DD HH:MM:SS`.
- Running `orbit <norad>` twice produces identical output.
- On failure: non-zero exit code and a single-line reason on `stderr`.
- Zero imports from any other person's folder.

## 3. Modules and dependencies

```
backend/orbit/
  __init__.py
  __main__.py     CLI entry point, argument parsing, error handling & exit codes
  io.py           read frames.csv and tle_history.json; atomic write of orbit_context.csv
  locator.py      Maidenhead grid locator parsing (<name>-<locator> -> lat/lon or None)
  propagate.py    closest valid TLE selection, SGP4 propagation, TEME->ECEF->WGS84,
                  topocentric station elevation, Sun position & umbra/penumbra/eclipse
  magnetic.py     offline IGRF total field intensity (mag_expected_nt)
  clock.py        (optional step 3) whole-hour station clock offset correction
  tests/
    test_locator.py
    test_propagate.py
    test_orbit_contract.py
```

Pinned dependencies to add to `pyproject.toml`:
- `sgp4` (SGP4 TLE propagation)
- `ppigrf` (offline IGRF-14 geomagnetic field model, pulls `numpy`)

## 4. Order of work

| # | Step | What is in it | Target (CET) |
|---|------|---------------|--------------|
| 1 | Core `backend/orbit` | `io.py`, `locator.py`, `propagate.py`, `magnetic.py`, `__main__.py`, unit tests + contract check on `99999`. Writes `ok` / `bad` / `unchecked`. Merge into `main` so Philipp's pipeline has `orbit_context.csv`. | 14:00 |
| 2 | Real-data check (`61784`) | Run `orbit 61784` on SamSat-Ionosphere once `data/61784/` is unpacked. Verify most messages are `ok` (above horizon), check runtime on ~25,000 frames, and run `backend.check 61784`. | after step 1 |
| 3 | Optional: clock fix | `clock.py`: detect stations with whole-hour timestamp offsets, compute corrected `frame_utc`, recompute orbit fields at corrected time, mark `fixed_<shift>`. | if time allows |

## 5. How I test it

All tests in `backend/orbit/tests/` are offline and fast:
- `test_locator.py`: 4-, 6-, and 8-character Maidenhead locators, case-insensitivity, station names containing multiple hyphens, missing or malformed locators.
- `test_propagate.py`: closest-TLE selection, skipping a rejected TLE, WGS84 coordinate bounds, sunlit/eclipse geometry sanity, positive elevation when satellite is overhead, IGRF magnitude in realistic LEO range (~20,000–65,000 nT).
- `test_orbit_contract.py`: copies `contracts/examples/data/99999/` into a temporary `ROSETTA_DATA_DIR`, runs `python -m backend.orbit 99999`, asserts exit code 0 and idempotency, and runs `python -m backend.check 99999` as a subprocess to verify full contract compliance.

## 6. Open questions

1. **SamSat-Ionosphere data (`data/61784/`):** `samsat-data.zip` is not yet unpacked in the repository root. Once unpacked, I will run step 2 against the real data.
2. **Windows line endings in `backend/check/tests/test_check.py`:** On Windows, `pytest` currently reports 41 failures in `backend/check/tests/test_check.py` because of `\r\n` vs `\n`. `backend/orbit` will always write `\n` explicitly so our output passes `backend.check` on both Windows and Linux CI.
3. **Float precision:** I plan to write `rx_lat`, `rx_lon`, `rx_alt_km`, `station_elev_deg` to 2–3 decimal places, `tle_age_days` to 3 decimal places, and `mag_expected_nt` to 1 decimal place (or integer). Any preference from Adrian/Philipp?
