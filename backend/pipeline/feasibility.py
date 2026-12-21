"""Step 2: can this data be decoded at all?

Code measures. Clear cases are decided by fixed limits. Everything else is
judged by the model, which sees only the measured numbers.
"""

import json
import math
import zlib
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any

from backend.pipeline.errors import PipelineError
from backend.pipeline.framing import is_text, split
from backend.pipeline.model import Model
from backend.pipeline.inputs import Message

MIN_MESSAGES = 1000
ALREADY_TEXT_SHARE = 0.9
# A byte position is "steady" when it carries less than half of the
# information a random byte would carry over that many messages.
STEADY_POSITION_LIMIT = 0.5
GROUPS_SHOWN = 6
MIN_GROUP_SIZE = 20
COMPRESSION_SAMPLE_BYTES = 2_000_000

READY = "ready"
NOT_DECODABLE = "not_decodable"
CAUSES = ("none", "random", "plain_text", "too_few", "other")

QUESTION = """\
Decide whether this satellite's recorded messages can be decoded.

What the numbers mean:
- compression_ratio: size after zlib compression divided by size before, over the distinct message
  bodies (the bytes after the radio header). Random or encrypted data stays near 1.0. Telemetry with
  fixed fields is clearly lower.
- body_entropy_bits: entropy of the byte values of all bodies, in bits per byte. 8.0 is random.
- steady_position_share: share of byte positions that hardly change from message to message.
  Encrypted data has almost none. Telemetry has constants, counters and slow values.
- text_messages: messages whose body is printable text only.
- sunlit and eclipse: messages with a trustworthy receive time, by lighting of the satellite.
  Both are needed to test values against sunlight and shadow. When one of them is 0, that test
  cannot run, but values that add up can still be found. So this alone does not make the data
  undecodable.
- length_groups: the most common message lengths, measured one by one. One group may be random
  (for example compressed payload data) while another holds telemetry. One decodable group is enough.

Measurements:
{measurements}

Answer with this JSON object:
{{"verdict": "ready" or "not_decodable",
  "cause": "none" when ready, otherwise "random", "plain_text", "too_few" or "other",
  "reason": "one plain sentence that names the numbers you relied on"}}
"""


@dataclass(frozen=True)
class LengthGroup:
    body_length: int
    messages: int
    distinct: int
    steady_position_share: float
    compression_ratio: float


@dataclass(frozen=True)
class Measurements:
    messages: int
    distinct_messages: int
    with_radio_header: int
    text_messages: int
    sunlit: int
    eclipse: int
    body_entropy_bits: float
    compression_ratio: float
    length_groups: list[LengthGroup]


@dataclass(frozen=True)
class Verdict:
    state: str
    cause: str
    message: str
    decided_by: str


def body_of(message: Message) -> bytes:
    return split(message.raw)[1]


def entropy_bits(counts: Counter[int]) -> float:
    total = sum(counts.values())
    return -sum(count / total * math.log2(count / total) for count in counts.values())


def compression_ratio(bodies: list[bytes]) -> float:
    chunks: list[bytes] = []
    collected = 0
    for body in bodies:
        if collected >= COMPRESSION_SAMPLE_BYTES:
            break
        remaining = COMPRESSION_SAMPLE_BYTES - collected
        chunk = body[:remaining]
        chunks.append(chunk)
        collected += len(chunk)
    sample = b"".join(chunks)
    return round(len(zlib.compress(sample, 6)) / len(sample), 3) if sample else 1.0


def steady_position_share(bodies: list[bytes]) -> float:
    """Share of byte positions that carry little information across messages of one length."""
    length = len(bodies[0])
    if length == 0:
        return 0.0
    most_possible = math.log2(min(256, len(bodies)))
    steady = sum(
        entropy_bits(Counter(body[position] for body in bodies)) < STEADY_POSITION_LIMIT * most_possible
        for position in range(length)
    )
    return round(steady / length, 3)


def length_groups(bodies: list[bytes]) -> list[LengthGroup]:
    by_length: dict[int, list[bytes]] = {}
    for body in bodies:
        by_length.setdefault(len(body), []).append(body)
    largest = sorted(by_length.items(), key=lambda item: -len(item[1]))[:GROUPS_SHOWN]
    groups = []
    for length, members in largest:
        distinct = sorted(set(members))
        if len(distinct) < MIN_GROUP_SIZE or length == 0:
            continue
        groups.append(
            LengthGroup(
                body_length=length,
                messages=len(members),
                distinct=len(distinct),
                steady_position_share=steady_position_share(distinct),
                compression_ratio=compression_ratio(distinct),
            )
        )
    return groups


def measure(messages: list[Message]) -> Measurements:
    parts = [split(message.raw) for message in messages]
    bodies = [body for _header, body, _checksum in parts]
    binary = [body for body in bodies if not is_text(body)]
    distinct_binary = sorted(set(binary))
    trusted = [message for message in messages if message.time_trusted]
    byte_counts: Counter[int] = Counter()
    for body in distinct_binary:
        byte_counts.update(body)
    return Measurements(
        messages=len(messages),
        distinct_messages=len({message.raw for message in messages}),
        with_radio_header=sum(bool(header) for header, _body, _checksum in parts),
        text_messages=len(bodies) - len(binary),
        sunlit=sum(message.illumination == "sunlit" for message in trusted),
        eclipse=sum(message.illumination == "eclipse" for message in trusted),
        body_entropy_bits=round(entropy_bits(byte_counts), 2) if byte_counts else 0.0,
        compression_ratio=compression_ratio(distinct_binary),
        length_groups=length_groups(binary),
    )


def fixed_limit_verdict(measured: Measurements, min_messages: int) -> Verdict | None:
    """The cases that need no judgment."""
    if measured.messages < min_messages:
        return Verdict(
            NOT_DECODABLE,
            "too_few",
            f"Only {measured.messages} messages were recorded. About {min_messages} are needed.",
            "fixed limit",
        )
    if measured.text_messages >= ALREADY_TEXT_SHARE * measured.messages:
        return Verdict(
            NOT_DECODABLE,
            "plain_text",
            f"{measured.text_messages} of {measured.messages} messages are already readable text.",
            "fixed limit",
        )
    return None


def user_message(state: str, cause: str, reason: str, measured: Measurements) -> str:
    if state == READY:
        return f"The feasibility check passed: {measured.messages} messages with structured binary content."
    if cause == "random":
        return "The message contents look like random noise, which points to encrypted or scrambled data."
    if cause == "plain_text":
        return "The messages are already readable text."
    if cause == "too_few":
        return f"Only {measured.messages} messages were recorded, which is too few."
    return reason


def checked_answer(data: dict[str, Any]) -> tuple[str, str, str] | None:
    """Verdict, cause and reason, or None when the answer does not have the agreed form."""
    verdict, cause, reason = data.get("verdict"), data.get("cause"), data.get("reason")
    if verdict not in (READY, NOT_DECODABLE) or cause not in CAUSES:
        return None
    if (verdict == READY) != (cause == "none") or not isinstance(reason, str) or not reason.strip():
        return None
    return verdict, cause, " ".join(reason.split())


def model_verdict(measured: Measurements, model: Model, instructions: str) -> tuple[Verdict, str]:
    """The model's verdict and its reason. It is asked a second time when the form is wrong."""
    question = QUESTION.format(measurements=json.dumps(asdict(measured), indent=1))
    for _ in range(2):
        checked = checked_answer(model.ask(instructions, question).data)
        if checked is not None:
            state, cause, reason = checked
            return Verdict(state, cause, user_message(state, cause, reason, measured), f"model {model.name}"), reason
    raise PipelineError("The model gave no usable verdict on feasibility, also when asked a second time.")
