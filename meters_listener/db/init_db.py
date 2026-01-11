from __future__ import annotations

from sqlalchemy.engine import Engine

from meters_listener.db.models import Base
from meters_listener.db.session import ensure_extensions


def init_db(*, engine: Engine, drop: bool = False) -> None:
    """
    Initialize database schema using SQLAlchemy models.
    This removes the need to apply DB_Schema_1.2.sql manually.
    """
    ensure_extensions(engine)
    if drop:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

