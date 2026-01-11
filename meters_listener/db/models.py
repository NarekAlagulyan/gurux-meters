from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Interval,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID, BYTEA
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Meter(Base):
    __tablename__ = "meter"

    meter_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ldn: Mapped[str] = mapped_column(String(50), nullable=False)
    device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    serial_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    module_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    ip_module: Mapped[Optional[str]] = mapped_column(INET, nullable=True)
    meter_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    encryption_key: Mapped[Any] = mapped_column(UUID, nullable=False)
    authentification_key: Mapped[Any] = mapped_column(UUID, nullable=False)
    broadcast_key: Mapped[Any] = mapped_column(UUID, nullable=False)
    lls_key: Mapped[Any] = mapped_column(UUID, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    changed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    key_type: Mapped[Optional[str]] = mapped_column(
        String(50),
        CheckConstraint("key_type IN ('management', 'operator','installer', 'other')"),
        nullable=True,
    )

    pushes: Mapped[list["PushMessageRaw"]] = relationship(back_populates="meter")


Index("idx_meter_ldn", Meter.ldn)
Index("idx_meter_device_id", Meter.device_id)


class PushMessageRaw(Base):
    __tablename__ = "push_message_raw"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meter.meter_id", ondelete="CASCADE"), nullable=False)
    source_sent: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    sent_time: Mapped[Optional[Any]] = mapped_column(Interval, nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    push_message: Mapped[Optional[bytes]] = mapped_column(BYTEA, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, server_default=func.now())

    meter: Mapped[Meter] = relationship(back_populates="pushes")
    decrypted: Mapped[list["ReadingDecrypted"]] = relationship(back_populates="push")


Index("idx_push_meter_id", PushMessageRaw.meter_id)
Index("idx_push_source_sent", PushMessageRaw.source_sent)


class ReadingDecrypted(Base):
    __tablename__ = "reading_decrypted"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    push_id: Mapped[int] = mapped_column(ForeignKey("push_message_raw.id", ondelete="CASCADE"), nullable=False)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meter.meter_id", ondelete="CASCADE"), nullable=False)
    decrypted_message: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, server_default=func.now())

    push: Mapped[PushMessageRaw] = relationship(back_populates="decrypted")


Index("idx_reading_meter_id", ReadingDecrypted.meter_id)
Index("idx_reading_push_id", ReadingDecrypted.push_id)
Index("idx_reading_timestamp", func.cast(ReadingDecrypted.decrypted_message["timestamp"].astext, Text))


class AuditLog(Base):
    __tablename__ = "audit_log"

    audit_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meter.meter_id", ondelete="SET NULL"), nullable=True)
    push_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("push_message_raw.id", ondelete="SET NULL"), nullable=True
    )

    event_type: Mapped[str] = mapped_column(
        String(50),
        CheckConstraint(
            "event_type IN ("
            "'authentication_attempt',"
            "'authentication_failed',"
            "'key_mismatch_encryption',"
            "'key_mismatch_authentication',"
            "'key_mismatch_broadcast',"
            "'key_mismatch_lls',"
            "'unexpected_push',"
            "'parse_error',"
            "'other'"
            ")"
        ),
        nullable=False,
    )

    severity: Mapped[str] = mapped_column(
        String(20),
        CheckConstraint("severity IN ('info', 'warning', 'error', 'critical')"),
        nullable=False,
        server_default="info",
    )

    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


Index("idx_audit_meter_id", AuditLog.meter_id)
Index("idx_audit_push_id", AuditLog.push_id)
Index("idx_audit_event_type", AuditLog.event_type)
Index("idx_audit_created_at", AuditLog.created_at)


class ListenerLog(Base):
    __tablename__ = "listener_log"

    log_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    log_guid: Mapped[Any] = mapped_column(UUID, server_default=func.gen_random_uuid())

    meter_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meter.meter_id", ondelete="SET NULL"), nullable=True)
    push_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("push_message_raw.id", ondelete="SET NULL"), nullable=True
    )
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    event_type: Mapped[str] = mapped_column(
        String(50),
        CheckConstraint(
            "event_type IN ("
            "'authentication_attempt',"
            "'authentication_failed',"
            "'key_mismatch_encryption',"
            "'key_mismatch_authentication',"
            "'key_mismatch_broadcast',"
            "'key_mismatch_lls',"
            "'unexpected_push',"
            "'parse_error',"
            "'frame_received',"
            "'frame_discarded',"
            "'other'"
            ")"
        ),
        nullable=False,
    )

    severity: Mapped[str] = mapped_column(
        String(20),
        CheckConstraint("severity IN ('info', 'warning', 'error', 'critical')"),
        nullable=False,
        server_default="info",
    )

    event_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime, server_default=func.now())
    source_ip: Mapped[Optional[str]] = mapped_column(INET, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    auth_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    attempted_key: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    expected_key: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)

    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, server_default=func.now())
    created_by: Mapped[Optional[str]] = mapped_column(String(64), server_default="listener")
    is_active: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="true")


Index("idx_listener_log_event_type", ListenerLog.event_type)
Index("idx_listener_log_event_timestamp", ListenerLog.event_timestamp)
Index("idx_listener_log_meter_id", ListenerLog.meter_id)
Index("idx_listener_log_tenant_id", ListenerLog.tenant_id)
Index("idx_listener_log_auth_status", ListenerLog.auth_status)


