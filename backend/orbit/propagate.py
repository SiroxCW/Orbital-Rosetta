"""SGP4 orbit propagation, coordinate transforms, station elevation, and eclipse geometry."""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from sgp4.api import Satrec, jday

from .io import TleRecord

WGS84_A_KM = 6378.137
WGS84_F = 1.0 / 298.257223563
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)
WGS84_B_KM = WGS84_A_KM * (1.0 - WGS84_F)

R_EARTH_KM = WGS84_A_KM
R_SUN_KM = 696000.0
AU_KM = 149597870.7

_SECONDS_PER_DAY = 86400.0
_J2000_JD = 2451545.0
_DAYS_PER_JULIAN_CENTURY = 36525.0
_POLE_LAT_THRESHOLD_RAD = math.radians(89.9)


@dataclass(frozen=True, slots=True)
class StationGeometry:
    """Precomputed ground station ECEF position and ENU trig factors."""

    sx: float
    sy: float
    sz: float
    sin_lat: float
    cos_lat: float
    sin_lon: float
    cos_lon: float


@dataclass(frozen=True, slots=True)
class CompiledTle:
    """Validated and compiled SGP4 TLE record."""

    epoch_utc: datetime
    epoch_ts: float
    satrec: Satrec


def datetime_to_jday(dt_utc: datetime) -> tuple[float, float]:
    """Convert a UTC datetime to ``(jd, fr)`` using ``sgp4.api.jday``."""
    return jday(
        dt_utc.year,
        dt_utc.month,
        dt_utc.day,
        dt_utc.hour,
        dt_utc.minute,
        dt_utc.second + dt_utc.microsecond / 1_000_000.0,
    )


def _normalize_utc(dt_utc: datetime) -> datetime:
    if dt_utc.tzinfo is None:
        raise ValueError(f"Expected timezone-aware UTC datetime, got naive datetime: {dt_utc!r}")
    return dt_utc.astimezone(timezone.utc)


def compile_tles(records: list[TleRecord]) -> list[CompiledTle]:
    """Compile TLE records with SGP4, skipping invalid entries, sorted oldest first."""
    compiled: list[CompiledTle] = []
    for rec in records:
        epoch_utc = _normalize_utc(rec.epoch_utc)
        try:
            satrec = Satrec.twoline2rv(rec.line1, rec.line2)
        except Exception:
            continue
        if satrec.error != 0:
            continue
        err, pos, _vel = satrec.sgp4(satrec.jdsatepoch, satrec.jdsatepochF)
        if err != 0 or not all(math.isfinite(c) for c in pos):
            continue
        compiled.append(
            CompiledTle(
                epoch_utc=epoch_utc,
                epoch_ts=epoch_utc.timestamp(),
                satrec=satrec,
            )
        )
    if not compiled:
        raise ValueError("No valid TLE records remain after SGP4 compilation")
    compiled.sort(key=lambda item: item.epoch_ts)
    return compiled


def _propagate_jday(
    dt_utc: datetime,
    jd: float,
    fr: float,
    tles: list[CompiledTle],
    epoch_timestamps: Sequence[float] | None = None,
) -> tuple[tuple[float, float, float], float]:
    if not tles:
        raise ValueError("TLE list must not be empty")
    if epoch_timestamps is not None and len(epoch_timestamps) != len(tles):
        raise ValueError("epoch_timestamps length must match tles")
    dt_ts = dt_utc.timestamp()

    if epoch_timestamps is not None:
        idx = bisect_left(epoch_timestamps, dt_ts)
    else:
        idx = bisect_left(tles, dt_ts, key=lambda item: item.epoch_ts)
    left = idx - 1
    right = idx

    while left >= 0 or right < len(tles):
        if left < 0:
            tle = tles[right]
            right += 1
        elif right >= len(tles):
            tle = tles[left]
            left -= 1
        else:
            diff_left = abs(dt_ts - tles[left].epoch_ts)
            diff_right = abs(dt_ts - tles[right].epoch_ts)
            if diff_left <= diff_right:
                tle = tles[left]
                left -= 1
            else:
                tle = tles[right]
                right += 1

        err, r_teme, _vel = tle.satrec.sgp4(jd, fr)
        if err == 0 and all(math.isfinite(c) for c in r_teme):
            tle_age_days = abs(dt_ts - tle.epoch_ts) / _SECONDS_PER_DAY
            return (float(r_teme[0]), float(r_teme[1]), float(r_teme[2])), tle_age_days

    raise ValueError(
        f"All {len(tles)} TLE records failed SGP4 propagation at {dt_utc.isoformat()}"
    )


def propagate_frame(
    dt_utc: datetime, tles: list[CompiledTle]
) -> tuple[tuple[float, float, float], float]:
    """Propagate to ``dt_utc`` using the closest valid TLE, returning ``(r_teme_km, tle_age_days)``."""
    utc = _normalize_utc(dt_utc)
    jd, fr = datetime_to_jday(utc)
    return _propagate_jday(utc, jd, fr, tles)


def propagate_to_ecef(
    dt_utc: datetime,
    tles: list[CompiledTle],
    epoch_timestamps: Sequence[float] | None = None,
) -> tuple[tuple[float, float, float], float, float, float, tuple[float, float, float]]:
    """Propagate to ``dt_utc`` once and return ``(r_teme, tle_age_days, jd, fr, r_ecef)``."""
    utc = _normalize_utc(dt_utc)
    jd, fr = datetime_to_jday(utc)
    r_teme, tle_age_days = _propagate_jday(utc, jd, fr, tles, epoch_timestamps)
    r_ecef = teme_to_ecef(r_teme, gmst_rad(jd, fr))
    return r_teme, tle_age_days, jd, fr, r_ecef


def gmst_rad(jd: float, fr: float) -> float:
    """Compute IAU-82 Greenwich Mean Sidereal Time in radians from ``jd + fr``."""
    tut1 = ((jd - _J2000_JD) + fr) / _DAYS_PER_JULIAN_CENTURY
    gmst_sec = (
        67310.54841
        + (876600.0 * 3600.0 + 8640184.812866) * tut1
        + 0.093104 * tut1 * tut1
        - 6.2e-6 * tut1 * tut1 * tut1
    )
    gmst_deg = (gmst_sec / 240.0) % 360.0
    return math.radians(gmst_deg)


def teme_to_ecef(
    r_teme_km: tuple[float, float, float], gmst: float
) -> tuple[float, float, float]:
    """Rotate a TEME position vector (km) into ECEF using GMST (rad)."""
    x, y, z = r_teme_km
    cos_g = math.cos(gmst)
    sin_g = math.sin(gmst)
    return (
        x * cos_g + y * sin_g,
        -x * sin_g + y * cos_g,
        z,
    )


def ecef_to_geodetic_wgs84(
    r_ecef_km: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Convert ECEF (km) to WGS84 geodetic ``(lat_deg, lon_deg, alt_km)``."""
    x, y, z = r_ecef_km
    p = math.hypot(x, y)
    lon_rad = math.atan2(y, x)

    if p < 1e-12:
        lat_rad = math.copysign(math.pi / 2.0, z) if z != 0.0 else 0.0
        alt_km = abs(z) - WGS84_B_KM
        return (math.degrees(lat_rad), math.degrees(lon_rad), alt_km)

    # Iterative solution converges to <1e-14 rad within 6 steps
    lat_rad = math.atan2(z, p * (1.0 - WGS84_E2))
    n_val = WGS84_A_KM
    for _ in range(8):
        sin_lat = math.sin(lat_rad)
        n_val = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
        lat_next = math.atan2(z + WGS84_E2 * n_val * sin_lat, p)
        if abs(lat_next - lat_rad) < 1e-13:
            lat_rad = lat_next
            break
        lat_rad = lat_next

    sin_lat = math.sin(lat_rad)
    n_val = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    if abs(lat_rad) < _POLE_LAT_THRESHOLD_RAD:
        alt_km = p / math.cos(lat_rad) - n_val
    else:
        alt_km = abs(z) / abs(sin_lat) - n_val * (1.0 - WGS84_E2)

    return (math.degrees(lat_rad), math.degrees(lon_rad), alt_km)


def _geodetic_to_ecef_wgs84(
    lat_deg: float, lon_deg: float, alt_km: float = 0.0
) -> tuple[float, float, float]:
    """Convert WGS84 geodetic coordinates to ECEF (km)."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    n_val = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    return (
        (n_val + alt_km) * cos_lat * math.cos(lon),
        (n_val + alt_km) * cos_lat * math.sin(lon),
        (n_val * (1.0 - WGS84_E2) + alt_km) * sin_lat,
    )


def make_station_geometry(station_lat_deg: float, station_lon_deg: float) -> StationGeometry:
    """Precompute ECEF coordinates and trig values for a ground station at sea level."""
    lat = math.radians(station_lat_deg)
    lon = math.radians(station_lon_deg)
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    sin_lon = math.sin(lon)
    cos_lon = math.cos(lon)
    n_val = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    return StationGeometry(
        sx=n_val * cos_lat * cos_lon,
        sy=n_val * cos_lat * sin_lon,
        sz=n_val * (1.0 - WGS84_E2) * sin_lat,
        sin_lat=sin_lat,
        cos_lat=cos_lat,
        sin_lon=sin_lon,
        cos_lon=cos_lon,
    )


def station_elevation_from_geometry(
    r_sat_ecef_km: tuple[float, float, float],
    geom: StationGeometry,
) -> float:
    """Compute satellite elevation angle (deg) above a precomputed ground station horizon."""
    dx = r_sat_ecef_km[0] - geom.sx
    dy = r_sat_ecef_km[1] - geom.sy
    dz = r_sat_ecef_km[2] - geom.sz

    east = -geom.sin_lon * dx + geom.cos_lon * dy
    north = -geom.sin_lat * geom.cos_lon * dx - geom.sin_lat * geom.sin_lon * dy + geom.cos_lat * dz
    up = geom.cos_lat * geom.cos_lon * dx + geom.cos_lat * geom.sin_lon * dy + geom.sin_lat * dz

    return math.degrees(math.atan2(up, math.hypot(east, north)))


def station_elevation_deg(
    r_sat_ecef_km: tuple[float, float, float],
    station_lat_deg: float,
    station_lon_deg: float,
) -> float:
    """Compute satellite elevation angle (deg) above a ground station's horizon."""
    return station_elevation_from_geometry(
        r_sat_ecef_km, make_station_geometry(station_lat_deg, station_lon_deg)
    )


def sun_position_eci_km(jd: float, fr: float) -> tuple[float, float, float]:
    """Compute low-precision Astronomical Almanac Sun vector in ECI (km)."""
    t_cent = ((jd - _J2000_JD) + fr) / _DAYS_PER_JULIAN_CENTURY
    mean_lon_deg = (280.4606184 + 36000.77005361 * t_cent) % 360.0
    mean_anom_rad = math.radians((357.5277233 + 35999.05034 * t_cent) % 360.0)

    eclip_lon_rad = math.radians(
        mean_lon_deg
        + 1.914666471 * math.sin(mean_anom_rad)
        + 0.019994643 * math.sin(2.0 * mean_anom_rad)
    )
    obliquity_rad = math.radians(23.439291 - 0.0130042 * t_cent)
    r_au = (
        1.000140612
        - 0.016708617 * math.cos(mean_anom_rad)
        - 0.000139589 * math.cos(2.0 * mean_anom_rad)
    )
    r_km = r_au * AU_KM

    return (
        r_km * math.cos(eclip_lon_rad),
        r_km * math.cos(obliquity_rad) * math.sin(eclip_lon_rad),
        r_km * math.sin(obliquity_rad) * math.sin(eclip_lon_rad),
    )


def classify_illumination(
    r_sat_eci_km: tuple[float, float, float],
    r_sun_eci_km: tuple[float, float, float],
) -> str:
    """Classify Earth shadow illumination as ``sunlit``, ``penumbra``, or ``eclipse``."""
    sx, sy, sz = r_sun_eci_km
    d_sun = math.sqrt(sx * sx + sy * sy + sz * sz)
    if d_sun <= 0.0:
        raise ValueError("Sun distance must be positive")

    ux, uy, uz = sx / d_sun, sy / d_sun, sz / d_sun
    rx, ry, rz = r_sat_eci_km
    proj = rx * ux + ry * uy + rz * uz

    if proj >= 0.0:
        return "sunlit"

    anti_sun_dist = -proj
    r_sq = rx * rx + ry * ry + rz * rz
    d_perp = math.sqrt(max(0.0, r_sq - proj * proj))

    sin_ap = (R_SUN_KM + R_EARTH_KM) / d_sun
    tan_ap = sin_ap / math.sqrt(max(1e-15, 1.0 - sin_ap * sin_ap))
    sin_au = (R_SUN_KM - R_EARTH_KM) / d_sun
    tan_au = sin_au / math.sqrt(max(1e-15, 1.0 - sin_au * sin_au))

    r_pen = R_EARTH_KM + anti_sun_dist * tan_ap
    r_umb = R_EARTH_KM - anti_sun_dist * tan_au

    if r_umb > 0.0 and d_perp <= r_umb:
        return "eclipse"
    if d_perp <= r_pen:
        return "penumbra"
    return "sunlit"
