from __future__ import annotations

import logging
import random
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from gurux_dlms.GXByteBuffer import GXByteBuffer
from gurux_dlms.GXDateTime import GXDateTime
from gurux_dlms.GXDLMS import GXDLMS
from gurux_dlms.GXDLMSLNParameters import GXDLMSLNParameters
from gurux_dlms.enums.Command import Command
from gurux_dlms.enums.DataType import DataType
from gurux_dlms.enums.InterfaceType import InterfaceType
from gurux_dlms.internal._GXCommon import _GXCommon
from gurux_dlms.secure import GXDLMSSecureClient

from meters_listener.templates import PushTemplate

logger = logging.getLogger(__name__)


def _encode_dummy_value(field_name: str, meter_index: int) -> Any:
    if field_name in ("local_time", "local_date"):
        # DLMS datetime-like can be encoded as octet string; keep as string for simplicity.
        return datetime.now(timezone.utc).isoformat()
    if field_name in ("ldn", "device_id_2", "device_id_3", "device_id_4"):
        return f"ESR_SIM_{meter_index:04d}"
    # numeric-ish
    return float(meter_index) + random.random()


def _encode_structure(settings, values: list[Any]) -> GXByteBuffer:
    bb = GXByteBuffer()
    # Encode as DLMS structure.
    bb.setUInt8(DataType.STRUCTURE)
    bb.setUInt8(len(values))
    for v in values:
        if isinstance(v, float):
            _GXCommon.setData(settings, bb, DataType.FLOAT32, v)
        elif isinstance(v, int):
            _GXCommon.setData(settings, bb, DataType.INT32, v)
        else:
            _GXCommon.setData(settings, bb, DataType.OCTET_STRING, str(v).encode())
    return bb


@dataclass
class Simulator:
    host: str
    port: int
    meters: int
    rate: float
    template: PushTemplate
    mode: str = "plain"  # plain|encrypted
    ldn: str | None = None

    def run(self, *, duration_seconds: int = 30) -> None:
        """
        Sends DLMS Wrapper DATA_NOTIFICATION frames to the listener.

        This is a pragmatic simulator:
        - Plain mode emits unencrypted DataNotification frames with a STRUCTURE payload.
        - Encrypted mode encrypts the PDU using Gurux ciphering (Suite 0) if keys are provided
          via env vars (SIM_BLOCK_CIPHER_KEY_HEX, SIM_AUTH_KEY_HEX, SIM_SYSTEM_TITLE_HEX).
        """
        end = time.time() + duration_seconds
        interval = 1.0 / max(self.rate, 0.0001)

        for i in range(self.meters):
            # Stagger starts slightly.
            time.sleep(0.001)

        sent = 0
        while time.time() < end:
            for meter_idx in range(self.meters):
                frame = self._build_frame(meter_idx)
                self._send(frame)
                sent += 1
            time.sleep(interval)
        logger.info("simulator_done sent=%s", sent)

    def _send(self, frame: bytes) -> None:
        with socket.create_connection((self.host, self.port), timeout=2.0) as s:
            s.sendall(frame)

    def _build_frame(self, meter_idx: int) -> bytes:
        if self.ldn is not None and self.meters != 1:
            raise ValueError("--ldn can only be used when --meters 1")

        client = GXDLMSSecureClient(True)
        client.interfaceType = InterfaceType.WRAPPER
        # Act as "server" generating wrapper frames for push.
        client.settings.isServer = True
        # Wrapper addresses (best-effort; listener will accept any).
        client.serverAddress = 1
        client.clientAddress = 16
        client.settings.pushClientAddress = 0

        values: list[Any] = []
        for f in self.template.fields:
            if f.name == "ldn" and self.ldn is not None:
                values.append(self.ldn)
            else:
                values.append(_encode_dummy_value(f.name, meter_idx))
        payload = _encode_structure(client.settings, values)

        # Build DataNotification PDU.
        p = GXDLMSLNParameters(
            client.settings,
            0,
            Command.DATA_NOTIFICATION,
            0xFF,  # requestType is ignored for data-notification generation
            None,
            payload,
            0xFF,
        )
        p.time = None  # no dedicated timestamp in APDU; values include time/date fields
        messages = GXDLMS.getLnMessages(p)
        if not messages:
            raise RuntimeError("Failed to generate DataNotification message")
        frame = messages[0]

        if self.mode == "encrypted":
            # Enable ciphering for the generated PDU.
            import os
            from gurux_dlms.enums.Security import Security
            from gurux_dlms.GXByteBuffer import GXByteBuffer as _BB

            st_hex = os.getenv("SIM_SYSTEM_TITLE_HEX")
            bc_hex = os.getenv("SIM_BLOCK_CIPHER_KEY_HEX")
            ak_hex = os.getenv("SIM_AUTH_KEY_HEX")
            if not (st_hex and bc_hex and ak_hex):
                raise RuntimeError(
                    "Encrypted simulator mode requires SIM_SYSTEM_TITLE_HEX, "
                    "SIM_BLOCK_CIPHER_KEY_HEX, SIM_AUTH_KEY_HEX"
                )
            client.ciphering.systemTitle = _BB.hexToBytes(st_hex)
            client.ciphering.blockCipherKey = _BB.hexToBytes(bc_hex)
            client.ciphering.authenticationKey = _BB.hexToBytes(ak_hex)
            client.ciphering.security = Security.AUTHENTICATION_ENCRYPTION

            # Cipher the PDU in-place using GXDLMS ciphering logic.
            # Build LN params again but now ciphering enabled.
            p2 = GXDLMSLNParameters(
                client.settings,
                0,
                Command.DATA_NOTIFICATION,
                0xFF,
                None,
                payload,
                0xFF,
            )
            messages = GXDLMS.getLnMessages(p2)
            frame = messages[0]

        return frame


