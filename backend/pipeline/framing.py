"""Takes a received message apart: radio header, payload, trailing checksum, duplicates."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from backend.pipeline.inputs import Message

# AX.25 packs every character of a call sign shifted left by one bit, so the
# lowest bit of these bytes is free. It marks the last byte of the addresses.
ADDRESS_LENGTH = 7
MAX_ADDRESSES = 10
# Control byte "unnumbered information" and protocol byte "no layer 3": what
# an AX.25 telemetry message carries after the addresses.
UI_FRAME_MARK = b"\x03\xf0"
CHECKSUM_LENGTH = 2
DUPLICATE_WINDOW = timedelta(seconds=30)
# A message counts as text when it has at least this many bytes after the
# radio header and all of them are printable characters.
MIN_TEXT_LENGTH = 4


@dataclass(frozen=True)
class Parsed:
    """A message with its parts told apart."""

    message: Message
    header: bytes
    payload: bytes
    had_checksum: bool
    duplicate: bool

    @property
    def frame_length(self) -> int:
        """Length of the message as the pipeline uses it: radio header included, checksum removed."""
        return len(self.header) + len(self.payload)

    @property
    def is_text(self) -> bool:
        return is_text(self.payload)


def is_address(block: bytes) -> bool:
    """True when the 7 bytes can be an AX.25 address: a call sign and one more byte."""
    if len(block) != ADDRESS_LENGTH or any(byte & 1 for byte in block[:6]):
        return False
    return all(chr(byte >> 1).isalnum() or byte >> 1 == 0x20 for byte in block[:6])


def radio_header_length(raw: bytes) -> int:
    """Length of the AX.25 radio header at the start of a message, or 0 when there is none."""
    for index in range(MAX_ADDRESSES):
        start = index * ADDRESS_LENGTH
        block = raw[start : start + ADDRESS_LENGTH]
        if not is_address(block):
            return 0
        if block[6] & 1:
            end = start + ADDRESS_LENGTH
            # A message needs a receiver and a sender, so at least two addresses.
            if index >= 1 and raw[end : end + 2] == UI_FRAME_MARK:
                return end + 2
            return 0
    return 0


def is_text(body: bytes) -> bool:
    return len(body) >= MIN_TEXT_LENGTH and all(0x20 <= byte <= 0x7E or byte in (0x0A, 0x0D) for byte in body)


def _build_crc16_x25_table() -> tuple[int, ...]:
    table: list[int] = []
    for byte in range(256):
        crc = byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
        table.append(crc)
    return tuple(table)


_CRC16_X25_TABLE = _build_crc16_x25_table()


def crc16_x25(data: bytes) -> int:
    """The frame check sequence of AX.25 (CRC-16/X.25)."""
    crc = 0xFFFF
    table = _CRC16_X25_TABLE
    for byte in data:
        crc = (crc >> 8) ^ table[(crc ^ byte) & 0xFF]
    return crc ^ 0xFFFF


def has_trailing_checksum(raw: bytes) -> bool:
    """True when the last two bytes are the AX.25 checksum of everything before them.

    The checksum is removed only when it verifies. Two bytes that merely
    could be a checksum stay in, because they might be data.
    """
    if len(raw) <= CHECKSUM_LENGTH:
        return False
    return crc16_x25(raw[:-CHECKSUM_LENGTH]) == int.from_bytes(raw[-CHECKSUM_LENGTH:], "little")


def split(raw: bytes) -> tuple[bytes, bytes, bool]:
    """Radio header, payload and whether a trailing checksum was removed."""
    had_checksum = has_trailing_checksum(raw)
    used = raw[:-CHECKSUM_LENGTH] if had_checksum else raw
    header_length = radio_header_length(used)
    return used[:header_length], used[header_length:], had_checksum


def duplicate_rows(times_and_payloads: list[tuple[datetime, bytes]]) -> list[bool]:
    """For every message: was the same payload already received in the 30 seconds before?

    The answer keeps the order of the input. Receptions at the same second
    count as one transmission heard twice, and the later row is the duplicate.
    """
    order = sorted(range(len(times_and_payloads)), key=lambda index: (times_and_payloads[index][0], index))
    last_seen: dict[bytes, datetime] = {}
    duplicate = [False] * len(times_and_payloads)
    for index in order:
        time, payload = times_and_payloads[index]
        before = last_seen.get(payload)
        duplicate[index] = before is not None and time - before <= DUPLICATE_WINDOW
        last_seen[payload] = time
    return duplicate


def parse_all(messages: list[Message]) -> list[Parsed]:
    parts = [split(message.raw) for message in messages]
    duplicate = duplicate_rows([(message.frame_utc, payload) for message, (_, payload, _) in zip(messages, parts)])
    return [
        Parsed(message=message, header=header, payload=payload, had_checksum=had_checksum, duplicate=is_duplicate)
        for message, (header, payload, had_checksum), is_duplicate in zip(messages, parts, duplicate)
    ]
