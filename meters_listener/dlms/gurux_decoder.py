from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from gurux_common.GXCommon import GXCommon
from gurux_dlms.GXByteBuffer import GXByteBuffer
from gurux_dlms.GXReplyData import GXReplyData
from gurux_dlms.GXDLMSTranslator import GXDLMSTranslator
from gurux_dlms.enums.InterfaceType import InterfaceType
from gurux_dlms.secure import GXDLMSSecureClient

from meters_listener.dlms.system_title import SystemTitle
from meters_listener.models import MeterKeys
from meters_listener.templates import PushTemplate

logger = logging.getLogger(__name__)


def _coerce_scalar(v: Any) -> Any:
    if isinstance(v, (bytes, bytearray)):
        # Prefer ASCII if printable; else hex.
        try:
            s = bytes(v).decode("ascii")
            if all(32 <= b < 127 for b in v):
                return s
        except Exception:
            pass
        return bytes(v).hex().upper()
    return v


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    # Gurux sometimes returns a "structure" as list-like.
    return list(value) if hasattr(value, "__iter__") else [value]


@dataclass
class DecodeResult:
    values: list[Any]
    system_title: Optional[SystemTitle]
    xml: Optional[str]


class GuruxPushDecoder:
    """
    Decode DLMS pushes using Gurux.

    Notes:
    - This decoder accepts a full frame (Wrapper or HDLC); Gurux parses framing based on InterfaceType.
    - For encrypted pushes, you must provide correct keys (block cipher + authentication) in MeterKeys.
    """

    def __init__(self, *, interface: str = "WRAPPER"):
        self.client = GXDLMSSecureClient(True)
        self.client.interfaceType = InterfaceType[interface]
        # Listener-side, we parse incoming frames; addresses are learned from wrapper header.
        self.client.clientAddress = 0
        self.client.serverAddress = 0
        self.translator = GXDLMSTranslator()

        self._reply_buffer = GXByteBuffer()
        self._notify = GXReplyData()

    def decode(
        self,
        *,
        frame: bytes,
        meter: Optional[MeterKeys],
        template: PushTemplate,
    ) -> DecodeResult:
        # Configure ciphering keys if we have a meter.
        if meter is not None:
            self.client.ciphering.blockCipherKey = bytearray(meter.encryption_key)
            self.client.ciphering.authenticationKey = bytearray(meter.authentication_key)
            # Broadcast key might be used depending on meter behavior; set for completeness.
            self.client.ciphering.broadcastBlockCipherKey = bytearray(meter.broadcast_key)

        self._reply_buffer.clear()
        self._reply_buffer.set(frame)

        data = GXReplyData()
        self._notify.clear()

        # Parse (and decrypt if keys are set).
        #
        # Important Gurux nuance:
        # - For notify frames, Gurux returns False even when a full notify was parsed.
        #   (See Gurux push listener example code path.)
        self.client.getData(self._reply_buffer, data, self._notify)
        if not self._notify.complete:
            raise ValueError("No complete notify message in frame.")
        if getattr(self._notify, "isMoreData", None) and self._notify.isMoreData():
            raise ValueError("Notify message indicates more data; stream reassembly not implemented.")

        system_title = self._extract_system_title(frame)
        xml = None
        try:
            # Useful for debugging mismatches.
            xml = self.translator.messageToXml(GXByteBuffer(frame))
        except Exception:
            xml = None

        values = _as_list(self._notify.value)
        values = [_coerce_scalar(v) for v in values]
        return DecodeResult(values=values, system_title=system_title, xml=xml)

    def to_payload(
        self,
        *,
        values: list[Any],
        template: PushTemplate,
        received_at: datetime,
        peer: tuple[str, int],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "received_at": received_at.isoformat(),
            "peer": {"ip": peer[0], "port": peer[1]},
            "template": template.name,
            "fields": {},
        }
        for idx, field in enumerate(template.fields):
            payload["fields"][field.name] = values[idx] if idx < len(values) else None
        return payload

    def extract_system_title(self, frame: bytes) -> Optional[SystemTitle]:
        """
        Best-effort extraction of DLMS system title from the incoming frame without needing keys.
        Useful for identifying which meter keys to use for decryption.
        """
        return self._extract_system_title(frame)

    def _extract_system_title(self, frame: bytes) -> Optional[SystemTitle]:
        """
        Extract system title if present in a GeneralGloCiphering wrapper inside the frame.
        Uses XML translation as the most robust approach across framing types.
        """
        try:
            xml = self.translator.messageToXml(GXByteBuffer(frame))
        except Exception:
            return None
        # Example from Gurux forums: <SystemTitle Value="414243..." />
        import re

        m = re.search(r'SystemTitle Value="([0-9A-Fa-f]+)"', xml)
        if not m:
            return None
        hex_ = m.group(1)
        if len(hex_) % 2 != 0:
            return None
        try:
            raw = bytes.fromhex(hex_)
        except Exception:
            return None
        return SystemTitle(raw=raw)


