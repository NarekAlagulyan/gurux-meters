from __future__ import annotations

import argparse
import logging
import os
import time
from queue import Queue
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from meters_listener.config import Settings
from meters_listener.db.init_db import init_db
from meters_listener.db.seed import seed_sim_meters, seed_test_meters
from meters_listener.db.session import create_db_engine, create_session_factory
from meters_listener.db.models import Meter
from meters_listener.logging import configure_logging
from meters_listener.service.pipeline import Pipeline
from meters_listener.service.tcp_listener import TcpPushListener
from meters_listener.simulator.simulator import Simulator, SimulatorMeter
from meters_listener.templates import load_template

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="meters_listener")
    sub = p.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="Run TCP DLMS push listener")
    run.add_argument("--host", default=None)
    run.add_argument("--port", type=int, default=None)
    run.add_argument("--workers", type=int, default=None)
    run.add_argument("--template", default=None)
    run.add_argument("--frame-mode", default=None, choices=["auto", "wrapper", "raw"])
    run.add_argument("--dlms-interface", default=None, choices=["WRAPPER", "HDLC"])

    sim = sub.add_parser("simulate", help="Send simulated DLMS push traffic to a listener")
    sim.add_argument("--host", required=True)
    sim.add_argument("--port", type=int, required=True)
    sim.add_argument("--meters", type=int, default=10)
    sim.add_argument("--rate", type=float, default=1.0, help="messages per second per meter")
    sim.add_argument("--template", default="dlms_clock_c")
    sim.add_argument("--mode", choices=["plain", "encrypted"], default="plain")
    sim.add_argument("--duration", type=int, default=30, help="seconds")
    sim.add_argument(
        "--ldn",
        default=None,
        help="If set, use this exact LDN (only allowed when --meters 1).",
    )
    sim.add_argument(
        "--from-db",
        action="store_true",
        help="Load meters+keys from DB (required to simulate many encrypted meters realistically).",
    )
    sim.add_argument(
        "--db-ldn-prefix",
        default="ESR_SIM_",
        help="When --from-db is set, only load meters whose LDN starts with this prefix.",
    )

    init = sub.add_parser("init-db", help="Create DB schema using SQLAlchemy models")
    init.add_argument(
        "--schema",
        required=False,
        help="Deprecated. Kept for compatibility; schema is created from ORM models.",
    )
    init.add_argument(
        "--drop",
        action="store_true",
        help="Drop all known tables before creating them (DANGEROUS).",
    )

    seed = sub.add_parser("seed-test-meters", help="Insert sample meters for local testing (ORM)")

    seed_sim = sub.add_parser("seed-sim-meters", help="Insert N simulated meters (ORM)")
    seed_sim.add_argument("--count", type=int, default=1000)
    seed_sim.add_argument("--ldn-prefix", default="ESR_SIM_")
    seed_sim.add_argument("--start-index", type=int, default=0)

    return p


def main(argv: list[str] | None = None) -> int:
    # Optional: load env vars from a local `.env` file if present.
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except Exception:
        pass

    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    engine = create_db_engine(settings.database_url)
    session_factory: sessionmaker[Session] = create_session_factory(engine)

    if args.cmd == "init-db":
        init_db(engine=engine, drop=bool(getattr(args, "drop", False)))
        if getattr(args, "schema", None):
            logger.info("db_initialized (schema arg ignored) schema=%s", args.schema)
        else:
            logger.info("db_initialized")
        return 0

    if args.cmd == "seed-test-meters":
        res = seed_test_meters(session_factory)
        logger.info("seed_test_meters_done inserted=%s skipped=%s", res.inserted, res.skipped)
        return 0

    if args.cmd == "seed-sim-meters":
        res = seed_sim_meters(
            session_factory,
            count=int(args.count),
            ldn_prefix=str(args.ldn_prefix),
            start_index=int(args.start_index),
        )
        logger.info(
            "seed_sim_meters_done inserted=%s skipped=%s count=%s prefix=%s start=%s",
            res.inserted,
            res.skipped,
            args.count,
            args.ldn_prefix,
            args.start_index,
        )
        return 0

    if args.cmd == "run":
        host = args.host or settings.host
        port = args.port or settings.port
        workers = args.workers or settings.workers
        template_name = args.template or settings.template
        frame_mode = args.frame_mode or settings.frame_mode
        dlms_interface = args.dlms_interface or settings.dlms_interface

        template = load_template(template_name)
        q: Queue[Any] = Queue(maxsize=settings.queue_maxsize)
        # SQLAlchemy engine manages pooling internally.

        pipeline = Pipeline(
            in_queue=q,
            session_factory=session_factory,
            template=template,
            workers=workers,
            dlms_interface=dlms_interface,
        )
        pipeline.start()

        listener = TcpPushListener(
            host=host,
            port=port,
            out_queue=q,
            frame_mode=frame_mode,
        )
        listener.start()

        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("shutting_down")
        finally:
            listener.stop()
            pipeline.stop()
        return 0

    if args.cmd == "simulate":
        template = load_template(args.template)
        meters_data: list[SimulatorMeter] | None = None
        if args.from_db:
            with session_factory() as s:
                rows = (
                    s.query(Meter)
                    .filter(Meter.ldn.like(f"{args.db_ldn_prefix}%"))
                    .order_by(Meter.ldn.asc())
                    .limit(int(args.meters))
                    .all()
                )
            meters_data = [
                SimulatorMeter(
                    ldn=r.ldn,
                    serial_number=int(r.serial_number) if r.serial_number is not None else None,
                    encryption_key_bytes=r.encryption_key.bytes,
                    authentication_key_bytes=r.authentification_key.bytes,
                )
                for r in rows
            ]
            logger.info("simulate_loaded_meters_from_db count=%s prefix=%s", len(meters_data), args.db_ldn_prefix)

        sim = Simulator(
            host=args.host,
            port=args.port,
            meters=args.meters,
            rate=args.rate,
            template=template,
            mode=args.mode,
            ldn=args.ldn,
            meters_data=meters_data,
        )
        sim.run(duration_seconds=args.duration)
        return 0

    raise ValueError(args.cmd)
