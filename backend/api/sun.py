"""Where the sun stands over the Earth at a given moment."""

import math
from datetime import UTC, datetime

# The moment the formulas count their days from.
J2000 = datetime(2000, 1, 1, 12, tzinfo=UTC)


def subsolar_point(time: datetime) -> tuple[float, float]:
    """Latitude and longitude of the point that has the sun straight overhead.

    In degrees, north and east positive, longitude from -180 to 180. Uses the
    low-precision formulas of the Astronomical Almanac, which are good to
    about 0.01 degrees between 1950 and 2050. That is far finer than the
    day and night shading on a world map needs.
    """
    if time.tzinfo is None:
        raise ValueError(f"The sun's position needs a time with a time zone, got {time!r}.")
    days = (time - J2000).total_seconds() / 86400
    mean_longitude = 280.460 + 0.9856474 * days
    mean_anomaly = math.radians(357.528 + 0.9856003 * days)
    ecliptic_longitude = math.radians(
        mean_longitude + 1.915 * math.sin(mean_anomaly) + 0.020 * math.sin(2 * mean_anomaly)
    )
    obliquity = math.radians(23.439 - 0.0000004 * days)
    declination = math.asin(math.sin(obliquity) * math.sin(ecliptic_longitude))
    right_ascension = math.atan2(
        math.cos(obliquity) * math.sin(ecliptic_longitude), math.cos(ecliptic_longitude)
    )
    # How far the Earth has turned: the sidereal time at Greenwich, in degrees.
    greenwich_sidereal = 280.46061837 + 360.98564736629 * days
    longitude = (math.degrees(right_ascension) - greenwich_sidereal + 180) % 360 - 180
    return math.degrees(declination), longitude
