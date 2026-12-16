"""Master (istemci / kontrol merkezi) rolü.

Bağlantı, komut kaydı ve haberleşme sağlığı (otomatik yeniden bağlanma, periyodik
sorgular, veri bayatlama, TESTFR gidiş-dönüş süresi) burada yönetilir.
"""
from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

from .events import EventBus
from .link import Link, LinkParams
from .protocol import (ASDU, COT, TYPES, CP56Time2a, InformationObject, UFunc, coerce_value,
                       cot_name, json_value, quality_text, type_name, value_text)

SUPERVISOR_TICK = 0.25
COMMAND_LOG_MAX = 2000
FINAL = ("done", "rejected", "timeout", "error")
STATUS_TEXT = {
    "sent": "Gönderildi, onay bekleniyor",
    "selected": "Select onaylandı",
    "confirmed": "Onaylandı (ACT_CON)",
    "done": "Tamamlandı",
    "rejected": "Reddedildi",
    "timeout": "Zaman aşımı",
    "error": "Hata",
}


@dataclass
class HealthConfig:
    """Haberleşme sağlığı parametreleri (0 = kapalı)."""
    auto_reconnect: bool = True
    reconnect_interval: float = 5.0  # s
    reconnect_max: int = 0  # 0 = sınırsız deneme
    gi_interval: float = 0.0  # periyodik genel sorgu (s)
    ci_interval: float = 0.0  # periyodik sayaç sorgusu (s)
    clock_interval: float = 0.0  # periyodik saat senkronizasyonu (s)
    testfr_interval: float = 0.0  # periyodik TESTFR, gidiş-dönüş ölçümü (s)
    stale_timeout: float = 60.0  # bu süre veri gelmezse uyarı (s)
    rtt_warn_ms: float = 500.0  # TESTFR yanıtı bu süreyi aşarsa uyarı
    cmd_timeout: float = 10.0  # komut onayı bekleme süresi (s)

    def validate(self) -> None:
        for k in ("gi_interval", "ci_interval", "clock_interval", "testfr_interval",
                  "stale_timeout", "rtt_warn_ms"):
            if getattr(self, k) < 0:
                raise ValueError(f"{k} negatif olamaz")
        for k in ("gi_interval", "ci_interval", "clock_interval", "testfr_interval"):
            v = getattr(self, k)
            if 0 < v < 1:
                raise ValueError(f"{k} en az 1 s olmalı (0 = kapalı)")
        if self.reconnect_interval < 1:
            raise ValueError("Yeniden bağlanma aralığı en az 1 s olmalı")
        if self.reconnect_max < 0:
            raise ValueError("Yeniden bağlanma deneme sayısı negatif olamaz")
        if self.cmd_timeout <= 0:
            raise ValueError("Komut zaman aşımı pozitif olmalı")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MasterConfig:
    host: str = "127.0.0.1"
    port: int = 2404
    ca: int = 1
    params: LinkParams = field(default_factory=LinkParams)
    auto_startdt: bool = True
    auto_gi: bool = False
    tz_offset: float = 3.0  # saat senkronizasyonu: UTC + ofset (saat)
    health: HealthConfig = field(default_factory=HealthConfig)

    def validate(self) -> None:
        self.params.validate()
        self.health.validate()
        if not -12 <= self.tz_offset <= 14:
            raise ValueError("GMT ofseti -12..+14 olmalı")

    def to_dict(self) -> dict:
        return {"host": self.host, "port": self.port, "ca": self.ca, "params": self.params.to_dict(),
                "auto_startdt": self.auto_startdt, "auto_gi": self.auto_gi,
                "tz_offset": self.tz_offset, "health": self.health.to_dict()}


def tz_label(offset: float) -> str:
    sign = "+" if offset >= 0 else "-"
    h = int(abs(offset))
    m = int(round((abs(offset) - h) * 60))
    return f"GMT{sign}{h}" + (f":{m:02d}" if m else "")


def local_time(offset: float) -> datetime:
    """UTC + ofset (tz bilgisi olmayan datetime, CP56Time2a için)."""
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=offset)


class Master:
    def __init__(self, bus: EventBus, name: str = "master") -> None:
        self.bus = bus
        self.name = name
        self.config = MasterConfig()
        self.link: Link | None = None
        self.state = "disconnected"  # disconnected | connecting | connected | started
        self.last_reason = ""
        self.points: dict[str, dict] = {}
        self.commands: deque[dict] = deque(maxlen=COMMAND_LOG_MAX)
        self._cmd_seq = 0
        self._task: asyncio.Task | None = None
        self._sup: asyncio.Task | None = None
        self._waiters: dict[tuple[int, int], asyncio.Future] = {}
        # sağlık
        self._want = False  # kullanıcı bağlı kalmak istiyor
        self.next_reconnect: float | None = None
        self.reconnect_attempt = 0
        self.counters = {"connects": 0, "disconnects": 0, "reconnects": 0, "t1_timeouts": 0,
                         "seq_errors": 0, "negatives": 0, "cmd_timeouts": 0}
        self.started_at: float | None = None
        self.stale = False
        self._due: dict[str, float] = {}
        self._recent: deque[tuple[float, str]] = deque(maxlen=200)  # (ts, olay) son uyarılar

    # --- durum -------------------------------------------------------------
    def _set_state(self, state: str, reason: str = "") -> None:
        self.state = state
        if reason:
            self.last_reason = reason
        self.bus.emit("state", source=self.name, state=state, reason=reason)

    def info(self) -> dict:
        return {
            "state": self.state,
            "reason": self.last_reason,
            "config": self.config.to_dict(),
            "link": self.link.info() if self.link and not self.link.closed else None,
            "health": self.health(),
        }

    def _require_link(self) -> Link:
        if self.link is None or self.link.closed:
            raise RuntimeError("Bağlı değil")
        return self.link

    def set_options(self, health: HealthConfig | None = None, tz_offset: float | None = None,
                    auto_gi: bool | None = None) -> None:
        """Bağlıyken de uygulanabilen ayarlar."""
        if health is not None:
            health.validate()
            self.config.health = health
            self._reset_due()
        if tz_offset is not None:
            if not -12 <= tz_offset <= 14:
                raise ValueError("GMT ofseti -12..+14 olmalı")
            self.config.tz_offset = tz_offset
        if auto_gi is not None:
            self.config.auto_gi = auto_gi

    # --- bağlantı ------------------------------------------------------------
    async def connect(self, cfg: MasterConfig) -> None:
        if self.state in ("connecting", "connected", "started"):
            raise RuntimeError("Zaten bağlı ya da bağlanıyor")
        cfg.validate()
        await self._stop_supervisor()
        self.config = cfg
        self._want = True
        self.reconnect_attempt = 0
        self.next_reconnect = None
        self._sup = asyncio.create_task(self._supervisor())
        try:
            await self._open()
        except ConnectionError:
            if cfg.health.auto_reconnect:
                self._schedule_reconnect()
            else:
                self._want = False
            raise

    async def _open(self) -> None:
        cfg = self.config
        self._set_state("connecting")
        self.bus.log(self.name, f"{cfg.host}:{cfg.port} adresine bağlanılıyor (t0={cfg.params.t0}s)")
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(cfg.host, cfg.port), cfg.params.t0)
        except (OSError, asyncio.TimeoutError) as e:
            reason = "t0 zaman aşımı" if isinstance(e, asyncio.TimeoutError) else str(e)
            self._set_state("disconnected", f"Bağlanılamadı: {reason}")
            self.bus.log(self.name, f"Bağlanılamadı: {reason}", "error")
            raise ConnectionError(f"Bağlanılamadı: {reason}") from e

        self.link = Link(reader, writer, cfg.params,
                         on_frame=lambda d, raw, apdu, asdu, err: self.bus.frame(self.name, d, raw, apdu, asdu, err),
                         on_asdu=self._on_asdu, on_state=self._on_link_state)
        self.counters["connects"] += 1
        self.reconnect_attempt = 0
        self.next_reconnect = None
        self._set_state("connected")
        self.bus.log(self.name, f"TCP bağlantısı kuruldu: {self.link.peer}")
        self._task = asyncio.create_task(self.link.run())
        if cfg.auto_startdt:
            await self.link.send_u(UFunc.STARTDT_ACT)

    async def disconnect(self) -> None:
        self._want = False
        self.next_reconnect = None
        await self._stop_supervisor()
        if self.link and not self.link.closed:
            self.link.close("Kullanıcı bağlantıyı kesti")
        if self._task:
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        if self.state != "disconnected":
            self._set_state("disconnected")

    async def _stop_supervisor(self) -> None:
        sup, self._sup = self._sup, None
        if sup and sup is not asyncio.current_task():
            sup.cancel()
            await asyncio.gather(sup, return_exceptions=True)

    def _schedule_reconnect(self) -> None:
        h = self.config.health
        if not (self._want and h.auto_reconnect):
            return
        if h.reconnect_max and self.reconnect_attempt >= h.reconnect_max:
            self.bus.log(self.name, f"Yeniden bağlanma {h.reconnect_max} denemede başarısız, durduruldu", "error")
            self._want = False
            self.next_reconnect = None
            return
        self.next_reconnect = time.time() + h.reconnect_interval
        self.bus.log(self.name, f"{h.reconnect_interval:g} s sonra yeniden bağlanılacak", "warn")

    def _on_link_state(self, state: str, reason: str) -> None:
        if state == "started":
            self.started_at = time.time()
            self.stale = False
            self._reset_due()
            self._set_state("started")
            if self.config.auto_gi:
                self.general_interrogation(label="Otomatik GI")
        elif state == "stopped":
            self.started_at = None
            self._set_state("connected")
        elif state == "closed":
            self.started_at = None
            self.counters["disconnects"] += 1
            if "t1" in reason:
                self.counters["t1_timeouts"] += 1
                self._recent.append((time.time(), "t1"))
            if "Sıra hatası" in reason or "N(R)" in reason:
                self.counters["seq_errors"] += 1
                self._recent.append((time.time(), "seq"))
            self._set_state("disconnected", reason)
            self.bus.log(self.name, f"Bağlantı kapandı: {reason}", "warn")
            for fut in self._waiters.values():
                if not fut.done():
                    fut.set_exception(ConnectionError(reason))
            self._waiters.clear()
            if self._want and "Kullanıcı" not in reason:
                self._schedule_reconnect()

    async def startdt(self) -> None:
        await self._require_link().send_u(UFunc.STARTDT_ACT)

    async def stopdt(self) -> None:
        await self._require_link().send_u(UFunc.STOPDT_ACT)

    async def testfr(self) -> None:
        await self._require_link().send_u(UFunc.TESTFR_ACT)

    async def send_raw(self, data: bytes) -> None:
        await self._require_link().send_raw(data)
        self._record(None, None, data.hex(" ").upper(), mode="ham", label="Ham çerçeve", final="done")

    # --- gözetim döngüsü ------------------------------------------------------
    def _reset_due(self) -> None:
        now = time.time()
        h = self.config.health
        self._due = {k: now + getattr(h, f"{k}_interval")
                     for k in ("gi", "ci", "clock", "testfr") if getattr(h, f"{k}_interval") > 0}

    async def _supervisor(self) -> None:
        while True:
            await asyncio.sleep(SUPERVISOR_TICK)
            try:
                await self._supervise_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — gözetim hiç durmamalı
                self.bus.log(self.name, f"Gözetim hatası: {e}", "error")

    async def _supervise_once(self) -> None:
        now = time.time()
        h = self.config.health
        # komut zaman aşımları
        for rec in self.commands:
            if rec["status"] in ("sent", "selected") and rec["type_id"] is not None and now - rec["ts"] > h.cmd_timeout:
                self.counters["cmd_timeouts"] += 1
                self._recent.append((now, "cmd_timeout"))
                self._update_rec(rec, "timeout")
        # yeniden bağlanma
        if self.state == "disconnected":
            if self._want and self.next_reconnect is not None and now >= self.next_reconnect:
                self.next_reconnect = None
                self.reconnect_attempt += 1
                self.counters["reconnects"] += 1
                self.bus.log(self.name, f"Yeniden bağlanma denemesi #{self.reconnect_attempt}")
                try:
                    await self._open()
                except ConnectionError:
                    self._schedule_reconnect()
            return
        if self.state != "started" or self.link is None:
            return
        # periyodik işler
        for key, due in list(self._due.items()):
            if now < due:
                continue
            self._due[key] = now + getattr(h, f"{key}_interval")
            if key == "gi":
                self.general_interrogation(label="Periyodik GI")
            elif key == "ci":
                self.counter_interrogation(label="Periyodik CI")
            elif key == "clock":
                self.clock_sync(label="Periyodik saat senk.")
            elif key == "testfr" and UFunc.TESTFR_ACT not in self.link._u_pending:  # noqa: SLF001
                await self.link.send_u(UFunc.TESTFR_ACT)
        # veri bayatlama
        if h.stale_timeout > 0:
            last = self.link.last_rx_i or self.started_at or now
            stale = now - last > h.stale_timeout
            if stale and not self.stale:
                self.bus.log(self.name, f"{h.stale_timeout:g} s boyunca veri (I-çerçevesi) gelmedi", "warn")
            elif not stale and self.stale:
                self.bus.log(self.name, "Veri akışı yeniden başladı")
            self.stale = stale

    def health(self) -> dict:
        now = time.time()
        h = self.config.health
        link = self.link if self.link and not self.link.closed else None
        issues: list[str] = []
        level = "ok"
        if self.state == "disconnected":
            level = "off" if not self._want else "bad"
            if self._want:
                issues.append("Bağlantı yok, yeniden bağlanma bekleniyor" if self.next_reconnect
                              else "Bağlantı yok")
        elif self.state in ("connecting",):
            level = "warn"
            issues.append("Bağlanıyor")
        elif self.state == "connected":
            level = "warn"
            issues.append("Veri aktarımı kapalı (STOPDT)")
        if link:
            if h.stale_timeout > 0 and self.stale:
                level = "warn" if level == "ok" else level
                issues.append(f"{h.stale_timeout:g} s'dir veri gelmiyor")
            if link.rtt_last is not None and h.rtt_warn_ms > 0 and link.rtt_last > h.rtt_warn_ms:
                level = "warn" if level == "ok" else level
                issues.append(f"TESTFR yanıtı yavaş ({link.rtt_last:.0f} ms)")
            if link.outstanding >= link.params.k:
                level = "warn" if level == "ok" else level
                issues.append("k penceresi dolu (onay bekleniyor)")
        recent = [k for ts, k in self._recent if now - ts < 60]
        if recent and level == "ok":
            level = "warn"
        if recent:
            names = {"neg": "olumsuz onay", "cmd_timeout": "komut zaman aşımı", "t1": "t1 zaman aşımı",
                     "seq": "sıra hatası"}
            for k in dict.fromkeys(recent):
                issues.append(f"Son 60 s: {recent.count(k)} {names.get(k, k)}")
        return {
            "level": level,
            "issues": issues,
            "uptime": (now - link.connected_at) if link else None,
            "started_for": (now - self.started_at) if self.started_at else None,
            "last_rx_age": (now - link.last_rx) if link and link.last_rx else None,
            "last_data_age": (now - link.last_rx_i) if link and link.last_rx_i else None,
            "rtt_last": link.rtt_last if link else None,
            "rtt_avg": (link.rtt_sum / link.rtt_count) if link and link.rtt_count else None,
            "rtt_max": link.rtt_max if link and link.rtt_count else None,
            "reconnect_in": max(0.0, self.next_reconnect - now) if self.next_reconnect else None,
            "reconnect_attempt": self.reconnect_attempt,
            "want": self._want,
            **self.counters,
        }

    # --- komut kaydı --------------------------------------------------------
    def _record(self, type_id: int | None, ioa: int | None, value: str, mode: str = "",
                label: str = "", ca: int | None = None, final: str | None = None) -> dict:
        self._cmd_seq += 1
        spec = TYPES.get(type_id) if type_id is not None else None
        rec = {
            "id": self._cmd_seq, "ts": time.time(), "label": label,
            "type_id": type_id, "type": type_name(type_id) if type_id is not None else "HAM",
            "desc": spec.desc if spec else "Ham çerçeve", "ca": ca, "ioa": ioa, "value": value,
            "mode": mode, "status": "sent", "status_text": STATUS_TEXT["sent"],
            "rtt_ms": None, "done_ts": None, "detail": "",
        }
        self.commands.append(rec)
        if final:
            self._update_rec(rec, final, emit=False)
        self.bus.emit("command", source=self.name, rec=rec)
        return rec

    def _update_rec(self, rec: dict, status: str, detail: str = "", emit: bool = True) -> None:
        now = time.time()
        if rec["rtt_ms"] is None and status not in ("sent", "timeout", "error"):
            rec["rtt_ms"] = round((now - rec["ts"]) * 1000, 1)
        rec["status"] = status
        rec["status_text"] = STATUS_TEXT.get(status, status)
        if detail:
            rec["detail"] = detail
        if status in FINAL:
            rec["done_ts"] = now
        if emit:
            self.bus.emit("command", source=self.name, rec=rec)

    def _find_rec(self, type_id: int, ioa: int | None) -> dict | None:
        for rec in reversed(self.commands):
            if rec["type_id"] == type_id and rec["status"] not in FINAL \
                    and (ioa is None or rec["ioa"] == ioa):
                return rec
        return None

    def clear_commands(self) -> None:
        self.commands.clear()
        self.bus.emit("commands_cleared", source=self.name)

    # --- gönderim ------------------------------------------------------------
    def send(self, asdu: ASDU) -> None:
        link = self._require_link()
        if not link.started:
            self.bus.log(self.name, "STARTDT aktif değil: ASDU kuyrukta bekliyor", "warn")
        link.enqueue(asdu)

    def _ca(self, ca: int | None) -> int:
        return self.config.ca if ca is None else ca

    def general_interrogation(self, ca: int | None = None, qoi: int = 20, label: str = "") -> None:
        ca = self._ca(ca)
        self.send(ASDU(100, COT.ACTIVATION, ca, [InformationObject(0, qoi)]))
        self._record(100, 0, value_text(100, InformationObject(0, qoi)), "act", label, ca)

    def counter_interrogation(self, ca: int | None = None, qcc: int = 5, label: str = "") -> None:
        ca = self._ca(ca)
        self.send(ASDU(101, COT.ACTIVATION, ca, [InformationObject(0, qcc)]))
        self._record(101, 0, value_text(101, InformationObject(0, qcc)), "act", label, ca)

    def clock_sync(self, ca: int | None = None, dt: datetime | None = None,
                   tz_offset: float | None = None, label: str = "") -> None:
        off = self.config.tz_offset if tz_offset is None else tz_offset
        if not -12 <= off <= 14:
            raise ValueError("GMT ofseti -12..+14 olmalı")
        t = CP56Time2a(dt or local_time(off))
        ca = self._ca(ca)
        self.send(ASDU(103, COT.ACTIVATION, ca, [InformationObject(0, time=t)]))
        self._record(103, 0, f"{t} ({tz_label(off)})", "act", label, ca)

    def read(self, ioa: int, ca: int | None = None, label: str = "") -> None:
        ca = self._ca(ca)
        self.send(ASDU(102, COT.REQUEST, ca, [InformationObject(ioa)]))
        self._record(102, ioa, "", "req", label, ca)

    def test_command(self, ca: int | None = None, tsc: int = 0x55AA, label: str = "") -> None:
        ca = self._ca(ca)
        self.send(ASDU(107, COT.ACTIVATION, ca, [InformationObject(0, tsc, time=CP56Time2a.now())]))
        self._record(107, 0, f"TSC=0x{tsc:04X}", "act", label, ca)

    async def command(self, type_id: int, ioa: int, value, mode: str = "direct",
                      qualifier: int = 0, ca: int | None = None, timeout: float | None = None,
                      label: str = "") -> str:
        """mode: direct | select | execute | sbo (select, onay bekle, execute) | deactivate"""
        spec = TYPES.get(type_id)
        if spec is None or spec.category != "command":
            raise ValueError(f"{type_id} bir komut tipi değil")
        if mode not in ("direct", "select", "execute", "sbo", "deactivate"):
            raise ValueError(f"Bilinmeyen komut modu: {mode}")
        v = coerce_value(type_id, value)
        ca = self._ca(ca)
        timeout = self.config.health.cmd_timeout if timeout is None else timeout

        def build(select: bool, cot: int = COT.ACTIVATION) -> ASDU:
            io = InformationObject(ioa, v, select=select, qualifier=qualifier,
                                   time=CP56Time2a.now() if spec.time else None)
            return ASDU(type_id, cot, ca, [io])

        vtext = value_text(type_id, InformationObject(ioa, v, qualifier=qualifier)).replace(" EXEC", "")
        if mode == "deactivate":
            self.send(build(False, COT.DEACTIVATION))
            self._record(type_id, ioa, vtext, mode, label, ca)
            return "deactivate gönderildi"
        if mode in ("direct", "execute"):
            self.send(build(False))
            self._record(type_id, ioa, vtext, mode, label, ca)
            return "execute gönderildi"
        if mode == "select":
            self.send(build(True))
            self._record(type_id, ioa, vtext, mode, label, ca)
            return "select gönderildi"

        key = (type_id, ioa)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._waiters[key] = fut
        try:
            self.send(build(True))
            rec = self._record(type_id, ioa, vtext, mode, label, ca)
            resp: ASDU = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            self.bus.log(self.name, f"SBO: IOA={ioa} select onayı {timeout}s içinde gelmedi", "error")
            return "select zaman aşımı"
        finally:
            self._waiters.pop(key, None)
        if resp.negative:
            self.bus.log(self.name, f"SBO: IOA={ioa} select reddedildi (COT={cot_name(resp.cot)})", "error")
            return "select reddedildi"
        self.send(build(False))
        rec["detail"] = "select onaylandı, execute gönderildi"
        self._update_rec(rec, "sent")
        rec["ts_exec"] = time.time()
        self.bus.log(self.name, f"SBO: IOA={ioa} select onaylandı, execute gönderildi")
        return "select onaylandı, execute gönderildi"

    # --- alım --------------------------------------------------------------
    def _on_asdu(self, asdu: ASDU) -> None:
        spec = asdu.spec
        if spec is None:
            return
        if asdu.negative:
            self.counters["negatives"] += 1
            self._recent.append((time.time(), "neg"))
        if spec.category == "monitor":
            self._update_points(asdu)
            if asdu.cot == COT.REQUEST:
                for io in asdu.objects:
                    rec = self._find_rec(102, io.ioa)
                    if rec:
                        self._update_rec(rec, "done", f"Yanıt: {value_text(asdu.type_id, io)}")
            return
        if spec.category == "command" and asdu.cot == COT.ACTIVATION_CON:
            for io in asdu.objects:
                fut = self._waiters.get((asdu.type_id, io.ioa))
                if fut and not fut.done() and io.select:
                    fut.set_result(asdu)
        self._match_command(asdu)
        if asdu.negative:
            self.bus.log(self.name, f"Olumsuz onay: {asdu.describe()}", "warn")
        elif asdu.type_id == 70:
            self.bus.log(self.name, f"Slave başlatma sonu bildirdi (COI={asdu.objects[0].value if asdu.objects else '?'})")
        elif asdu.type_id == 100 and asdu.cot == COT.ACTIVATION_TERM:
            self.bus.log(self.name, "Genel sorgu tamamlandı")

    def _match_command(self, asdu: ASDU) -> None:
        if asdu.cot not in (COT.ACTIVATION_CON, COT.DEACTIVATION_CON, COT.ACTIVATION_TERM) \
                and not (asdu.negative or asdu.cot in (COT.UNKNOWN_TYPE, COT.UNKNOWN_COT,
                                                       COT.UNKNOWN_CA, COT.UNKNOWN_IOA)):
            return
        io = asdu.objects[0] if asdu.objects else None
        is_cmd = asdu.spec is not None and asdu.spec.category == "command"
        rec = self._find_rec(asdu.type_id, io.ioa if (io and (is_cmd or asdu.type_id == 102)) else None)
        if rec is None:
            return
        if asdu.negative or asdu.cot >= COT.UNKNOWN_TYPE:
            what = "select" if io is not None and io.select else "komut"
            self._update_rec(rec, "rejected", f"Olumsuz {cot_name(asdu.cot)} ({what})")
        elif asdu.cot == COT.DEACTIVATION_CON:
            self._update_rec(rec, "done", "Deaktivasyon onaylandı")
        elif asdu.cot == COT.ACTIVATION_TERM:
            self._update_rec(rec, "done", rec.get("detail", ""))
        elif io is not None and io.select and is_cmd:
            # select modunda iş biter; SBO'da execute ayrıca onaylanacak
            self._update_rec(rec, "done" if rec["mode"] == "select" else "selected", "Select onaylandı")
        elif asdu.type_id in (103, 105, 107) or asdu.spec.category == "parameter":
            self._update_rec(rec, "done", "Onaylandı")  # bu tiplerde ACT_TERM gelmez
        else:
            # GI/CI ACT_CON sonrası ACT_TERM beklenir; tek seferlik komutlar için onay yeterli olabilir
            self._update_rec(rec, "confirmed")

    def _update_points(self, asdu: ASDU) -> None:
        now = time.time()
        changed = []
        for io in asdu.objects:
            key = f"{asdu.ca}:{io.ioa}"
            prev = self.points.get(key)
            p = {
                "key": key, "ca": asdu.ca, "ioa": io.ioa, "type_id": asdu.type_id,
                "type": type_name(asdu.type_id), "desc": TYPES[asdu.type_id].desc,
                "value": json_value(io.value),
                "text": value_text(asdu.type_id, io), "quality": io.quality,
                "quality_text": quality_text(asdu.type_id, io.quality),
                "cot": cot_name(asdu.cot), "time": str(io.time) if io.time else "",
                "updated": now, "first": prev["first"] if prev else now,
                "interval": (now - prev["updated"]) if prev else None,
                "count": (prev["count"] + 1) if prev else 1,
            }
            self.points[key] = p
            changed.append(p)
        self.bus.emit("master_points", source=self.name, points=changed)

    def clear_points(self) -> None:
        self.points.clear()
        self.bus.emit("master_points_cleared", source=self.name)
