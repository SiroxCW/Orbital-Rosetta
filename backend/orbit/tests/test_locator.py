"""Unit tests for Maidenhead grid locator parsing."""

from __future__ import annotations

import pytest

from backend.orbit.locator import parse_observer_locator


def test_four_char_locator() -> None:
    coords = parse_observer_locator("STATION-JN88")
    assert coords is not None
    lat, lon = coords
    assert lat == pytest.approx(48.5, abs=1e-9)
    assert lon == pytest.approx(17.0, abs=1e-9)


def test_six_char_locator_vienna() -> None:
    coords = parse_observer_locator("EXAMPLE1-JN88ee")
    assert coords is not None
    lat, lon = coords
    assert lat == pytest.approx(48.1875, abs=1e-9)
    assert lon == pytest.approx(16.375, abs=1e-9)


def test_eight_char_locator() -> None:
    coords = parse_observer_locator("STATION-JN88ee55")
    assert coords is not None
    lat, lon = coords
    expected_lat = 48.0 + 4.0 / 24.0 + 5.5 / 240.0
    expected_lon = 16.0 + 8.0 / 24.0 + 5.5 * 2.0 / 240.0
    assert lat == pytest.approx(expected_lat, abs=1e-9)
    assert lon == pytest.approx(expected_lon, abs=1e-9)


def test_ten_char_locator() -> None:
    coords = parse_observer_locator("STATION-JN88ee55ll")
    assert coords is not None
    lat, lon = coords
    # 'l' is 0-indexed 11
    expected_lat = 48.0 + 4.0 / 24.0 + 5.0 / 240.0 + 11.5 / 5760.0
    expected_lon = 16.0 + 8.0 / 24.0 + 10.0 / 240.0 + 11.5 * 2.0 / 5760.0
    assert lat == pytest.approx(expected_lat, abs=1e-9)
    assert lon == pytest.approx(expected_lon, abs=1e-9)


def test_case_insensitivity() -> None:
    assert parse_observer_locator("STATION-jn88EE") == pytest.approx(
        parse_observer_locator("STATION-JN88ee")
    )
    assert parse_observer_locator("STATION-jn88ee55ll") == pytest.approx(
        parse_observer_locator("STATION-JN88EE55LL")
    )


def test_multi_hyphen_station_name() -> None:
    coords = parse_observer_locator("OE1XAB-1-JN88ee")
    assert coords is not None
    lat, lon = coords
    assert lat == pytest.approx(48.1875, abs=1e-9)
    assert lon == pytest.approx(16.375, abs=1e-9)


@pytest.mark.parametrize(
    "observer",
    [
        "STATION",
        "",
        "STATION-",
        "STATION-ZZ99aa",
        "STATION-JN8",
        "STATION-JN88e",
        "STATION-JN88ee1",
        "STATION-JN88zz",
        "STATION-JNAAee",
        "STATION-JN88ee55aa00",
        "STATION-JN88ßa",
    ],
)
def test_missing_or_malformed_locators(observer: str) -> None:
    assert parse_observer_locator(observer) is None
