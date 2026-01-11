from __future__ import annotations

import os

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
from gurux_dlms.enums.Security import Security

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


@dataclass(frozen=True)
class SimulatorMeter:
    ldn: str
    serial_number: int | None
    encryption_key_bytes: bytes
    authentication_key_bytes: bytes


def _system_title_from_serial(serial: int | None) -> bytes:
    """
    Build an 8-byte system title whose last 4 bytes encode the serial number.
    This matches the listener heuristic: last 4 bytes → uint32 serial.
    """
    if serial is None:
        serial = 0
    return b"SIMT" + int(serial).to_bytes(4, "big", signed=False)


@dataclass
class Simulator:
    host: str
    port: int
    meters: int
    rate: float
    template: PushTemplate
    mode: str = "plain"  # plain|encrypted
    ldn: str | None = None
    meters_data: list[SimulatorMeter] | None = None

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

        # Stagger starts slightly.
        for _ in range(self.meters if self.meters_data is None else len(self.meters_data)):
            # Stagger starts slightly.
            time.sleep(0.001)

        sent = 0
        while time.time() < end:
            if self.meters_data is None:
                meter_items: list[tuple[int, SimulatorMeter | None]] = [(i, None) for i in range(self.meters)]
            else:
                meter_items = list(enumerate(self.meters_data))

            for meter_idx, meter in meter_items:
                frame = self._build_frame(meter_idx, meter)
                self._send(frame)
                sent += 1
            time.sleep(interval)
        logger.info("simulator_done sent=%s", sent)

    def _send(self, frame: bytes) -> None:
        with socket.create_connection((self.host, self.port), timeout=2.0) as s:
            s.sendall(frame)

    def _build_frame(self, meter_idx: int, meter: SimulatorMeter | None) -> bytes:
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
            if f.name == "ldn":
                if self.ldn is not None:
                    values.append(self.ldn)
                elif meter is not None:
                    values.append(meter.ldn)
                else:
                    values.append(_encode_dummy_value(f.name, meter_idx))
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
            if meter is not None:
                client.ciphering.systemTitle = _system_title_from_serial(meter.serial_number)
                client.ciphering.blockCipherKey = bytearray(meter.encryption_key_bytes)
                client.ciphering.authenticationKey = bytearray(meter.authentication_key_bytes)
            else:
                st_hex = os.getenv("SIM_SYSTEM_TITLE_HEX")
                bc_hex = os.getenv("SIM_BLOCK_CIPHER_KEY_HEX")
                ak_hex = os.getenv("SIM_AUTH_KEY_HEX")
                if not (st_hex and bc_hex and ak_hex):
                    raise RuntimeError(
                        "Encrypted simulator mode requires SIM_SYSTEM_TITLE_HEX, "
                        "SIM_BLOCK_CIPHER_KEY_HEX, SIM_AUTH_KEY_HEX "
                        "(or use --from-db to load per-meter keys)"
                    )
                client.ciphering.systemTitle = GXByteBuffer.hexToBytes(st_hex)
                client.ciphering.blockCipherKey = GXByteBuffer.hexToBytes(bc_hex)
                client.ciphering.authenticationKey = GXByteBuffer.hexToBytes(ak_hex)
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


