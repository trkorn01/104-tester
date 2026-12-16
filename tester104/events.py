"""Olay yolu: Master/Slave olaylarını web arayüzüne ve geçmişe dağıtır."""
from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any

from .protocol import APDU, ASDU, cot_name, quality_text, type_name, value_text

HISTORY_MAX = 5000
QUEUE_MAX = 5000


class EventBus:
    def __init__(self) -> None:
        self.history: deque[dict] = deque(maxlen=HISTORY_MAX)
        self._subs: set[asyncio.Queue] = set()
        self._seq = 0

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_MAX)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def emit(self, kind: str, **data: Any) -> dict:
        self._seq += 1
        ev = {"kind": kind, "id": self._seq, "ts": time.time(), **data}
        if kind in ("frame", "log"):
            self.history.append(ev)
        for q in list(self._subs):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass  # yavaş istemci: olay atlanır
        return ev

    def clear(self) -> None:
        self.history.clear()

    # --- kısayollar ---------------------------------------------------------
    def frame(self, source: str, direction: str, raw: bytes, apdu: APDU | None,
              asdu: ASDU | None, error: str | None) -> None:
        spec = asdu.spec if asdu else None
        objs = []
        if asdu is not None and spec is not None:
            is_mon = spec.category == "monitor"
            for io in asdu.objects:
                objs.append({
                    "ioa": io.ioa,
                    "value": value_text(asdu.type_id, io),
                    "q": quality_text(asdu.type_id, io.quality) if is_mon else "",
                    "time": str(io.time) if io.time is not None else "",
                })
        self.emit(
            "frame",
            source=source,
            dir=direction,
            hex=raw.hex(" ").upper(),
            frame=apdu.kind if apdu else "?",
            apci=apdu.describe() if apdu else "",
            asdu=asdu.describe() if asdu else "",
            type=type_name(asdu.type_id) if asdu else "",
            type_id=asdu.type_id if asdu else None,
            type_desc=spec.desc if spec else ("" if asdu is None else "bilinmeyen tip"),
            cot=cot_name(asdu.cot) if asdu else "",
            cot_code=asdu.cot if asdu else None,
            ca=asdu.ca if asdu else None,
            oa=asdu.oa if asdu else None,
            test=bool(asdu and asdu.test),
            sq=bool(asdu and asdu.sq),
            objs=objs,
            negative=bool(asdu and asdu.negative),
            error=error,
        )

    def log(self, source: str, msg: str, level: str = "info") -> None:
        self.emit("log", source=source, level=level, msg=msg)
