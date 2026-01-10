from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional


@dataclass(frozen=True)
class MeterKeys:
    meter_id: int
    ldn: str
    device_id: Optional[int]
    serial_number: Optional[int]
    encryption_key: bytes
    authentication_key: bytes
    broadcast_key: bytes
    lls_key: bytes


@dataclass(frozen=True)
class InboundFrame:
    received_at: datetime
    peer_ip: str
    peer_port: int
    frame: bytes


@dataclass(frozen=True)
class DecodedPush:
    meter_id: int
    ldn: str
    decoded: dict[str, Any]
    raw_frame: bytes
    received_at: datetime


