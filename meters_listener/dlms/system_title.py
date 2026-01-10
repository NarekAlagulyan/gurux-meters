from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


_HEX_RE = re.compile(r"^[0-9A-Fa-f]+$")


@dataclass(frozen=True)
class SystemTitle:
    raw: bytes

    @property
    def hex(self) -> str:
        return self.raw.hex().upper()

    @property
    def ascii(self) -> str | None:
        try:
            s = self.raw.decode("ascii")
        except Exception:
            return None
        return s if all(32 <= c < 127 for c in self.raw) else None


def guess_serial_from_system_title(st: SystemTitle) -> Optional[int]:
    """
    Best-effort heuristic: many meters encode serial in system title.
    Strategies:
    - If ASCII contains digits, take the longest digit run.
    - Otherwise, interpret last 4 bytes as big-endian uint32.
    """
    if st.ascii:
        m = max(re.findall(r"\d+", st.ascii), key=len, default=None)
        if m:
            try:
                return int(m)
            except Exception:
                pass
    if len(st.raw) >= 4:
        return int.from_bytes(st.raw[-4:], "big")
    return None


