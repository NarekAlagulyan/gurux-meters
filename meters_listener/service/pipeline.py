from __future__ import annotations

import logging
from datetime import datetime, timezone
from queue import Queue
from threading import Event, Thread, current_thread
from typing import Optional

from sqlalchemy.orm import Session, sessionmaker

from meters_listener.db.repo import Repo
from meters_listener.dlms.gurux_decoder import GuruxPushDecoder
from meters_listener.dlms.system_title import guess_serial_from_system_title
from meters_listener.models import InboundFrame
from meters_listener.templates import PushTemplate

logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(
            self,
            *,
            in_queue: Queue[InboundFrame],
            session_factory: sessionmaker[Session],
            template: PushTemplate,
            workers: int = 4,
            dlms_interface: str = "WRAPPER",
    ):
        self._q = in_queue
        self._repo = Repo(session_factory)
        self._template = template
        self._decoder = GuruxPushDecoder(interface=dlms_interface)
        self._workers = workers

        self._stop = Event()
        self._threads: list[Thread] = []

    def start(self) -> None:
        for i in range(self._workers):
            t = Thread(target=self._worker_loop, name=f"worker-{i + 1}", daemon=True)
            self._threads.append(t)
            t.start()
            logger.info("pipeline_worker_started name=%s", t.name)

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=3)

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                inbound = self._q.get()
            except Exception:
                continue
            try:
                self._process_one(inbound)
            except Exception:
                logger.exception(
                    "pipeline_worker_error name=%s peer=%s",
                    current_thread().name,
                    (inbound.peer_ip, inbound.peer_port),
                )
            finally:
                self._q.task_done()

    def _process_one(self, inbound: InboundFrame) -> None:
        repo = self._repo
        peer = (inbound.peer_ip, inbound.peer_port)

        # Identification strategy (ordered to work for encrypted pushes):
        # 1) By source IP (meter.ip_module) when available.
        # 2) By SystemTitle (extractable without keys) → serial heuristic.
        # 3) Plain-text decode without meter keys → first value is LDN.
        meter = repo.get_meter_by_ip(inbound.peer_ip)
        if meter:
            logger.info("meter_identified_by_ip peer=%s meter_id=%s ldn=%s", peer, meter.meter_id, meter.ldn)

        system_title = self._decoder.extract_system_title(inbound.frame)
        if meter is None and system_title is not None:
            serial = guess_serial_from_system_title(system_title)
            if serial is not None:
                meter = repo.get_meter_by_serial(serial)
                if meter:
                    logger.info(
                        "meter_identified_by_system_title peer=%s meter_id=%s ldn=%s serial=%s",
                        peer,
                        meter.meter_id,
                        meter.ldn,
                        serial,
                    )

        plain_decode = None
        if meter is None:
            try:
                plain_decode = self._decoder.decode(frame=inbound.frame, meter=None, template=self._template)
            except Exception:
                plain_decode = None
            if plain_decode and plain_decode.values:
                ldn_guess = str(plain_decode.values[0])
                meter = repo.get_meter_by_ldn(ldn_guess)
                if meter:
                    logger.info(
                        "meter_identified_by_ldn peer=%s meter_id=%s ldn=%s",
                        peer,
                        meter.meter_id,
                        meter.ldn,
                    )

        if meter is None:
            repo.insert_listener_log(
                event_type="frame_discarded",
                severity="warning",
                source_ip=inbound.peer_ip,
                message="Could not identify meter for frame; discarded (schema requires meter_id).",
            )
            return

        # Persist raw frame first (schema requires meter_id).
        push_id = repo.insert_push_raw(meter_id=meter.meter_id, received_at=inbound.received_at, raw_frame=inbound.frame)

        # Decode (and decrypt if keys are available) AFTER raw is persisted.
        try:
            decode = self._decoder.decode(frame=inbound.frame, meter=meter, template=self._template)
        except Exception as e:
            repo.insert_listener_log(
                event_type="parse_error",
                severity="warning",
                meter_id=meter.meter_id,
                push_id=push_id,
                source_ip=inbound.peer_ip,
                message=f"Failed to decode/decrypt push: {type(e).__name__}: {e}",
            )
            return

        ldn = str(decode.values[0]) if decode.values else meter.ldn

        payload = self._decoder.to_payload(
            values=decode.values,
            template=self._template,
            received_at=inbound.received_at,
            peer=peer,
        )
        payload["ldn"] = ldn
        if decode.system_title:
            payload["system_title"] = decode.system_title.hex
        if decode.xml:
            payload["_debug_xml"] = decode.xml

        repo.insert_reading_decrypted(push_id=push_id, meter_id=meter.meter_id, payload=payload)
        repo.mark_push_decoded(push_id=push_id, read_at=datetime.now(timezone.utc))

        repo.insert_listener_log(
            event_type="frame_received",
            severity="info",
            meter_id=meter.meter_id,
            push_id=push_id,
            source_ip=inbound.peer_ip,
            message="Frame received and decoded",
        )
