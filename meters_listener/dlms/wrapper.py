from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WrapperHeader:
    source: int
    target: int
    length: int


def is_wrapper_frame(buf: bytes) -> bool:
    # IEC 62056-47 wrapper: first 2 bytes == 0x0001
    return len(buf) >= 8 and buf[0] == 0x00 and buf[1] == 0x01


def wrapper_total_length(buf: bytes) -> int | None:
    if not is_wrapper_frame(buf) or len(buf) < 8:
        return None
    length = int.from_bytes(buf[6:8], "big")
    return 8 + length


def split_wrapper_stream(data: bytes) -> tuple[list[bytes], bytes]:
    """
    Split a TCP stream into complete wrapper frames.
    Returns (frames, remainder).
    """
    frames: list[bytes] = []
    pos = 0
    while True:
        if pos >= len(data):
            return frames, b""
        if len(data) - pos < 8:
            return frames, data[pos:]
        if data[pos : pos + 2] != b"\x00\x01":
            # Not wrapper; treat the rest as a single "raw" frame.
            frames.append(data[pos:])
            return frames, b""
        total = 8 + int.from_bytes(data[pos + 6 : pos + 8], "big")
        if len(data) - pos < total:
            return frames, data[pos:]
        frames.append(data[pos : pos + total])
        pos += total


