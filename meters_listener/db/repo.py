from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb

from meters_listener.models import MeterKeys


def _uuid_to_key_bytes(u: uuid.UUID) -> bytes:
    # Client schema stores keys as UUID. We treat the UUID raw bytes as key bytes.
    return u.bytes


class Repo:
    def __init__(self, pool: ConnectionPool):
        self._pool = pool

    def get_meter_by_ldn(self, ldn: str) -> Optional[MeterKeys]:
        sql = """
        SELECT meter_id, ldn, device_id, serial_number,
               encryption_key, authentification_key, broadcast_key, lls_key
        FROM meter
        WHERE ldn = %s
        ORDER BY changed_at DESC NULLS LAST, created_at DESC
        LIMIT 1
        """
        with self._pool.connection() as conn:
            row = conn.execute(sql, (ldn,)).fetchone()
        return self._row_to_meter(row) if row else None

    def get_meter_by_serial(self, serial_number: int) -> Optional[MeterKeys]:
        sql = """
        SELECT meter_id, ldn, device_id, serial_number,
               encryption_key, authentification_key, broadcast_key, lls_key
        FROM meter
        WHERE serial_number = %s
        ORDER BY changed_at DESC NULLS LAST, created_at DESC
        LIMIT 1
        """
        with self._pool.connection() as conn:
            row = conn.execute(sql, (serial_number,)).fetchone()
        return self._row_to_meter(row) if row else None

    def insert_push_raw(
        self, *, meter_id: int, received_at: datetime, raw_frame: bytes
    ) -> int:
        sql = """
        INSERT INTO push_message_raw (meter_id, source_sent, push_message)
        VALUES (%s, %s, %s)
        RETURNING id
        """
        with self._pool.connection() as conn:
            row = conn.execute(sql, (meter_id, received_at, raw_frame)).fetchone()
            conn.commit()
        return int(row[0])

    def mark_push_decoded(self, *, push_id: int, read_at: datetime) -> None:
        sql = "UPDATE push_message_raw SET read_at = %s WHERE id = %s"
        with self._pool.connection() as conn:
            conn.execute(sql, (read_at, push_id))
            conn.commit()

    def insert_reading_decrypted(
        self, *, push_id: int, meter_id: int, payload: dict[str, Any]
    ) -> int:
        sql = """
        INSERT INTO reading_decrypted (push_id, meter_id, decrypted_message)
        VALUES (%s, %s, %s)
        RETURNING id
        """
        with self._pool.connection() as conn:
            row = conn.execute(sql, (push_id, meter_id, Jsonb(payload))).fetchone()
            conn.commit()
        return int(row[0])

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
        sql = """
        INSERT INTO audit_log (meter_id, push_id, event_type, severity, message, details)
        VALUES (%s, %s, %s, %s, %s, %s)
        """
        with self._pool.connection() as conn:
            conn.execute(
                sql,
                (
                    meter_id,
                    push_id,
                    event_type,
                    severity,
                    message,
                    Jsonb(details) if details is not None else None,
                ),
            )
            conn.commit()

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
        sql = """
        INSERT INTO listener_log (
            meter_id, push_id, event_type, severity,
            source_ip, message,
            auth_status, attempted_key, expected_key
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        with self._pool.connection() as conn:
            conn.execute(
                sql,
                (
                    meter_id,
                    push_id,
                    event_type,
                    severity,
                    source_ip,
                    message,
                    auth_status,
                    attempted_key,
                    expected_key,
                ),
            )
            conn.commit()

    @staticmethod
    def _row_to_meter(row: Any) -> MeterKeys:
        # psycopg returns UUID columns as uuid.UUID by default.
        enc: uuid.UUID = row[4]
        auth: uuid.UUID = row[5]
        bc: uuid.UUID = row[6]
        lls: uuid.UUID = row[7]
        return MeterKeys(
            meter_id=int(row[0]),
            ldn=str(row[1]),
            device_id=row[2],
            serial_number=row[3],
            encryption_key=_uuid_to_key_bytes(enc),
            authentication_key=_uuid_to_key_bytes(auth),
            broadcast_key=_uuid_to_key_bytes(bc),
            lls_key=_uuid_to_key_bytes(lls),
        )


