"""IEC 104 bağlantı katmanı (Master ve Slave ortak).

- k: onaylanmamış en fazla gönderilen I-çerçevesi
- w: en geç kaç alınan I-çerçevesinden sonra S ile onay verilir
- t0: bağlantı kurma zaman aşımı (Master kullanır)
- t1: gönderilen I / U(act) çerçevesi için onay bekleme süresi -> aşılırsa bağlantı kapatılır
- t2: veri yokken alınan I-çerçevelerini S ile onaylama süresi (t2 < t1)
- t3: boşta kalınca TESTFR gönderme süresi
"""
from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import asdict, dataclass
from typing import Callable

from .protocol import (APDU, ASDU, SEQ_MOD, ASDUError, FrameError, FrameParser, UFunc,
                       i_frame, s_frame, seq_diff, u_frame)
from .protocol.apci import U_CONFIRM

TICK = 0.05
TX_QUEUE_MAX = 10000


@dataclass
class LinkParams:
    k: int = 12
    w: int = 8
    t0: float = 30.0
    t1: float = 15.0
    t2: float = 10.0
    t3: float = 20.0

    def validate(self) -> None:
        if not 1 <= self.k <= 32767:
            raise ValueError("k 1..32767 olmalı")
        if not 1 <= self.w <= self.k:
            raise ValueError("w 1..k olmalı")
        for name in ("t0", "t1", "t2", "t3"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} pozitif olmalı")
        if self.t2 >= self.t1:
            raise ValueError("t2, t1'den küçük olmalı")

    def to_dict(self) -> dict:
        return asdict(self)


# Olay geri çağırma imzaları
FrameCb = Callable[[str, bytes, "APDU | None", "ASDU | None", "str | None"], None]
AsduCb = Callable[[ASDU], None]
StateCb = Callable[[str, str], None]


class Link:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
                 params: LinkParams, *, on_frame: FrameCb, on_asdu: AsduCb, on_state: StateCb):
        self.reader = reader
        self.writer = writer
        self.params = params
        self.on_frame = on_frame
        self.on_asdu = on_asdu
        self.on_state = on_state
        peer = writer.get_extra_info("peername")
        self.peer = f"{peer[0]}:{peer[1]}" if peer else "?"

        self.vs = 0  # sıradaki gönderim numarası V(S)
        self.vr = 0  # sıradaki beklenen alım numarası V(R)
        self.ack = 0  # karşı tarafın onayladığı son N(R)
        self.unacked_rx = 0  # alınan ama henüz onaylanmamış I sayısı
        self.started = False
        self.closed = False
        self.close_reason = ""
        self.stats = {"tx_i": 0, "rx_i": 0, "tx_s": 0, "rx_s": 0, "tx_u": 0, "rx_u": 0}
        # Sağlık ölçümleri (duvar saati, saniye)
        self.connected_at = time.time()
        self.last_rx: float | None = None  # herhangi bir çerçeve
        self.last_rx_i: float | None = None  # I-çerçevesi (veri)
        self.last_tx: float | None = None
        self.rtt_last: float | None = None  # TESTFR act -> con (ms)
        self.rtt_sum = 0.0
        self.rtt_count = 0
        self.rtt_max = 0.0
        self._testfr_sent: float | None = None

        self._parser = FrameParser()
        self._tx_queue: deque[ASDU] = deque(maxlen=TX_QUEUE_MAX)
        self._t1_pending: deque[tuple[int, float]] = deque()  # (ns, son tarih)
        self._u_pending: dict[int, float] = {}  # act fonksiyonu -> son tarih
        self._u_waiters: dict[int, list[asyncio.Future]] = {}
        self._t2_deadline: float | None = None
        self._t3_deadline = 0.0
        self._wake = asyncio.Event()
        self._write_lock = asyncio.Lock()

    # --- durum -------------------------------------------------------------
    @property
    def outstanding(self) -> int:
        return seq_diff(self.vs, self.ack)

    @property
    def queued(self) -> int:
        return len(self._tx_queue)

    def info(self) -> dict:
        return {
            "peer": self.peer, "started": self.started, "closed": self.closed,
            "vs": self.vs, "vr": self.vr, "ack": self.ack, "outstanding": self.outstanding,
            "unacked_rx": self.unacked_rx, "queued": self.queued, **self.stats,
            "connected_at": self.connected_at, "last_rx": self.last_rx, "last_rx_i": self.last_rx_i,
            "last_tx": self.last_tx, "rtt_last": self.rtt_last, "rtt_max": self.rtt_max,
            "rtt_avg": (self.rtt_sum / self.rtt_count) if self.rtt_count else None,
            "rtt_count": self.rtt_count,
        }

    # --- yaşam döngüsü ------------------------------------------------------
    async def run(self) -> None:
        self._t3_deadline = time.monotonic() + self.params.t3
        timer = asyncio.create_task(self._timer_loop())
        sender = asyncio.create_task(self._sender_loop())
        try:
            await self._reader_loop()
        except asyncio.CancelledError:
            self.close("Görev iptal edildi")
            raise
        except (ConnectionError, OSError) as e:
            self.close(f"Bağlantı hatası: {e}")
        finally:
            self.close("Bağlantı sonlandı")
            for t in (timer, sender):
                t.cancel()
            await asyncio.gather(timer, sender, return_exceptions=True)

    def close(self, reason: str) -> None:
        if self.closed:
            return
        self.closed = True
        self.started = False
        self.close_reason = reason
        try:
            self.writer.close()
        except Exception:  # noqa: BLE001
            pass
        for futs in self._u_waiters.values():
            for f in futs:
                if not f.done():
                    f.set_exception(ConnectionError(reason))
        self._u_waiters.clear()
        self._wake.set()
        self.on_state("closed", reason)

    # --- gönderim ----------------------------------------------------------
    def enqueue(self, asdu: ASDU) -> None:
        """ASDU'yu gönderim kuyruğuna koyar. STARTDT ve k penceresi uygun olunca gider."""
        if self.closed:
            raise ConnectionError("Bağlantı kapalı")
        self._tx_queue.append(asdu)
        self._wake.set()

    async def send_u(self, func: UFunc, wait: bool = False) -> None:
        fut = None
        if func in U_CONFIRM:
            self._u_pending[func] = time.monotonic() + self.params.t1
            if wait:
                fut = asyncio.get_running_loop().create_future()
                self._u_waiters.setdefault(func, []).append(fut)
        if func == UFunc.TESTFR_ACT:
            self._testfr_sent = time.monotonic()
        await self._write(u_frame(func), "tx_u")
        if fut is not None:
            await fut

    async def send_raw(self, data: bytes) -> None:
        """Hata enjeksiyonu / el ile test: baytları sıra numarasına dokunmadan yollar."""
        await self._write(data, None)

    async def _send_s(self) -> None:
        self.unacked_rx = 0
        self._t2_deadline = None
        await self._write(s_frame(self.vr), "tx_s")

    async def _send_i(self, asdu: ASDU) -> None:
        try:
            payload = asdu.encode()
        except ASDUError as e:
            self.on_frame("tx", b"", None, asdu, f"Kodlanamadı, gönderilmedi: {e}")
            return
        frame = i_frame(self.vs, self.vr, payload)
        self._t1_pending.append((self.vs, time.monotonic() + self.params.t1))
        self.vs = (self.vs + 1) % SEQ_MOD
        self.unacked_rx = 0  # I-çerçevesi N(R) ile onay taşır
        self._t2_deadline = None
        await self._write(frame, "tx_i", asdu)

    async def _write(self, frame: bytes, stat: str | None, asdu: ASDU | None = None) -> None:
        if self.closed:
            raise ConnectionError("Bağlantı kapalı")
        async with self._write_lock:
            self.writer.write(frame)
            await self.writer.drain()
        if stat:
            self.stats[stat] += 1
        self.last_tx = time.time()
        self._report("tx", frame, asdu)

    def _report(self, direction: str, frame: bytes, asdu: ASDU | None = None) -> None:
        apdu, err = None, None
        try:
            apdu = APDU.decode(frame)
            if apdu.kind == "I" and asdu is None:
                asdu = ASDU.decode(apdu.asdu)
        except (FrameError, ASDUError) as e:
            err = str(e)
        self.on_frame(direction, frame, apdu, asdu, err)

    async def _sender_loop(self) -> None:
        while not self.closed:
            await self._wake.wait()
            self._wake.clear()
            try:
                while (self._tx_queue and self.started and not self.closed
                       and self.outstanding < self.params.k):
                    await self._send_i(self._tx_queue.popleft())
            except (ConnectionError, OSError) as e:
                self.close(f"Gönderim hatası: {e}")

    # --- alım --------------------------------------------------------------
    async def _reader_loop(self) -> None:
        while not self.closed:
            data = await self.reader.read(4096)
            if not data:
                self.close("Karşı taraf bağlantıyı kapattı")
                return
            self._t3_deadline = time.monotonic() + self.params.t3
            self.last_rx = time.time()
            for item in self._parser.feed(data):
                if isinstance(item, FrameError):
                    self.on_frame("rx", data, None, None, str(item))
                    self.close(f"Çerçeve hatası: {item}")
                    return
                await self._handle(item)
                if self.closed:
                    return

    async def _handle(self, frame: bytes) -> None:
        try:
            apdu = APDU.decode(frame)
        except FrameError as e:
            self.on_frame("rx", frame, None, None, str(e))
            self.close(f"Çerçeve hatası: {e}")
            return

        if apdu.kind == "I":
            self.stats["rx_i"] += 1
            self.last_rx_i = time.time()
            asdu, err = None, None
            try:
                asdu = ASDU.decode(apdu.asdu)
            except ASDUError as e:
                err = str(e)
            if not self.started:
                err = (err + "; " if err else "") + "STARTDT aktif değilken I-çerçevesi alındı"
            self.on_frame("rx", frame, apdu, asdu, err)
            if apdu.ns != self.vr:
                self.close(f"Sıra hatası: beklenen N(S)={self.vr}, gelen {apdu.ns}")
                return
            self.vr = (self.vr + 1) % SEQ_MOD
            if not self._process_ack(apdu.nr):
                return
            self.unacked_rx += 1
            if self._t2_deadline is None:
                self._t2_deadline = time.monotonic() + self.params.t2
            if self.unacked_rx >= self.params.w:
                await self._send_s()
            if asdu is not None:
                self.on_asdu(asdu)
            return

        if apdu.kind == "S":
            self.stats["rx_s"] += 1
            self.on_frame("rx", frame, apdu, None, None)
            self._process_ack(apdu.nr)
            return

        self.stats["rx_u"] += 1
        self.on_frame("rx", frame, apdu, None, None)
        f = apdu.ufunc
        if f == UFunc.STARTDT_ACT:
            await self._write(u_frame(UFunc.STARTDT_CON), "tx_u")
            self._set_started(True)
        elif f == UFunc.STOPDT_ACT:
            if self.unacked_rx:
                await self._send_s()
            await self._write(u_frame(UFunc.STOPDT_CON), "tx_u")
            self._set_started(False)
        elif f == UFunc.TESTFR_ACT:
            await self._write(u_frame(UFunc.TESTFR_CON), "tx_u")
        elif f in (UFunc.STARTDT_CON, UFunc.STOPDT_CON, UFunc.TESTFR_CON):
            act = {UFunc.STARTDT_CON: UFunc.STARTDT_ACT, UFunc.STOPDT_CON: UFunc.STOPDT_ACT,
                   UFunc.TESTFR_CON: UFunc.TESTFR_ACT}[f]
            self._u_pending.pop(act, None)
            if f == UFunc.TESTFR_CON and self._testfr_sent is not None:
                rtt = (time.monotonic() - self._testfr_sent) * 1000
                self._testfr_sent = None
                self.rtt_last = rtt
                self.rtt_sum += rtt
                self.rtt_count += 1
                self.rtt_max = max(self.rtt_max, rtt)
            for fut in self._u_waiters.pop(act, []):
                if not fut.done():
                    fut.set_result(None)
            if f == UFunc.STARTDT_CON:
                self._set_started(True)
            elif f == UFunc.STOPDT_CON:
                self._set_started(False)

    def _set_started(self, started: bool) -> None:
        if self.started == started:
            return
        self.started = started
        self.on_state("started" if started else "stopped", "")
        self._wake.set()

    def _process_ack(self, nr: int) -> bool:
        if seq_diff(nr, self.ack) > self.outstanding:
            self.close(f"Geçersiz N(R)={nr} (onaylanmamış aralık {self.ack}..{self.vs})")
            return False
        self.ack = nr
        while len(self._t1_pending) > self.outstanding:
            self._t1_pending.popleft()
        self._wake.set()
        return True

    # --- zamanlayıcılar ------------------------------------------------------
    async def _timer_loop(self) -> None:
        while not self.closed:
            await asyncio.sleep(TICK)
            now = time.monotonic()
            try:
                if self._t1_pending and now >= self._t1_pending[0][1]:
                    self.close(f"t1 zaman aşımı: N(S)={self._t1_pending[0][0]} onaylanmadı")
                    return
                for func, deadline in list(self._u_pending.items()):
                    if now >= deadline:
                        self.close(f"t1 zaman aşımı: {UFunc(func).name} onaylanmadı")
                        return
                if self._t2_deadline is not None and now >= self._t2_deadline and self.unacked_rx:
                    await self._send_s()
                if now >= self._t3_deadline:
                    self._t3_deadline = now + self.params.t3
                    if UFunc.TESTFR_ACT not in self._u_pending:
                        await self.send_u(UFunc.TESTFR_ACT)
            except (ConnectionError, OSError) as e:
                self.close(f"Zamanlayıcı gönderim hatası: {e}")
                return
