"""Takes a received message apart: radio header and the bytes after it."""

# AX.25 packs every character of a call sign shifted left by one bit, so the
# lowest bit of these bytes is free. It marks the last byte of the addresses.
ADDRESS_LENGTH = 7
MAX_ADDRESSES = 10
# Control byte "unnumbered information" and protocol byte "no layer 3": what
# an AX.25 telemetry message carries after the addresses.
UI_FRAME_MARK = b"\x03\xf0"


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
