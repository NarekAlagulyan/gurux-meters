from __future__ import annotations

import logging
import socket
import threading
from datetime import datetime, timezone
from queue import Queue
from typing import Callable

from meters_listener.dlms.wrapper import split_wrapper_stream
from meters_listener.models import InboundFrame

logger = logging.getLogger(__name__)


class TcpPushListener:
    """
    Minimal TCP server that accepts connections and yields frames into a queue.

    Framing:
    - If incoming bytes look like IEC 62056-47 Wrapper, frames are split by the wrapper length field.
    - Otherwise, the entire stream payload is treated as a single frame.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        out_queue: Queue[InboundFrame],
        frame_mode: str = "auto",
        read_buf_size: int = 64 * 1024,
    ):
        self._host = host
        self._port = port
        self._queue = out_queue
        self._frame_mode = frame_mode
        self._read_buf_size = read_buf_size

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="tcp-listener", daemon=True)
        self._thread.start()
        logger.info("listener_started host=%s port=%s frame_mode=%s", self._host, self._port, self._frame_mode)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def _run(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((self._host, self._port))
            srv.listen(200)
            srv.settimeout(0.5)
            while not self._stop.is_set():
                try:
                    conn, addr = srv.accept()
                except TimeoutError:
                    continue
                except OSError:
                    continue
                threading.Thread(
                    target=self._handle_client,
                    args=(conn, addr),
                    daemon=True
                ).start()

    def _handle_client(self, conn: socket.socket, addr: tuple[str, int]) -> None:
        peer_ip, peer_port = addr[0], int(addr[1])
        logger.info("client_connected peer=%s", addr)
        remainder = b""
        try:
            with conn:
                conn.settimeout(2.0)
                while not self._stop.is_set():
                    try:
                        chunk = conn.recv(self._read_buf_size)
                    except TimeoutError:
                        continue
                    if not chunk:
                        break
                    data = remainder + chunk
                    frames, remainder = self._split_frames(data)
                    now = datetime.now(timezone.utc)
                    for fr in frames:
                        self._queue.put(
                            InboundFrame(
                                received_at=now,
                                peer_ip=peer_ip,
                                peer_port=peer_port,
                                frame=fr,
                            )
                        )
                        preview = fr[:32].hex().upper()
                        logger.info(
                            "frame_enqueued peer=%s bytes=%s qsize=%s hex32=%s",
                            addr,
                            len(fr),
                            self._queue.qsize(),
                            preview,
                        )
        finally:
            logger.info("client_disconnected peer=%s", addr)

    def _split_frames(self, data: bytes) -> tuple[list[bytes], bytes]:
        if self._frame_mode == "raw":
            return [data], b""
        if self._frame_mode == "wrapper":
            return split_wrapper_stream(data)
        # auto
        return split_wrapper_stream(data)


