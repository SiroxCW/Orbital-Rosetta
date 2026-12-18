"""The sun's position, tested against dates every almanac lists."""

from datetime import UTC, datetime, timedelta

import pytest

from backend.api.sun import subsolar_point


def utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


@pytest.mark.parametrize(
    ("moment", "latitude"),
    [
        (utc(2026, 3, 20, 14, 46), 0.0),  # March equinox: the sun is over the equator
        (utc(2026, 6, 21, 8, 24), 23.44),  # June solstice: over the northern tropic
        (utc(2026, 12, 21, 20, 50), -23.44),  # December solstice: over the southern tropic
    ],
)
def test_latitude_at_equinox_and_solstice(moment: datetime, latitude: float) -> None:
    assert subsolar_point(moment)[0] == pytest.approx(latitude, abs=0.05)


@pytest.mark.parametrize(
    ("moment", "longitude"),
    [
        # Early November: the sun crosses Greenwich about 16.4 minutes before
        # 12:00 UTC, so at 12:00 it is already 4.1 degrees further west.
        (utc(2026, 11, 3, 12), -4.1),
        # Mid February: it crosses about 14.2 minutes after 12:00 UTC.
        (utc(2026, 2, 11, 12), 3.56),
    ],
)
def test_longitude_at_noon_follows_the_equation_of_time(moment: datetime, longitude: float) -> None:
    assert subsolar_point(moment)[1] == pytest.approx(longitude, abs=0.3)


def test_the_sun_moves_west_by_15_degrees_an_hour() -> None:
    start = utc(2026, 12, 18, 3)
    before = subsolar_point(start)[1]
    after = subsolar_point(start + timedelta(hours=6))[1]
    assert (before - after) % 360 == pytest.approx(90, abs=0.1)


def test_longitude_stays_between_minus_180_and_180() -> None:
    start = utc(2026, 12, 18, 0)
    for hour in range(48):
        assert -180 <= subsolar_point(start + timedelta(hours=hour))[1] <= 180


def test_a_time_without_time_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="time zone"):
        subsolar_point(datetime(2026, 12, 18, 12))
