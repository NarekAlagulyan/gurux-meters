from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # Network
    host: str = "0.0.0.0"
    port: int = 50005
    frame_mode: str = "auto"  # auto|wrapper|raw

    # Pipeline
    workers: int = 4
    queue_maxsize: int = 10_000

    # DLMS
    template: str = "dlms_clock_c"
    dlms_interface: str = "WRAPPER"  # Gurux InterfaceType string
    dlms_security: str = "AUTO"  # AUTO|NONE|AUTH|ENC|AUTH_ENC

    # DB
    database_url: str = "postgresql://postgres:postgres@localhost:5499/postgres"

    @staticmethod
    def from_env() -> "Settings":
        def get_int(name: str, default: int) -> int:
            val = os.getenv(name)
            return default if val is None else int(val)

        return Settings(
            host=os.getenv("LISTENER_HOST", "0.0.0.0"),
            port=get_int("LISTENER_PORT", 50005),
            frame_mode=os.getenv("FRAME_MODE", "auto"),
            workers=get_int("WORKERS", 4),
            queue_maxsize=get_int("QUEUE_MAXSIZE", 10_000),
            template=os.getenv("PUSH_TEMPLATE", "dlms_clock_c"),
            dlms_interface=os.getenv("DLMS_INTERFACE", "WRAPPER"),
            dlms_security=os.getenv("DLMS_SECURITY", "AUTO"),
            database_url=os.getenv(
                "DATABASE_URL",
                "postgresql://postgres:postgres@localhost:5499/postgres"
            ),
        )


