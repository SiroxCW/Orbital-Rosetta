"""Download commands, against fake answers. No test uses the network."""

import json
import os
import subprocess
import sys
import urllib.parse
from datetime import datetime
from pathlib import Path

import jsonschema

from backend.fetch.__main__ import main
from backend.fetch.client import Cache, Response, collect_pages, url_before_failing_cursor
from backend.fetch.errors import FetchFailed
from backend.fetch.files import REPO_ROOT
from backend.fetch.frames import combine_lines
from backend.fetch.run import load_token, network_url, run_fetch, run_shortlist, satchecker_url, satellite_url, telemetry_url

TOKEN = "test-token-value"
NORAD = 42424
WHEN = datetime(2026, 12, 18, 12, 0, 0)


class Fake:
    def __init__(self, routes: dict[str, list[Response]]) -> None:
        self.routes = {url: list(items) for url, items in routes.items()}
        self.calls: list[str] = []

    def __call__(self, url: str, headers: dict[str, str]) -> Response:
        self.calls.append(url)
        if TOKEN in url:
            raise AssertionError("token leaked into a URL")
        queue = self.routes.get(url)
        if not queue:
            raise FetchFailed(f"unexpected URL {url}")
        if len(queue) > 1:
            return queue.pop(0)
        return queue[0]


def line1(norad: int, year: int, day_text: str) -> str:
    # Columns 3-7 hold a 5-digit catalog number. The epoch sits in columns 19-32.
    assert 0 < norad < 100000
    assert len(day_text) == 12
    head = f"1 {norad:05d}U 26999A   {year % 100:02d}{day_text}"
    assert len(head) == 32
    return head.ljust(69, "0")


def line2(norad: int) -> str:
    assert 0 < norad < 100000
    return f"2 {norad:05d}".ljust(69, "0")


def response(body: object, link: str | None = None, status: int = 200) -> Response:
    headers = {"Content-Type": "application/json"}
    if link:
        headers["Link"] = link
    return Response(status=status, headers=headers, body=json.dumps(body).encode("utf-8"), url="")


def satellite(norad: int, name: str = "Fixture-Sat") -> Response:
    return response([{"norad_cat_id": norad, "name": name}])


def satchecker(norad: int, day_text: str, year: int = 2025, extra: list | None = None) -> Response:
    data = [{"tle_line1": line1(norad, year, day_text), "tle_line2": line2(norad), "satellite_name": "Not Used"}]
    if extra:
        data.extend(extra)
    return response({"count": len(data), "data": data})


def telemetry(items: list[dict], link: str | None = None) -> Response:
    return response(items, link=link)


def message(timestamp: str, frame: str, observation: int | None, observer: str = "STATION-JN88ee") -> dict:
    return {"timestamp": timestamp, "frame": frame, "observer": observer, "observation_id": observation}


def run(folder: Path, fake: Fake, now: datetime = WHEN, norad: int = NORAD) -> str:
    return run_fetch(
        norad,
        token=TOKEN,
        transport=fake,
        sleep=lambda _seconds: None,
        now=now,
        folder_root=folder,
    )


def tree_text(folder: Path) -> str:
    parts = []
    if not folder.exists():
        return ""
    for path in folder.rglob("*"):
        if path.is_file():
            parts.append(path.read_bytes().decode("utf-8", errors="replace"))
    return "\n".join(parts)


def check_satellite(folder: Path, norad: int) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["ROSETTA_DATA_DIR"] = str(folder)
    env["ROSETTA_RESULTS_DIR"] = str(folder / "results")
    return subprocess.run(
        [sys.executable, "-m", "backend.check", str(norad)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_fetch_writes_contract_files_and_a_second_run_is_silent(tmp_path: Path) -> None:
    page2 = "https://db.satnogs.org/api/telemetry/?satellite=424242&format=json&cursor=2"
    older = message("2026-01-01T00:00:00Z", "abcd", 10)
    newer = message("2026-01-02T03:04:05.987Z", "ABCD", None)
    fake = Fake(
        {
            satellite_url(NORAD): [satellite(NORAD)],
            telemetry_url(NORAD): [telemetry([newer], link=f'<{page2}>; rel="next"')],
            page2: [telemetry([older])],
            satchecker_url(NORAD): [
                satchecker(NORAD, "360.00000000", extra=[{"tle_line1": "too short", "tle_line2": "2"}])
            ],
        }
    )
    summary = run(tmp_path, fake)
    assert "2 messages, 1 orbit records" in summary
    assert "Skipped 1" in summary
    assert TOKEN not in summary
    assert TOKEN not in tree_text(tmp_path)

    frames = (tmp_path / str(NORAD) / "frames.csv").read_bytes().decode("utf-8")
    assert frames == (
        "2026-01-01 00:00:00|abcd|10|STATION-JN88ee\n"
        "2026-01-02 03:04:05|ABCD||STATION-JN88ee\n"
    )
    assert b"\r" not in (tmp_path / str(NORAD) / "frames.csv").read_bytes()
    meta = json.loads((tmp_path / str(NORAD) / "meta.json").read_text(encoding="utf-8"))
    assert meta["message_count"] == 2
    assert meta["source"] == "api"
    assert meta["first_message_utc"] == "2026-01-01T00:00:00Z"
    assert meta["last_message_utc"] == "2026-01-02T03:04:05Z"
    assert meta["name"] == "Fixture-Sat"
    history = json.loads((tmp_path / str(NORAD) / "tle_history.json").read_text(encoding="utf-8"))
    assert [record["source"] for record in history] == ["satchecker"]
    assert history[0]["line1"][18:32] == "25360.00000000"

    done = check_satellite(tmp_path, NORAD)
    assert done.returncode == 0, done.stdout + done.stderr

    before = tree_text(tmp_path)
    calls = len(fake.calls)
    again = run(tmp_path, fake, now=datetime(2026, 12, 19, 8, 0, 0))
    assert "2 messages" in again
    assert len(fake.calls) == calls
    assert tree_text(tmp_path) == before


def test_resume_does_not_request_a_cached_page_and_sorts_once(tmp_path: Path) -> None:
    page2 = "https://db.satnogs.org/api/telemetry/?satellite=424242&format=json&cursor=2"
    routes = {
        satellite_url(NORAD): [satellite(NORAD)],
        telemetry_url(NORAD): [telemetry([message("2026-01-02T00:00:00Z", "aa", 1)], link=f'<{page2}>; rel="next"')],
        page2: [response({"detail": "down"}, status=500)],
        satchecker_url(NORAD): [
            satchecker(NORAD, "360.00000000")
        ],
    }
    fake = Fake(routes)
    try:
        run(tmp_path, fake)
    except FetchFailed as error:
        assert "HTTP 500" in str(error)
    else:
        raise AssertionError("the failed page was published")
    assert not (tmp_path / str(NORAD) / "frames.csv").exists()

    routes[page2] = [telemetry([message("2026-01-01T00:00:00Z", "bb", 2)])]
    second = Fake(routes)
    # The first telemetry page is already cached. SatChecker was not reached on the failed run.
    run(tmp_path, second)
    assert telemetry_url(NORAD) not in second.calls
    assert page2 in second.calls
    frames = (tmp_path / str(NORAD) / "frames.csv").read_text(encoding="utf-8")
    assert frames.splitlines()[0].startswith("2026-01-01 ")
    done = check_satellite(tmp_path, NORAD)
    assert done.returncode == 0, done.stdout + done.stderr


def test_new_rows_are_appended_and_old_rows_stay(tmp_path: Path) -> None:
    first = message("2026-01-02T00:00:00Z", "aa", 1)
    second = message("2026-01-01T00:00:00Z", "bb", 2)
    routes = {
        satellite_url(NORAD): [satellite(NORAD)],
        telemetry_url(NORAD): [telemetry([first, second])],
        satchecker_url(NORAD): [
            satchecker(NORAD, "360.00000000")
        ],
    }
    fake = Fake(routes)
    run(tmp_path, fake)
    stored = (tmp_path / str(NORAD) / "frames.csv").read_text(encoding="utf-8").splitlines()
    assert stored[0].startswith("2026-01-01 ")
    added = "2026-01-03 00:00:00|cc|3|STATION-JN88ee\n"
    merged = combine_lines([f"{line}\n" for line in stored], [f"{line}\n" for line in stored] + [added])
    assert merged[:-1] == [f"{line}\n" for line in stored]
    assert merged[-1] == added


def test_rate_limit_is_retried_and_a_failure_keeps_existing_files(tmp_path: Path) -> None:
    folder = tmp_path / str(NORAD)
    folder.mkdir()
    (folder / "frames.csv").write_bytes(b"KEEP\n")
    waits: list[float] = []
    fake = Fake({satellite_url(NORAD): [response({"detail": "slow"}, status=429), response({"detail": "no"}, status=503)]})
    try:
        run_fetch(NORAD, token=TOKEN, transport=fake, sleep=waits.append, now=WHEN, folder_root=tmp_path)
    except FetchFailed as error:
        assert "HTTP 503" in str(error)
        assert TOKEN not in str(error)
    else:
        raise AssertionError("a failed download published files")
    assert waits == [2.0]
    assert (folder / "frames.csv").read_bytes() == b"KEEP\n"


def test_export_is_sorted_and_the_telemetry_api_is_not_called(tmp_path: Path) -> None:
    folder = tmp_path / str(NORAD)
    folder.mkdir()
    (folder / "export.csv").write_bytes(
        b"2026-01-02 00:00:00|ABCD||STATION-JN88ee\n2026-01-01 00:00:00|abcd|9|OTHER-JO62qm\n"
    )
    fake = Fake(
        {
            satellite_url(NORAD): [satellite(NORAD, "Exported-Sat")],
            satchecker_url(NORAD): [
                satchecker(NORAD, "360.00000000")
            ],
        }
    )
    run(tmp_path, fake)
    assert all("telemetry" not in url for url in fake.calls)
    frames = (tmp_path / str(NORAD) / "frames.csv").read_text(encoding="utf-8")
    assert frames.splitlines()[0].startswith("2026-01-01 ")
    meta = json.loads((tmp_path / str(NORAD) / "meta.json").read_text(encoding="utf-8"))
    assert meta["source"] == "export"
    assert meta["name"] == "Exported-Sat"
    done = check_satellite(tmp_path, NORAD)
    assert done.returncode == 0, done.stdout + done.stderr


def test_network_fills_only_the_gap_before_satchecker(tmp_path: Path) -> None:
    # Message on 1 January, SatChecker epoch on 10 January: the gap is that interval.
    start = datetime(2026, 1, 1, 0, 0, 0)
    end = datetime(2026, 1, 10, 0, 0, 0)
    gap = network_url(NORAD, start, end)
    fake = Fake(
        {
            satellite_url(NORAD): [satellite(NORAD)],
            telemetry_url(NORAD): [telemetry([message("2026-01-01T00:00:00Z", "abcd", 4)])],
            satchecker_url(NORAD): [
                satchecker(NORAD, "010.00000000", year=2026)
            ],
            gap: [
                response(
                    [
                        {
                            "norad_cat_id": NORAD,
                            "tle1": line1(NORAD, 2026, "001.00000000"),
                            "tle2": line2(NORAD),
                        },
                        {"norad_cat_id": NORAD},
                    ]
                )
            ],
        }
    )
    summary = run(tmp_path, fake)
    assert gap in fake.calls
    assert "2 orbit records" in summary
    history = json.loads((tmp_path / str(NORAD) / "tle_history.json").read_text(encoding="utf-8"))
    assert [record["source"] for record in history] == ["satnogs_network", "satchecker"]
    assert history[0]["epoch_utc"] < history[1]["epoch_utc"]
    done = check_satellite(tmp_path, NORAD)
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_bad_timestamp_publishes_nothing(tmp_path: Path) -> None:
    fake = Fake(
        {
            satellite_url(NORAD): [satellite(NORAD)],
            telemetry_url(NORAD): [telemetry([message("yesterday", "abcd", 1)])],
        }
    )
    try:
        run(tmp_path, fake)
    except FetchFailed as error:
        assert "timestamp" in str(error)
    else:
        raise AssertionError("a bad timestamp was published")
    assert not (tmp_path / str(NORAD) / "frames.csv").exists()


def test_shortlist_matches_satellites_json_and_passes_the_check(tmp_path: Path) -> None:
    numbers = json.loads((REPO_ROOT / "satellites.json").read_text(encoding="utf-8"))
    routes: dict[str, list[Response]] = {
        "https://db.satnogs.org/api/tle/?format=json": [
            response(
                [
                    {
                        "norad_cat_id": number,
                        "tle1": line1(number, 2026, "010.00000000"),
                        "tle2": line2(number),
                    }
                    for number in numbers[:-1]
                ]
            )
        ]
    }
    for number in numbers:
        routes[satellite_url(number)] = [satellite(number, f"Sat-{number}")]
    fake = Fake(routes)
    summary = run_shortlist(token=TOKEN, transport=fake, sleep=lambda _seconds: None, now=WHEN, folder_root=tmp_path)
    assert TOKEN not in summary
    assert TOKEN not in tree_text(tmp_path)
    shortlist = json.loads((tmp_path / "shortlist.json").read_text(encoding="utf-8"))
    assert [entry["norad"] for entry in shortlist["satellites"]] == numbers
    assert shortlist["satellites"][-1]["tle"] is None
    assert shortlist["satellites"][0]["tle"]["line1"].startswith("1 ")
    assert "source" not in shortlist["satellites"][0]["tle"]

    env = os.environ.copy()
    env["ROSETTA_DATA_DIR"] = str(tmp_path)
    done = subprocess.run(
        [sys.executable, "-m", "backend.check", "shortlist"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    schema = json.loads((REPO_ROOT / "contracts" / "schemas" / "shortlist.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(shortlist, schema)
    # On Windows the committed satellites.json is checked out with CRLF, so the
    # check command cannot compare order. The file itself is still validated above.
    if done.returncode == 0:
        assert any(line.startswith("ok") and "shortlist.json" in line for line in done.stdout.splitlines())
    else:
        assert "has line ends other than" in done.stdout
        assert "the order was not checked" in done.stdout
    calls = len(fake.calls)
    run_shortlist(
        token=TOKEN,
        transport=fake,
        sleep=lambda _seconds: None,
        now=datetime(2026, 12, 19, 8, 0, 0),
        folder_root=tmp_path,
    )
    assert len(fake.calls) == calls


def test_a_cursor_page_the_server_rejects_is_stepped_past(tmp_path: Path) -> None:
    failing = (
        "https://db.satnogs.org/api/telemetry/?cursor=cD0yMDI2LTA5LTI2KzE4JTNBNTMlM0EzNiUyQjAwJTNBMDA%3D"
        "&format=json&satellite=42424"
    )
    jumped = url_before_failing_cursor(failing)
    assert jumped is not None
    assert "cursor" not in jumped
    assert "2026-09-26T18:53:35Z" in urllib.parse.unquote(jumped)
    waits: list[float] = []
    fake = Fake(
        {
            telemetry_url(NORAD): [telemetry([message("2026-09-26T18:53:36Z", "aa", 1)], link=f"<{failing}>; rel=\"next\"")],
            failing: [response({"detail": "down"}, status=500)],
            jumped: [telemetry([message("2026-09-26T18:53:30Z", "bb", 2)])],
        }
    )
    pages = collect_pages(telemetry_url(NORAD), fake, Cache(tmp_path / "cache"), {}, waits.append)
    assert len(pages) == 2
    assert waits == [2.0]
    assert failing in fake.calls
    assert jumped in fake.calls


def test_usage_and_token_loading(tmp_path: Path) -> None:
    assert main([]) == 2
    try:
        load_token(tmp_path / "missing.json")
    except FetchFailed as error:
        assert "config.json" in str(error)
    else:
        raise AssertionError("missing config was accepted")
    (tmp_path / "config.json").write_text('{"satnogs": "   "}', encoding="utf-8")
    try:
        load_token(tmp_path / "config.json")
    except FetchFailed as error:
        assert "no satnogs token" in str(error)
    else:
        raise AssertionError("blank token was accepted")


def test_lowercase_retry_after_and_timeout_error_handling(tmp_path: Path, monkeypatch) -> None:
    from backend.fetch.client import fetch_url, urllib_transport

    waits: list[float] = []
    calls = 0

    def flaky(_url: str, _headers: dict[str, str]):
        nonlocal calls
        calls += 1
        if calls == 1:
            return Response(429, {"retry-after": " 1.5 "}, b"", "https://example.invalid")
        return Response(200, {}, b"{}", "https://example.invalid")

    resp = fetch_url(flaky, Cache(tmp_path / "cache"), "https://example.invalid", {}, waits.append)
    assert resp.status == 200
    assert waits == [1.5]

    def timeout_open(*_args, **_kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr("backend.fetch.client._OPENER.open", timeout_open)
    try:
        urllib_transport("https://example.invalid", {})
    except FetchFailed as error:
        assert "timed out" in str(error)
    else:
        raise AssertionError("TimeoutError was not wrapped in FetchFailed")


def test_corrupted_cache_meta_returns_miss(tmp_path: Path) -> None:
    cache = Cache(tmp_path / "cache")
    url = "https://example.invalid/data"
    cache.store(url, Response(200, {}, b"hello", url))
    meta_file = next((tmp_path / "cache").glob("*.meta.json"))
    meta_file.write_text("{corrupt", encoding="utf-8")
    assert cache.load(url) is None


def test_epoch_rejects_out_of_range_day_and_observation_rejects_unicode_digits() -> None:
    from backend.fetch.frames import observation_text
    from backend.fetch.orbit import epoch_from_line1

    assert epoch_from_line1("1 99999U 24001A   24000.50000000  .00000000  00000-0  00000-0 0  9990") is None
    assert epoch_from_line1("1 99999U 24001A   24367.50000000  .00000000  00000-0  00000-0 0  9990") is None
    try:
        observation_text("²")
    except FetchFailed:
        pass
    else:
        raise AssertionError("non-ASCII digit was accepted")


def test_shortlist_rejects_boolean_norad(tmp_path: Path) -> None:
    (tmp_path / "satellites.json").write_text("[true]", encoding="utf-8")
    try:
        run_shortlist(
            token=TOKEN,
            transport=Fake({}),
            sleep=lambda _seconds: None,
            root=tmp_path,
            folder_root=tmp_path,
        )
    except FetchFailed as error:
        assert "not a list of satellite numbers" in str(error)
    else:
        raise AssertionError("boolean NORAD was accepted")


def test_deep_dive_fetch_edge_cases(tmp_path: Path) -> None:
    import base64
    import gzip
    from backend.fetch.client import _decode_body, url_before_failing_cursor

    # 1. Incremental combine_lines sorts newly arrived newest-first rows while keeping existing rows intact.
    existing = ["2026-01-01 00:00:00|aa|1|S1\n", "2026-01-02 00:00:00|bb|2|S1\n"]
    fresh_newest_first = [
        "2026-01-04 00:00:00|dd|4|S1\n",
        "2026-01-03 00:00:00|cc|3|S1\n",
        "2026-01-02 00:00:00|bb|2|S1\n",
    ]
    assert combine_lines(existing, fresh_newest_first) == [
        "2026-01-01 00:00:00|aa|1|S1\n",
        "2026-01-02 00:00:00|bb|2|S1\n",
        "2026-01-03 00:00:00|cc|3|S1\n",
        "2026-01-04 00:00:00|dd|4|S1\n",
    ]

    # 2. DRF cursor with o= offset and fractional seconds parses cleanly.
    token = base64.urlsafe_b64encode(b"o=1&p=2026-09-26+18%3A53%3A36.412345%2B00%3A00").decode("ascii")
    jumped = url_before_failing_cursor(f"https://db.satnogs.org/api/telemetry/?cursor={token}&satellite=42424")
    assert jumped is not None
    assert "2026-09-26T18%3A53%3A35Z" in jumped

    # 3. Corrupt gzip raises FetchFailed on 200 instead of poisoning cache.
    valid_gz = gzip.compress(b'{"ok": true}')
    assert _decode_body(valid_gz, {"Content-Encoding": "gzip"}, url="https://x") == b'{"ok": true}'
    try:
        _decode_body(b"\x1f\x8bcorrupt", {"Content-Encoding": "gzip"}, url="https://x")
    except FetchFailed:
        pass
    else:
        raise AssertionError("corrupt gzip did not raise FetchFailed")

    # 4. Token with control character is rejected cleanly by load_token without echoing token bytes.
    bad_cfg = tmp_path / "bad_config.json"
    bad_cfg.write_text('{"satnogs": "sec123\\nret456"}', encoding="utf-8")
    try:
        load_token(bad_cfg)
    except FetchFailed as err:
        assert "sec123" not in str(err)
        assert "ret456" not in str(err)
    else:
        raise AssertionError("newline token was accepted")
