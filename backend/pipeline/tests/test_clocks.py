"""Step 4, third test: values that count up at a steady rate."""

import random
from datetime import datetime, timedelta

from backend.pipeline.candidates import MessageType, build_type, decode
from backend.pipeline.clocks import clock_findings
from backend.pipeline.framing import parse_all
from backend.pipeline.inputs import Message

RADIO_HEADER = bytes.fromhex("8A9082A0988A608A9082A682606103F0")
LAUNCH = datetime(2025, 3, 1, 12, 0, 0)
FIRST_PASS = LAUNCH + timedelta(days=30)
ORBIT = {"time_quality": "ok", "rx_illum": "sunlit"}


def passes(clock_bytes: int, byte_order: str = "little", restart_every_days: int | None = None) -> MessageType:
    """Two passes a day for 30 days, a message every 10 s.

    Payload: one byte of noise, a clock in seconds since launch (or since the last restart), a slow
    sensor value (u16 LE), one more byte of noise.
    """
    generator = random.Random(2)
    messages = []
    for half_day in range(60):
        pass_start = FIRST_PASS + timedelta(hours=12 * half_day)
        for number in range(12):
            time = pass_start + timedelta(seconds=10 * number)
            since = LAUNCH
            if restart_every_days is not None:
                days = (time - FIRST_PASS).days
                since = FIRST_PASS + timedelta(days=days - days % restart_every_days) - timedelta(hours=1)
            seconds = int((time - since).total_seconds()) % (1 << (8 * clock_bytes))
            sensor = 3000 + int(200 * ((half_day % 7) / 7)) + generator.randrange(-3, 4)
            payload = (
                bytes([generator.randrange(256)])
                + seconds.to_bytes(clock_bytes, byte_order)
                + sensor.to_bytes(2, "little")
                + bytes([generator.randrange(256)])
            )
            messages.append(Message(len(messages), RADIO_HEADER + payload, "TEST-JN88ee", time, ORBIT))
    return build_type("clock_test", parse_all(messages))


def test_four_byte_clock_is_found_whole_with_its_rate_and_zero_point() -> None:
    (finding,) = clock_findings(passes(clock_bytes=4))
    counter = finding.readings[0].candidate
    assert (counter.offset, counter.kind) == (1, "u32 LE")
    assert finding.measured["ticks_per_second"] == 1.0
    assert finding.measured["zero_point_utc"] == "2025-03-01 12:00:00"
    assert finding.measured["zero_point_spread_hours"] == 0
    assert finding.measured["times_the_value_fell_back"] == 0
    assert "the value was 0 around 2025-03-01 12:00:00 UTC" in finding.readings[0].evidence
    assert finding.independent == "partly"


def test_big_endian_clock_is_extended_towards_the_start() -> None:
    (finding,) = clock_findings(passes(clock_bytes=4, byte_order="big"))
    counter = finding.readings[0].candidate
    assert (counter.offset, counter.kind) == (1, "u32 BE")


def test_two_byte_counter_that_wraps_is_reported_as_two_bytes() -> None:
    (finding,) = clock_findings(passes(clock_bytes=2))
    counter = finding.readings[0].candidate
    assert (counter.offset, counter.kind) == (1, "u16 LE")
    assert "zero_point_utc" not in finding.measured
    assert finding.measured["starts_again_from_zero_every_hours"] == 18.2


def test_uptime_that_restarts_shows_how_often_it_fell_back() -> None:
    (finding,) = clock_findings(passes(clock_bytes=4, restart_every_days=5))
    assert finding.readings[0].candidate.kind == "u32 LE"
    assert finding.measured["times_the_value_fell_back"] == 5
    assert finding.measured["zero_point_spread_hours"] > 24


def test_noise_and_a_slow_sensor_are_no_clock() -> None:
    offsets = {finding.readings[0].candidate.offset for finding in clock_findings(passes(clock_bytes=4))}
    assert offsets == {1}


def test_wide_readings_decode_like_their_values() -> None:
    message_type = passes(clock_bytes=4)
    (finding,) = clock_findings(message_type)
    counter = finding.readings[0].candidate
    assert decode(message_type.members[7].payload, counter.offset, counter.kind) == counter.values[7]


def test_untrusted_time_quality_rows_are_excluded_from_clock_pairs() -> None:
    from dataclasses import replace
    from backend.pipeline.candidates import neighbour_pairs

    base = passes(4)
    # Mark every odd message as bad time_quality; pairs should still connect adjacent trusted rows (even indices).
    patched = []
    for idx, parsed in enumerate(base.members):
        msg = parsed.message
        new_msg = replace(msg, orbit=dict(msg.orbit, time_quality="bad" if idx % 2 else "ok"))
        patched.append(replace(parsed, message=new_msg))
    pairs = neighbour_pairs(patched)
    assert pairs
    assert all(patched[i].message.time_trusted and patched[j].message.time_trusted for i, j in pairs)
    # None of the trusted pairs should reference an odd index.
    assert all(i % 2 == 0 and j % 2 == 0 for i, j in pairs)


def test_crc16_x25_table_matches_bitwise_reference() -> None:
    from backend.pipeline.framing import crc16_x25

    def bitwise(data: bytes) -> int:
        crc = 0xFFFF
        for byte in data:
            crc ^= byte
            for _ in range(8):
                crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
        return crc ^ 0xFFFF

    for sample in (b"", b"123456789", RADIO_HEADER, bytes(range(256))):
        assert crc16_x25(sample) == bitwise(sample)
