from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from meters_listener.db.models import Meter


@dataclass(frozen=True)
class SeedResult:
    inserted: int
    skipped: int


def seed_test_meters(session_factory: sessionmaker[Session]) -> SeedResult:
    """
    Insert a minimal set of meters based on the client Gurux test setup v1.2 sample.

    - Idempotent: if a matching (ldn, serial_number, key_type) already exists, it is skipped.
    - Keys are stored as UUIDs (client schema style), but interpreted as raw bytes for ciphering.
    """

    # From Gurux test setup v1.2 snippets.
    seeds = [
        dict(
            ldn="ESR1030612305275",
            serial_number=12305275,
            key_type="management",
            encryption_key=uuid.UUID("d98bcbda-1b35-79a2-7c4f-d8fa10dba67c"),
            authentification_key=uuid.UUID("b6b21bdb-6566-93c3-67b4-e8957ee47180"),
            broadcast_key=uuid.UUID("3380e861-e987-014a-1687-16a93c05f750"),
            lls_key=uuid.UUID("44796876-344f-3058-0000-000000000000"),
        ),
        dict(
            ldn="ESR1030612305276",
            serial_number=12305276,
            key_type="management",
            encryption_key=uuid.UUID("38031f93-3c5a-3f45-d24c-ce05c276b9d9"),
            authentification_key=uuid.UUID("e8bd416a-99e8-00b6-002c-3ae8a55d75ce"),
            broadcast_key=uuid.UUID("d9875b2c-e642-fd06-b3ad-73109ad95d58"),
            lls_key=uuid.UUID("776d4559-3754-784a-0000-000000000000"),
        ),
    ]

    inserted = 0
    skipped = 0

    with session_factory() as session:
        for seed in seeds:
            exists = (
                session.execute(
                    select(Meter.meter_id).where(
                        Meter.ldn == seed["ldn"],
                        Meter.serial_number == seed["serial_number"],
                        Meter.key_type == seed["key_type"],
                    )
                )
                .scalars()
                .first()
            )
            if exists:
                skipped += 1
                continue
            session.add(Meter(**seed))
            inserted += 1
        session.commit()

    return SeedResult(inserted=inserted, skipped=skipped)




def seed_sim_meters(
    session_factory: sessionmaker[Session],
    *,
    count: int,
    ldn_prefix: str = "ESR_SIM_",
    start_index: int = 0,
    key_type: str = "management",
) -> SeedResult:
    """
    Seed a batch of simulated meters that match simulator-generated LDNs:
      ESR_SIM_0000..ESR_SIM_0999 (default).

    Keys are random UUIDs (stored as UUID, used as raw 16-byte key material via UUID.bytes).
    Idempotent by LDN (if meter exists, it is skipped).
    """
    if count < 1:
        return SeedResult(inserted=0, skipped=0)

    inserted = 0
    skipped = 0

    with session_factory() as session:
        for i in range(start_index, start_index + count):
            ldn = f"{ldn_prefix}{i:04d}"
            exists = (
                session.execute(select(Meter.meter_id).where(Meter.ldn == ldn).limit(1))
                .scalars()
                .first()
            )
            if exists:
                skipped += 1
                continue

            session.add(
                Meter(
                    ldn=ldn,
                    serial_number=90_000_000 + i,
                    key_type=key_type,
                    encryption_key=uuid.uuid4(),
                    authentification_key=uuid.uuid4(),
                    broadcast_key=uuid.uuid4(),
                    lls_key=uuid.uuid4(),
                )
            )
            inserted += 1
        session.commit()

    return SeedResult(inserted=inserted, skipped=skipped)
