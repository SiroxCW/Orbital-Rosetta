"""Step 4, second test: values that follow sunlight and shadow."""

import math
import random
from datetime import datetime, timedelta

from backend.pipeline.candidates import MessageType, build_type
from backend.pipeline.findings import Judgment, to_field
from backend.pipeline.framing import parse_all
from backend.pipeline.inputs import Message
from backend.pipeline.sunlight import MIN_BRACKETS, MIN_PER_LIGHTING, lighting_note, share_higher, sunlight_findings

RADIO_HEADER = bytes.fromhex("8A9082A0988A608A9082A682606103F0")
START = datetime(2026, 1, 1, 6, 0, 0)
DAYS = 12
PER_PASS = 20
NO_READING = 40000
END = b"\x7e"
# Offsets in the payload of `passes()`.
SOLAR, BATTERY, COUNTER, DIRECTION, SENSOR, CURRENT = 0, 2, 4, 7, 9, 11
EFFECTS = {SOLAR, BATTERY, DIRECTION, SENSOR, CURRENT}


def orbit(lighting: str, quality: str = "ok") -> dict[str, str]:
    return {"time_quality": quality, "rx_illum": lighting}


def passes(
    shadow_days: range = range(DAYS),
    quality_in_shadow: str = "ok",
    shuffle_lighting: bool = False,
    with_counter: bool = True,
) -> MessageType:
    """A sunlit morning pass on every day and a shadow evening pass on the days in `shadow_days`.

    Payload: solar current (u16 LE, high in sunlight, about zero in shadow), battery voltage (u16 LE,
    a few percent lower in shadow), a counter that only grows (u16 LE), one byte of noise, a Sun
    direction (i16 LE, exactly zero in shadow, to both sides of zero in sunlight), a sensor that
    gives no reading in shadow (u16 LE, a placeholder number there), a battery current (i16 LE,
    below zero in shadow), one end byte that never changes.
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
                counter = len(messages) if with_counter else 7
                direction = 0 if evening else round(280 * math.sin(0.3 * number + day)) or 5
                sensor = NO_READING if evening else generator.randrange(100, 900)
                current = generator.randrange(-200, -100) if evening else generator.randrange(0, 150)
                payload = b"".join(value.to_bytes(2, "little") for value in (solar, battery, counter))
                payload += bytes([generator.randrange(256)]) + direction.to_bytes(2, "little", signed=True)
                payload += sensor.to_bytes(2, "little") + current.to_bytes(2, "little", signed=True) + END
                lighting = orbit("eclipse", quality_in_shadow) if in_shadow else orbit("sunlit")
                messages.append(Message(len(messages), RADIO_HEADER + payload, "TEST-JN88ee", time, lighting))
    return build_type("len14", parse_all(messages))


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
    assert set(results) == EFFECTS
    assert results[0]["kind"] == "u16 LE"
    assert results[0]["share_of_shadow_values_near_zero"] == 1.0
    assert results[0]["share_of_sunlit_values_near_zero"] == 0.0
    assert results[2]["share_of_shadow_values_near_zero"] == 0.0
    # Every pass but the first and the last lies between two passes in the other lighting.
    assert results[2]["passes_between_two_passes_in_the_other_lighting"] == 2 * DAYS - 2
    assert results[2]["of_those_differing_from_both_in_the_same_direction"] == 2 * DAYS - 2


def test_value_fixed_in_shadow_and_swinging_to_both_sides_in_sunlight_is_found() -> None:
    direction = found(passes())[DIRECTION]
    assert direction["kind"] == "i16 LE"
    assert direction["fixed_number"] == 0
    assert direction["fixed_in"] == "shadow"
    assert direction["share_of_messages_with_the_fixed_number_in_that_lighting"] == 1.0
    assert direction["share_of_messages_with_the_fixed_number_in_the_other_lighting"] == 0.0
    assert direction["of_those_where_only_the_fixed_lighting_holds_the_number"] == 2 * DAYS - 2
    # Sunlit values lie on both sides of the shadow value, so it is not simply higher in sunlight.
    assert "share_of_pairs_where_sunlit_is_higher" not in direction


def test_value_that_is_zero_or_missing_in_shadow_is_reported_as_such() -> None:
    results = found(passes())
    assert results[SOLAR]["in_shadow_the_value_is"] == "zero"
    assert results[DIRECTION]["in_shadow_the_value_is"] == "zero"
    assert results[SENSOR]["in_shadow_the_value_is"] == f"missing (it holds the fixed number {NO_READING})"
    assert results[SENSOR]["fixed_in"] == "shadow"
    assert results[BATTERY]["in_shadow_the_value_is"] == "a changing reading"


def test_every_finding_says_how_many_messages_each_lighting_had() -> None:
    results = found(passes(shadow_days=range(6)))
    assert {result["messages_in_sunlight"] for result in results.values()} == {DAYS * PER_PASS}
    assert {result["messages_in_shadow"] for result in results.values()} == {6 * PER_PASS}


def test_signed_value_says_how_often_it_is_below_zero_in_each_lighting() -> None:
    results = found(passes())
    assert results[CURRENT]["kind"] == "i16 LE"
    assert results[CURRENT]["share_of_shadow_values_below_zero"] == 1.0
    assert results[CURRENT]["share_of_sunlit_values_below_zero"] == 0.0
    assert "share_of_shadow_values_below_zero" not in results[SOLAR]


def test_type_with_a_counter_that_follows_the_receive_time_counts_as_live() -> None:
    (solar,) = [f for f in sunlight_findings(passes()) if f.readings[0].candidate.offset == SOLAR]
    assert solar.measured["messages_shown_to_be_live"] is True
    assert solar.confidence_limit == "medium"
    assert "so its messages are live" in solar.readings[0].evidence


def test_type_without_such_a_counter_is_tested_but_marked_and_kept_at_low_confidence() -> None:
    findings = sunlight_findings(passes(with_counter=False))
    assert {finding.readings[0].candidate.offset for finding in findings} == EFFECTS
    assert {finding.measured["messages_shown_to_be_live"] for finding in findings} == {False}
    assert {finding.confidence_limit for finding in findings} == {"low"}
    assert "it is not shown that its messages are live" in findings[0].readings[0].evidence


def test_log_note_gives_the_messages_per_lighting_and_why_a_type_was_not_tested() -> None:
    tested = lighting_note(passes(), 5)
    assert tested.startswith("Type len14: 240 messages in sunlight and 240 in shadow with a checked receive time. ")
    assert "Passes that lie between two passes in the other lighting: 22." in tested
    assert tested.endswith("so its messages are live. Tested: 5 readings follow the lighting.")
    few_passes = lighting_note(passes(shadow_days=range(2)), 0)
    assert "240 messages in sunlight and 40 in shadow" in few_passes
    assert f"Not tested: at least {MIN_BRACKETS} such passes are needed" in few_passes
    one_sided = lighting_note(passes(quality_in_shadow="bad"), 0)
    assert "240 messages in sunlight and 0 in shadow" in one_sided
    assert one_sided.endswith(f"Not tested: each lighting needs at least {MIN_PER_LIGHTING} messages.")


def test_evidence_states_the_measured_numbers() -> None:
    (solar,) = [f for f in sunlight_findings(passes()) if f.readings[0].candidate.offset == 0]
    evidence = solar.readings[0].evidence
    assert "over 240 and 240 messages with a checked receive time. In shadow the value is zero." in evidence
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
    assert COUNTER not in found(late_shadow)
    assert set(found(late_shadow)) == EFFECTS


def test_without_enough_passes_between_passes_in_the_other_lighting_nothing_is_claimed() -> None:
    assert sunlight_findings(passes(shadow_days=range(2))) == []


def test_rows_with_an_unchecked_or_bad_time_are_left_out() -> None:
    assert sunlight_findings(passes(quality_in_shadow="bad")) == []
    assert sunlight_findings(passes(quality_in_shadow="unchecked")) == []
    assert set(found(passes(quality_in_shadow="fixed_-2h"))) == EFFECTS


def test_lighting_that_has_nothing_to_do_with_the_values_gives_no_finding() -> None:
    assert sunlight_findings(passes(shuffle_lighting=True)) == []
