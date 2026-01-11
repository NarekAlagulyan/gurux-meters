from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.sql import cast
from sqlalchemy.dialects.postgresql import INET

from meters_listener.db.models import AuditLog, ListenerLog, Meter, PushMessageRaw, ReadingDecrypted
from meters_listener.models import MeterKeys


def _uuid_to_key_bytes(u: uuid.UUID) -> bytes:
    # Client schema stores keys as UUID. We treat the UUID raw bytes as key bytes.
    return u.bytes


class Repo:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._sf = session_factory

    def get_meter_by_ldn(self, ldn: str) -> Optional[MeterKeys]:
        with self._sf() as s:
            m = (
                s.execute(
                    select(Meter)
                    .where(Meter.ldn == ldn)
                    .order_by(Meter.changed_at.desc().nullslast(), Meter.created_at.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
        return self._meter_to_keys(m) if m else None

    def get_meter_by_serial(self, serial_number: int) -> Optional[MeterKeys]:
        with self._sf() as s:
            m = (
                s.execute(
                    select(Meter)
                    .where(Meter.serial_number == serial_number)
                    .order_by(Meter.changed_at.desc().nullslast(), Meter.created_at.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
        return self._meter_to_keys(m) if m else None

    def get_meter_by_ip(self, ip: str) -> Optional[MeterKeys]:
        """
        Best-effort lookup by meter's configured module IP (useful when encrypted pushes don't expose LDN).
        """
        with self._sf() as s:
            m = (
                s.execute(
                    select(Meter)
                    .where(Meter.ip_module == cast(ip, INET))
                    .order_by(Meter.changed_at.desc().nullslast(), Meter.created_at.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
        return self._meter_to_keys(m) if m else None

    def insert_push_raw(self, *, meter_id: int, received_at: datetime, raw_frame: bytes) -> int:
        with self._sf() as s:
            row = PushMessageRaw(meter_id=meter_id, source_sent=received_at, push_message=raw_frame)
            s.add(row)
            s.commit()
            s.refresh(row)
            return int(row.id)

    def mark_push_decoded(self, *, push_id: int, read_at: datetime) -> None:
        with self._sf() as s:
            s.execute(update(PushMessageRaw).where(PushMessageRaw.id == push_id).values(read_at=read_at))
            s.commit()

    def insert_reading_decrypted(self, *, push_id: int, meter_id: int, payload: dict[str, Any]) -> int:
        with self._sf() as s:
            row = ReadingDecrypted(push_id=push_id, meter_id=meter_id, decrypted_message=payload)
            s.add(row)
            s.commit()
            s.refresh(row)
            return int(row.id)

    def insert_audit(
        self,
        *,
        event_type: str,
        message: str,
        severity: str = "info",
        meter_id: Optional[int] = None,
        push_id: Optional[int] = None,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        with self._sf() as s:
            row = AuditLog(
                meter_id=meter_id,
                push_id=push_id,
                event_type=event_type,
                severity=severity,
                message=message,
                details=details,
            )
            s.add(row)
            s.commit()

    def insert_listener_log(
        self,
        *,
        event_type: str,
        message: str,
        severity: str = "info",
        meter_id: Optional[int] = None,
        push_id: Optional[int] = None,
        source_ip: Optional[str] = None,
        auth_status: Optional[str] = None,
        attempted_key: Optional[str] = None,
        expected_key: Optional[str] = None,
    ) -> None:
        with self._sf() as s:
            row = ListenerLog(
                meter_id=meter_id,
                push_id=push_id,
                event_type=event_type,
                severity=severity,
                source_ip=source_ip,
                message=message,
                auth_status=auth_status,
                attempted_key=attempted_key,
                expected_key=expected_key,
            )
            s.add(row)
            s.commit()

    @staticmethod
    def _meter_to_keys(m: Meter) -> MeterKeys:
        return MeterKeys(
            meter_id=int(m.meter_id),
            ldn=str(m.ldn),
            device_id=m.device_id,
            serial_number=m.serial_number,
            encryption_key=_uuid_to_key_bytes(m.encryption_key),
            authentication_key=_uuid_to_key_bytes(m.authentification_key),
            broadcast_key=_uuid_to_key_bytes(m.broadcast_key),
            lls_key=_uuid_to_key_bytes(m.lls_key),
        )


