"""Slave (sunucu / RTU simülatörü) rolü."""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Any

from .events import EventBus
from .link import Link, LinkParams
from .protocol import (ASDU, COT, TYPES, CP56Time2a, InformationObject, base_type,
                       coerce_value, cot_name, json_value, objects_per_asdu, quality_text,
                       type_name, value_text)

MAX_IOA = 0xFFFFFF
SIM_MODES = ("none", "random", "ramp", "toggle")
# İletim modu: noktanın değeri değişince / periyodik olarak ne zaman gönderileceği
TX_MODES = ("spontaneous", "cyclic", "background", "gi_only")
TX_COT = {"cyclic": COT.PERIODIC, "background": COT.BACKGROUND}
BROADCAST_CA = 0xFFFF
POINT_CONFIG_KEYS = ("name", "sim", "sim_period", "sim_min", "sim_max", "tx", "tx_period",
                     "deadband", "in_gi")


@dataclass
class SlavePoint:
    ioa: int
    type_id: int
    name: str = ""
    value: Any = 0
    quality: int = 0
    seq: int = 0
    transient: bool = False
    sim: str = "none"
    sim_period: float = 2.0
    sim_min: float = 0.0
    sim_max: float = 100.0
    tx: str = "spontaneous"
    tx_period: float = 10.0  # döngüsel / arka plan periyodu (s)
    deadband: float = 0.0  # spontan: son gönderilene göre bu kadar değişmezse gönderme
    in_gi: bool = True  # genel sorgu yanıtına dahil
    next_sim: float = field(default=0.0, repr=False)
    next_tx: float = field(default=0.0, repr=False)
    last_sent: Any = field(default=None, repr=False)
    tx_count: int = field(default=0, repr=False)

    def to_io(self, with_time: bool) -> InformationObject:
        return InformationObject(self.ioa, self.value, quality=self.quality, seq=self.seq,
                                 transient=self.transient,
                                 time=CP56Time2a.now() if with_time else None)

    def to_dict(self) -> dict:
        io = self.to_io(False)
        return {
            "ioa": self.ioa, "type_id": self.type_id, "type": type_name(self.type_id),
            "name": self.name, "value": json_value(self.value), "text": value_text(self.type_id, io),
            "quality": self.quality, "quality_text": quality_text(self.type_id, self.quality),
            "sim": self.sim, "sim_period": self.sim_period, "sim_min": self.sim_min,
            "sim_max": self.sim_max, "tx": self.tx, "tx_period": self.tx_period,
            "deadband": self.deadband, "in_gi": self.in_gi, "tx_count": self.tx_count,
        }


@dataclass
class ControlPoint:
    ioa: int
    type_id: int  # zamansız komut tipi (45..51); zaman etiketli varyant da kabul edilir
    name: str = ""
    feedback_ioa: int | None = None
    sbo_required: bool = False
    selected_until: float = field(default=0.0, repr=False)
    last_value: Any = None

    def to_dict(self) -> dict:
        return {
            "ioa": self.ioa, "type_id": self.type_id, "type": type_name(self.type_id),
            "name": self.name, "feedback_ioa": self.feedback_ioa,
            "sbo_required": self.sbo_required, "selected": self.selected_until > time.monotonic(),
            "last_value": json_value(self.last_value),
        }


@dataclass
class SlaveConfig:
    host: str = "0.0.0.0"
    port: int = 2404
    ca: int = 1
    params: LinkParams = field(default_factory=LinkParams)
    send_eoi: bool = True
    select_timeout: float = 10.0

    def to_dict(self) -> dict:
        return {"host": self.host, "port": self.port, "ca": self.ca, "params": self.params.to_dict(),
                "send_eoi": self.send_eoi, "select_timeout": self.select_timeout}


class Slave:
    def __init__(self, bus: EventBus, name: str = "slave", demo: bool = True) -> None:
        self.bus = bus
        self.name = name
        self.config = SlaveConfig()
        self.points: dict[int, SlavePoint] = {}
        self.controls: dict[int, ControlPoint] = {}
        self.links: list[Link] = []
        self._server: asyncio.base_events.Server | None = None
        self._tasks: set[asyncio.Task] = set()
        self._sim_task: asyncio.Task | None = None
        if demo:
            self.load_demo()

    # --- durum -------------------------------------------------------------
    @property
    def state(self) -> str:
        return "listening" if self._server is not None else "stopped"

    def info(self) -> dict:
        return {
            "state": self.state,
            "config": self.config.to_dict(),
            "connections": [l.info() for l in self.links if not l.closed],
            "points": [p.to_dict() for p in sorted(self.points.values(), key=lambda p: p.ioa)],
            "controls": [c.to_dict() for c in sorted(self.controls.values(), key=lambda c: c.ioa)],
        }

    def _emit_state(self, reason: str = "") -> None:
        self.bus.emit("state", source=self.name, state=self.state, reason=reason,
                      connections=len([l for l in self.links if not l.closed]))

    # --- sunucu ------------------------------------------------------------
    async def start(self, cfg: SlaveConfig) -> None:
        if self._server is not None:
            raise RuntimeError("Slave zaten çalışıyor")
        cfg.params.validate()
        self.config = cfg
        try:
            self._server = await asyncio.start_server(self._on_client, cfg.host, cfg.port)
        except OSError as e:
            self.bus.log(self.name, f"Dinleme başlatılamadı: {e}", "error")
            raise
        self._sim_task = asyncio.create_task(self._sim_loop())
        self.bus.log(self.name, f"{cfg.host}:{cfg.port} dinleniyor (CA={cfg.ca})")
        self._emit_state()

    async def stop(self) -> None:
        if self._server is None:
            return
        self._server.close()
        for link in list(self.links):
            link.close("Slave durduruldu")
        if self._sim_task:
            self._sim_task.cancel()
        await asyncio.gather(*self._tasks, *( [self._sim_task] if self._sim_task else []),
                             return_exceptions=True)
        await self._server.wait_closed()
        self._server = None
        self._sim_task = None
        self.bus.log(self.name, "Slave durduruldu")
        self._emit_state()

    @property
    def port(self) -> int | None:
        if self._server is None or not self._server.sockets:
            return None
        return self._server.sockets[0].getsockname()[1]

    async def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        link: Link

        def on_frame(d, raw, apdu, asdu, err):
            self.bus.frame(f"{self.name} {link.peer}", d, raw, apdu, asdu, err)

        def on_state(state: str, reason: str) -> None:
            self._on_link_state(link, state, reason)

        link = Link(reader, writer, self.config.params, on_frame=on_frame,
                    on_asdu=lambda asdu: self._handle(link, asdu), on_state=on_state)
        link.eoi_sent = False  # type: ignore[attr-defined]
        self.links.append(link)
        self.bus.log(self.name, f"Yeni bağlantı: {link.peer}")
        self._emit_state()
        task = asyncio.current_task()
        if task:
            self._tasks.add(task)
        try:
            await link.run()
        finally:
            if task:
                self._tasks.discard(task)
            if link in self.links:
                self.links.remove(link)
            self._emit_state()

    def _on_link_state(self, link: Link, state: str, reason: str) -> None:
        if state == "started":
            self.bus.log(self.name, f"{link.peer}: veri aktarımı başladı (STARTDT)")
            if self.config.send_eoi and not link.eoi_sent:  # type: ignore[attr-defined]
                link.eoi_sent = True  # type: ignore[attr-defined]
                link.enqueue(ASDU(70, COT.INITIALIZED, self.config.ca, [InformationObject(0, 0)]))
        elif state == "stopped":
            self.bus.log(self.name, f"{link.peer}: veri aktarımı durdu (STOPDT)")
        elif state == "closed":
            self.bus.log(self.name, f"{link.peer}: bağlantı kapandı — {reason}", "warn")

    def _broadcast(self, asdu: ASDU) -> None:
        for link in self.links:
            if not link.closed:
                link.enqueue(asdu)

    # --- gelen ASDU işleme ---------------------------------------------------
    def _handle(self, link: Link, asdu: ASDU) -> None:
        def reply(cot: int, negative: bool = False, objects: list | None = None) -> None:
            link.enqueue(ASDU(asdu.type_id, cot, asdu.ca,
                              asdu.objects if objects is None else objects,
                              sq=asdu.sq, negative=negative, test=asdu.test, oa=asdu.oa,
                              raw_payload=asdu.raw_payload, raw_vsq=asdu.raw_vsq))

        spec = asdu.spec
        if spec is None or spec.category == "monitor" or asdu.type_id == 70:
            self.bus.log(self.name, f"Desteklenmeyen tip {type_name(asdu.type_id)} -> COT 44", "warn")
            reply(COT.UNKNOWN_TYPE, True)
            return
        if asdu.ca != self.config.ca and not (asdu.ca == BROADCAST_CA and asdu.type_id in (100, 101, 103, 105)):
            self.bus.log(self.name, f"Bilinmeyen CA={asdu.ca} -> COT 46", "warn")
            reply(COT.UNKNOWN_CA, True)
            return

        t = asdu.type_id
        if t == 100:
            self._interrogation(asdu, reply, link)
        elif t == 101:
            self._counter_interrogation(asdu, reply, link)
        elif t == 102:
            self._read(asdu, reply, link)
        elif t in (103, 105, 107) or spec.category == "parameter":
            if asdu.cot != COT.ACTIVATION:
                reply(COT.UNKNOWN_COT, True)
                return
            if t == 103 and asdu.objects:
                self.bus.log(self.name, f"Saat senkronizasyonu alındı: {asdu.objects[0].time}")
            reply(COT.ACTIVATION_CON)
        elif spec.category == "command":
            self._command(asdu, reply)
        else:
            reply(COT.UNKNOWN_TYPE, True)

    def _interrogation(self, asdu: ASDU, reply, link: Link) -> None:
        if asdu.cot == COT.DEACTIVATION:
            reply(COT.DEACTIVATION_CON)
            return
        if asdu.cot != COT.ACTIVATION:
            reply(COT.UNKNOWN_COT, True)
            return
        qoi = asdu.objects[0].value if asdu.objects else 20
        if not 20 <= (qoi or 0) <= 36:
            reply(COT.ACTIVATION_CON, True)
            return
        reply(COT.ACTIVATION_CON)
        if qoi == 20:
            pts = [p for p in self.points.values() if base_type(p.type_id) != 15 and p.in_gi]
            for a in self._group(pts, COT.INTERROGATED_STATION, with_time=False):
                link.enqueue(a)
        reply(COT.ACTIVATION_TERM)

    def _counter_interrogation(self, asdu: ASDU, reply, link: Link) -> None:
        if asdu.cot != COT.ACTIVATION:
            reply(COT.UNKNOWN_COT, True)
            return
        qcc = asdu.objects[0].value if asdu.objects else 5
        rqt = (qcc or 0) & 0x3F
        if not 1 <= rqt <= 5:
            reply(COT.ACTIVATION_CON, True)
            return
        reply(COT.ACTIVATION_CON)
        cot = COT.REQUESTED_COUNTER if rqt == 5 else COT.REQUESTED_COUNTER + rqt
        pts = [p for p in self.points.values() if base_type(p.type_id) == 15]
        for a in self._group(pts, cot, with_time=True):
            link.enqueue(a)
        reply(COT.ACTIVATION_TERM)

    def _read(self, asdu: ASDU, reply, link: Link) -> None:
        if asdu.cot != COT.REQUEST:
            reply(COT.UNKNOWN_COT, True)
            return
        ioa = asdu.objects[0].ioa if asdu.objects else -1
        p = self.points.get(ioa)
        if p is None:
            reply(COT.UNKNOWN_IOA, True)
            return
        link.enqueue(ASDU(p.type_id, COT.REQUEST, self.config.ca, [p.to_io(TYPES[p.type_id].time)]))
        self._mark_sent(p)

    def _group(self, pts: list[SlavePoint], cot: int, with_time: bool) -> list[ASDU]:
        """Noktaları tipe göre gruplar ve 249 baytlık ASDU'lara böler.

        with_time=False ise zaman etiketli tipler zamansız karşılıklarıyla gönderilir (GI).
        """
        groups: dict[int, list[SlavePoint]] = {}
        for p in sorted(pts, key=lambda p: p.ioa):
            t = p.type_id if with_time else base_type(p.type_id)
            groups.setdefault(t, []).append(p)
        out = []
        for t, items in groups.items():
            has_time = TYPES[t].time
            n = objects_per_asdu(t)
            for i in range(0, len(items), n):
                out.append(ASDU(t, cot, self.config.ca, [p.to_io(has_time) for p in items[i:i + n]]))
            for p in items:
                self._mark_sent(p)
        return out

    @staticmethod
    def _mark_sent(p: SlavePoint) -> None:
        p.last_sent = p.value
        p.tx_count += 1

    def _command(self, asdu: ASDU, reply) -> None:
        if asdu.cot not in (COT.ACTIVATION, COT.DEACTIVATION):
            reply(COT.UNKNOWN_COT, True)
            return
        io = asdu.objects[0] if asdu.objects else None
        cp = self.controls.get(io.ioa) if io else None
        if cp is None or cp.type_id != base_type(asdu.type_id):
            self.bus.log(self.name, f"Komut için tanımsız IOA={io.ioa if io else '?'} -> COT 47", "warn")
            reply(COT.UNKNOWN_IOA, True)
            return
        now = time.monotonic()
        if asdu.cot == COT.DEACTIVATION:
            cp.selected_until = 0
            reply(COT.DEACTIVATION_CON)
            self._emit_controls()
            return
        if io.select:
            cp.selected_until = now + self.config.select_timeout
            reply(COT.ACTIVATION_CON)
            self.bus.log(self.name, f"IOA={cp.ioa} seçildi ({self.config.select_timeout}s)")
            self._emit_controls()
            return
        if cp.sbo_required and now > cp.selected_until:
            self.bus.log(self.name, f"IOA={cp.ioa}: SBO gerekli ama select yok -> olumsuz onay", "warn")
            reply(COT.ACTIVATION_CON, True)
            return
        cp.selected_until = 0
        reply(COT.ACTIVATION_CON)
        self._apply(cp, io)
        reply(COT.ACTIVATION_TERM)
        self._emit_controls()

    def _apply(self, cp: ControlPoint, io: InformationObject) -> None:
        cp.last_value = io.value
        self.bus.log(self.name, f"Komut uygulandı: IOA={cp.ioa} {value_text(cp.type_id, io)}")
        fb = self.points.get(cp.feedback_ioa) if cp.feedback_ioa is not None else None
        if fb is None:
            return
        ft = base_type(fb.type_id)
        v = io.value
        if cp.type_id == 45:
            new = (2 if v else 1) if ft == 3 else bool(v)
        elif cp.type_id == 46:
            new = (v == 2) if ft == 1 else v
        elif cp.type_id == 47:
            delta = 1 if v == 2 else -1 if v == 1 else 0
            new = max(-64, min(63, int(fb.value) + delta)) if ft == 5 else fb.value
        else:
            new = v
        try:
            self.set_point(fb.ioa, value=new, cot=COT.RETURN_REMOTE)
        except ValueError as e:
            self.bus.log(self.name, f"Geri bildirim IOA={fb.ioa} güncellenemedi: {e}", "error")

    def _emit_controls(self) -> None:
        self.bus.emit("slave_controls", source=self.name,
                      controls=[c.to_dict() for c in sorted(self.controls.values(), key=lambda c: c.ioa)])

    # --- nokta yönetimi ------------------------------------------------------
    def set_point(self, ioa: int, value: Any = None, quality: int | None = None,
                  cot: int = COT.SPONTANEOUS, send: bool = True, force: bool = False) -> SlavePoint:
        """Değeri/kaliteyi günceller. Gönderim noktanın iletim moduna göre yapılır:

        - spontaneous: değişimde COT 3 (ölü bant aşılırsa ya da kalite değiştiyse)
        - cyclic / background / gi_only: değişimde gönderilmez (periyodik döngü ya da GI taşır)
        - komut geri bildirimi (COT 11/12) ve force=True her zaman gönderilir
        """
        p = self.points.get(ioa)
        if p is None:
            raise ValueError(f"IOA={ioa} tanımlı değil")
        q_changed = False
        if value is not None:
            p.value = coerce_value(p.type_id, value)
        if quality is not None:
            q = int(quality) & 0xFF
            q_changed = q != p.quality
            p.quality = q
        if send and (force or cot in (COT.RETURN_REMOTE, COT.RETURN_LOCAL) or
                     (p.tx == "spontaneous" and (q_changed or self._exceeds_deadband(p)))):
            self._broadcast(ASDU(p.type_id, cot, self.config.ca, [p.to_io(TYPES[p.type_id].time)]))
            self._mark_sent(p)
        self.bus.emit("slave_points", source=self.name, points=[p.to_dict()])
        return p

    @staticmethod
    def _exceeds_deadband(p: SlavePoint) -> bool:
        if p.deadband <= 0 or p.last_sent is None:
            return True
        try:
            return abs(float(p.value) - float(p.last_sent)) >= p.deadband
        except (TypeError, ValueError):
            return p.value != p.last_sent

    def send_point(self, ioa: int, cot: int = COT.SPONTANEOUS) -> SlavePoint:
        """Noktayı iletim modundan bağımsız olarak hemen gönderir."""
        if cot not in (COT.PERIODIC, COT.BACKGROUND, COT.SPONTANEOUS, COT.RETURN_REMOTE, COT.RETURN_LOCAL):
            raise ValueError("Elle gönderimde COT 1, 2, 3, 11 ya da 12 olmalı")
        return self.set_point(ioa, cot=cot, force=True)

    def _check_ioa(self, ioa: int) -> None:
        if not 0 <= ioa <= MAX_IOA:
            raise ValueError("IOA 0..16777215 olmalı")
        if ioa in self.points or ioa in self.controls:
            raise ValueError(f"IOA={ioa} zaten kullanılıyor")

    def add_point(self, ioa: int, type_id: int, name: str = "", value: Any = 0,
                  sim: str = "none", sim_period: float = 2.0, sim_min: float = 0.0,
                  sim_max: float = 100.0, tx: str = "spontaneous", tx_period: float = 10.0,
                  deadband: float = 0.0, in_gi: bool = True) -> SlavePoint:
        self._check_ioa(ioa)
        spec = TYPES.get(type_id)
        if spec is None or spec.category != "monitor":
            raise ValueError(f"{type_id} bir izleme tipi değil")
        if sim not in SIM_MODES:
            raise ValueError(f"Simülasyon modu {SIM_MODES} içinden olmalı")
        if sim_period <= 0:
            raise ValueError("Simülasyon periyodu pozitif olmalı")
        self._check_tx(tx, tx_period, deadband)
        p = SlavePoint(ioa, type_id, name, coerce_value(type_id, value), sim=sim,
                       sim_period=sim_period, sim_min=sim_min, sim_max=sim_max,
                       tx=tx, tx_period=tx_period, deadband=deadband, in_gi=in_gi)
        self.points[ioa] = p
        self.bus.emit("slave_points_reset", source=self.name)
        return p

    def update_point_config(self, ioa: int, **kw: Any) -> SlavePoint:
        p = self.points.get(ioa)
        if p is None:
            raise ValueError(f"IOA={ioa} tanımlı değil")
        if "sim" in kw and kw["sim"] not in SIM_MODES:
            raise ValueError(f"Simülasyon modu {SIM_MODES} içinden olmalı")
        if kw.get("sim_period") is not None and kw["sim_period"] <= 0:
            raise ValueError("Simülasyon periyodu pozitif olmalı")
        self._check_tx(kw.get("tx", p.tx), kw.get("tx_period", p.tx_period) or p.tx_period,
                       kw.get("deadband", p.deadband) or 0)
        for k in POINT_CONFIG_KEYS:
            if kw.get(k) is not None:
                setattr(p, k, kw[k])
        p.next_sim = 0
        p.next_tx = 0
        self.bus.emit("slave_points", source=self.name, points=[p.to_dict()])
        return p

    @staticmethod
    def _check_tx(tx: str, tx_period: float, deadband: float) -> None:
        if tx not in TX_MODES:
            raise ValueError(f"İletim modu {TX_MODES} içinden olmalı")
        if tx_period < 0.5:
            raise ValueError("İletim periyodu en az 0.5 s olmalı")
        if deadband < 0:
            raise ValueError("Ölü bant negatif olamaz")

    def remove_point(self, ioa: int) -> None:
        if self.points.pop(ioa, None) is None:
            raise ValueError(f"IOA={ioa} tanımlı değil")
        self.bus.emit("slave_points_reset", source=self.name)

    def add_control(self, ioa: int, type_id: int, name: str = "", feedback_ioa: int | None = None,
                    sbo_required: bool = False) -> ControlPoint:
        self._check_ioa(ioa)
        t = base_type(type_id)
        if t not in (45, 46, 47, 48, 49, 50, 51):
            raise ValueError(f"{type_id} bir komut tipi değil")
        if feedback_ioa is not None and feedback_ioa not in self.points:
            raise ValueError(f"Geri bildirim IOA={feedback_ioa} tanımlı değil")
        c = ControlPoint(ioa, t, name, feedback_ioa, sbo_required)
        self.controls[ioa] = c
        self._emit_controls()
        return c

    def remove_control(self, ioa: int) -> None:
        if self.controls.pop(ioa, None) is None:
            raise ValueError(f"IOA={ioa} tanımlı değil")
        self._emit_controls()

    def export_config(self) -> dict:
        return {
            "server": self.config.to_dict(),
            "points": [{"ioa": p.ioa, "type_id": p.type_id, "name": p.name, "value": json_value(p.value),
                        "sim": p.sim, "sim_period": p.sim_period, "sim_min": p.sim_min,
                        "sim_max": p.sim_max, "tx": p.tx, "tx_period": p.tx_period,
                        "deadband": p.deadband, "in_gi": p.in_gi}
                       for p in sorted(self.points.values(), key=lambda p: p.ioa)],
            "controls": [{"ioa": c.ioa, "type_id": c.type_id, "name": c.name,
                          "feedback_ioa": c.feedback_ioa, "sbo_required": c.sbo_required}
                         for c in sorted(self.controls.values(), key=lambda c: c.ioa)],
        }

    def import_config(self, data: dict) -> None:
        """Nokta ve kontrol listesini yükler; hata olursa eski liste korunur."""
        old_p, old_c = self.points, self.controls
        self.points, self.controls = {}, {}
        try:
            for d in data.get("points", []):
                self.add_point(**d)
            for d in data.get("controls", []):
                self.add_control(**d)
        except (TypeError, ValueError) as e:
            self.points, self.controls = old_p, old_c
            raise ValueError(f"Slave yapılandırması yüklenemedi: {e}") from e
        self.bus.emit("slave_points_reset", source=self.name)
        self._emit_controls()

    def load_demo(self) -> None:
        self.points.clear()
        self.controls.clear()
        for args, kw in [
            ((100, 30, "Kesici durumu", False), {}),
            ((101, 31, "Ayırıcı konumu", 1), {}),
            ((102, 1, "Koruma trip", False), {}),
            ((200, 13, "Gerilim (kV)", 34.5, "random", 2.0, 33.5, 35.5), {"deadband": 0.5}),
            ((201, 13, "Akım (A)", 120.0, "random", 1.0, 80, 160), {"tx": "cyclic", "tx_period": 5.0}),
            ((202, 11, "Aktif güç (kW)", 2500, "ramp", 3.0, 0, 5000), {"tx": "cyclic", "tx_period": 10.0}),
            ((203, 9, "Güç faktörü", 0.95), {"tx": "background", "tx_period": 30.0}),
            ((204, 13, "Gerilim setpoint geri bildirimi", 34.5), {}),
            ((300, 5, "Trafo kademe", 5), {}),
            ((400, 15, "Enerji sayacı (kWh)", 0, "ramp", 5.0, 0, 2000), {"tx": "gi_only"}),
        ]:
            self.add_point(*args, **kw)
        self.add_control(1000, 45, "Trip reset", 102)
        self.add_control(1001, 46, "Kesici aç/kapa (SBO)", 100, sbo_required=True)
        self.add_control(1002, 46, "Ayırıcı aç/kapa", 101)
        self.add_control(1003, 47, "Kademe yukarı/aşağı", 300)
        self.add_control(1004, 50, "Gerilim setpoint", 204)

    # --- simülasyon ----------------------------------------------------------
    async def _sim_loop(self) -> None:
        while True:
            await asyncio.sleep(0.1)
            now = time.monotonic()
            for p in list(self.points.values()):
                if p.sim == "none" or now < p.next_sim:
                    continue
                p.next_sim = now + p.sim_period
                try:
                    self.set_point(p.ioa, value=self._sim_value(p))
                except ValueError:
                    p.sim = "none"
                    self.bus.log(self.name, f"IOA={p.ioa}: simülasyon değeri geçersiz, durduruldu", "warn")
            self._periodic_tx(now)

    def _periodic_tx(self, now: float) -> None:
        """Döngüsel (COT 1) ve arka plan (COT 2) noktalarını periyodu gelince gönderir."""
        due: dict[str, list[SlavePoint]] = {}
        for p in self.points.values():
            if p.tx not in TX_COT:
                continue
            if p.next_tx == 0:
                p.next_tx = now + p.tx_period
                continue
            if now >= p.next_tx:
                p.next_tx = now + p.tx_period
                due.setdefault(p.tx, []).append(p)
        if not due or not any(l.started for l in self.links if not l.closed):
            return
        for mode, pts in due.items():
            for a in self._group(pts, TX_COT[mode], with_time=False):
                self._broadcast(a)

    @staticmethod
    def _sim_value(p: SlavePoint) -> Any:
        t = base_type(p.type_id)
        lo, hi = min(p.sim_min, p.sim_max), max(p.sim_min, p.sim_max)
        if t == 9 or t == 21:
            lo, hi = max(lo, -1.0), min(hi, 0.99996)
        if t == 1:
            return (not p.value) if p.sim != "random" else random.random() < 0.5
        if t == 3:
            return (2 if p.value != 2 else 1) if p.sim != "random" else random.choice((1, 2))
        if p.sim == "toggle":
            return hi if p.value != hi else lo
        if p.sim == "random":
            v = random.uniform(lo, hi)
        else:  # ramp
            step = (hi - lo) / 20 or 1
            v = p.value + step
            if v > hi:
                v = lo
        if t in (5, 7, 11, 15):
            v = int(round(v))
        if t == 5:
            v = max(-64, min(63, v))
        if t == 11:
            v = max(-32768, min(32767, v))
        return v
