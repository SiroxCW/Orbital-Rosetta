"""Step 4, second test: values that follow sunlight and shadow."""

import random
from datetime import datetime, timedelta

from backend.pipeline.candidates import MessageType, build_type
from backend.pipeline.findings import Judgment, to_field
from backend.pipeline.framing import parse_all
from backend.pipeline.inputs import Message
from backend.pipeline.sunlight import share_higher, sunlight_findings

RADIO_HEADER = bytes.fromhex("8A9082A0988A608A9082A682606103F0")
START = datetime(2026, 1, 1, 6, 0, 0)
DAYS = 12
PER_PASS = 20


def orbit(lighting: str, quality: str = "ok") -> dict[str, str]:
    return {"time_quality": quality, "rx_illum": lighting}


def passes(
    shadow_days: range = range(DAYS), quality_in_shadow: str = "ok", shuffle_lighting: bool = False
) -> MessageType:
    """A sunlit morning pass on every day and a shadow evening pass on the days in `shadow_days`.

    Payload: solar current (u16 LE, high in sunlight, about zero in shadow), battery voltage (u16 LE,
    a few percent lower in shadow), a counter that only grows (u16 LE), one byte of noise, a Sun
    direction (i16 LE, exactly zero in shadow, to both sides of zero in sunlight).
    """
    generator = random.Random(11)
    messages = []
    for day in range(DAYS):
        for evening in (False, True):
            if evening and day not in shadow_days:
                continue
            for number in range(PER_PASS):
                in_shadow = evening != (shuffle_lighting and generator.random() < 0.5)
                time = START + timedelta(days=day, hours=12 if evening else 0, seconds=30 * number)
                solar = generator.randrange(0, 6) if evening else 400 + generator.randrange(-80, 80)
                battery = (7200 if evening else 7900) + generator.randrange(-150, 150)
                counter = len(messages)
                direction = 0 if evening else generator.choice((-1, 1)) * generator.randrange(20, 300)
                payload = b"".join(value.to_bytes(2, "little") for value in (solar, battery, counter))
                payload += bytes([generator.randrange(256)]) + direction.to_bytes(2, "little", signed=True)
                lighting = orbit("eclipse", quality_in_shadow) if in_shadow else orbit("sunlit")
                messages.append(Message(len(messages), RADIO_HEADER + payload, "TEST-JN88ee", time, lighting))
    return build_type("len9", parse_all(messages))


def found(message_type: MessageType) -> dict[int, dict]:
    return {
        finding.readings[0].candidate.offset: finding.measured | {"kind": finding.readings[0].candidate.kind}
        for finding in sunlight_findings(message_type)
    }


def test_share_higher_counts_pairs_and_halves_ties() -> None:
    assert share_higher([5, 6], [1, 2]) == 1.0
    assert share_higher([1, 2], [5, 6]) == 0.0
    assert share_higher([3], [3, 3]) == 0.5
    assert share_higher([2, 4], [3]) == 0.5


def test_solar_current_and_battery_voltage_are_found_and_noise_and_counter_are_not() -> None:
    results = found(passes())
    assert set(results) == {0, 2, 7}
    assert results[0]["kind"] == "u16 LE"
    assert results[0]["share_of_shadow_values_near_zero"] == 1.0
    assert results[0]["share_of_sunlit_values_near_zero"] == 0.0
    assert results[2]["share_of_shadow_values_near_zero"] == 0.0
    # Every pass but the first and the last lies between two passes in the other lighting.
    assert results[2]["passes_between_two_passes_in_the_other_lighting"] == 2 * DAYS - 2
    assert results[2]["of_those_differing_from_both_in_the_same_direction"] == 2 * DAYS - 2


def test_value_fixed_in_shadow_and_swinging_to_both_sides_in_sunlight_is_found() -> None:
    direction = found(passes())[7]
    assert direction["kind"] == "i16 LE"
    assert direction["fixed_number"] == 0
    assert direction["fixed_in"] == "shadow"
    assert direction["share_of_messages_with_the_fixed_number_in_that_lighting"] == 1.0
    assert direction["share_of_messages_with_the_fixed_number_in_the_other_lighting"] == 0.0
    assert direction["of_those_where_only_the_fixed_lighting_holds_the_number"] == 2 * DAYS - 2
    # Sunlit values lie on both sides of the shadow value, so it is not simply higher in sunlight.
    assert "share_of_pairs_where_sunlit_is_higher" not in direction


def test_evidence_states_the_measured_numbers() -> None:
    (solar,) = [f for f in sunlight_findings(passes()) if f.readings[0].candidate.offset == 0]
    evidence = solar.readings[0].evidence
    assert "over 240 and 240 messages with a checked receive time" in evidence
    assert "100% of all pairs" in evidence
    assert "In 22 of the 22 cases where a pass in one lighting lies between two passes in the other" in evidence
    assert solar.independent == "yes"


def test_name_from_the_lighting_alone_is_never_given_high_confidence() -> None:
    (solar,) = [f for f in sunlight_findings(passes()) if f.readings[0].candidate.offset == 0]
    sure = Judgment("solar panel current", "", "raw", "high (Scale is not shown.)", "High in sunlight, zero in shadow.")
    unsure = Judgment("solar panel current", "", "raw", "low", "High in sunlight, zero in shadow.")
    assert to_field(solar, solar.readings[0], sure, "test-model", set())["confidence"] == "medium (Scale is not shown.)"
    assert to_field(solar, solar.readings[0], unsure, "test-model", set())["confidence"] == "low"


def test_drift_is_not_taken_for_a_lighting_effect() -> None:
    # Shadow passes only in the second half of the period: the counter is then higher in every
    # shadow message, but only because time went on.
    late_shadow = passes(shadow_days=range(DAYS // 2, DAYS))
    assert 4 not in found(late_shadow)
    assert set(found(late_shadow)) == {0, 2, 7}


def test_without_enough_passes_between_passes_in_the_other_lighting_nothing_is_claimed() -> None:
    assert sunlight_findings(passes(shadow_days=range(2))) == []


def test_rows_with_an_unchecked_or_bad_time_are_left_out() -> None:
    assert sunlight_findings(passes(quality_in_shadow="bad")) == []
    assert sunlight_findings(passes(quality_in_shadow="unchecked")) == []
    assert set(found(passes(quality_in_shadow="fixed_-2h"))) == {0, 2, 7}


def test_lighting_that_has_nothing_to_do_with_the_values_gives_no_finding() -> None:
    assert sunlight_findings(passes(shuffle_lighting=True)) == []
