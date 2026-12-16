"""FastAPI web sunucusu: REST komutları + WebSocket canlı olay akışı."""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..events import EventBus
from ..link import LinkParams
from .. import __version__, net
from ..master import HealthConfig, Master, MasterConfig
from ..protocol import TYPES, cot_name
from ..protocol.dissect import dissect, parse_hex
from ..slave import POINT_CONFIG_KEYS, SIM_MODES, TX_MODES, Slave, SlaveConfig
from ..store import KEYS as STORE_KEYS
from ..store import Store

STATIC = Path(__file__).parent / "static"


def default_data_dir() -> Path:
    """Ayarların saklandığı klasör.

    Kaynak koddan çalışırken proje içindeki data/, kurulu (exe) sürümde
    %APPDATA%\\104 Tester\\data. TESTER104_DATA ortam değişkeni ikisini de ezer.
    """
    env = os.environ.get("TESTER104_DATA")
    if env:
        return Path(env)
    if getattr(sys, "frozen", False):
        base = os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "104 Tester" / "data"
    return Path(__file__).resolve().parents[2] / "data"


DATA_DIR = default_data_dir()


class Params(BaseModel):
    k: int = 12
    w: int = 8
    t0: float = 30
    t1: float = 15
    t2: float = 10
    t3: float = 20

    def build(self) -> LinkParams:
        p = LinkParams(**self.model_dump())
        p.validate()
        return p


class Health(BaseModel):
    auto_reconnect: bool = True
    reconnect_interval: float = 5.0
    reconnect_max: int = 0
    gi_interval: float = 0.0
    ci_interval: float = 0.0
    clock_interval: float = 0.0
    testfr_interval: float = 0.0
    stale_timeout: float = 60.0
    rtt_warn_ms: float = 500.0
    cmd_timeout: float = 10.0

    def build(self) -> HealthConfig:
        h = HealthConfig(**self.model_dump())
        h.validate()
        return h


class MasterConnectReq(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(2404, ge=1, le=65535)
    ca: int = Field(1, ge=0, le=65535)
    params: Params = Params()
    auto_startdt: bool = True
    auto_gi: bool = False
    tz_offset: float = Field(3.0, ge=-12, le=14)
    health: Health = Health()


class OptionsReq(BaseModel):
    health: Health | None = None
    tz_offset: float | None = Field(None, ge=-12, le=14)
    auto_gi: bool | None = None


class DecodeReq(BaseModel):
    hex: str = Field(..., max_length=2000)


class NetReq(BaseModel):
    host: str
    port: int | None = Field(None, ge=1, le=65535)
    count: int = Field(4, ge=1, le=20)
    timeout: float = Field(3.0, gt=0, le=30)


class CaReq(BaseModel):
    ca: int | None = Field(None, ge=0, le=65535)
    qualifier: int | None = Field(None, ge=0, le=255)
    tz_offset: float | None = Field(None, ge=-12, le=14)
    label: str = ""


class ReadReq(BaseModel):
    ioa: int = Field(ge=0, le=0xFFFFFF)
    ca: int | None = Field(None, ge=0, le=65535)
    label: str = ""


class CommandReq(BaseModel):
    type_id: int
    ioa: int = Field(ge=0, le=0xFFFFFF)
    value: Any
    mode: str = "direct"
    qualifier: int = Field(0, ge=0, le=127)
    ca: int | None = Field(None, ge=0, le=65535)
    label: str = ""


class RawReq(BaseModel):
    hex: str


class SlaveStartReq(BaseModel):
    host: str = "0.0.0.0"
    port: int = Field(2404, ge=0, le=65535)
    ca: int = Field(1, ge=0, le=65535)
    params: Params = Params()
    send_eoi: bool = True
    select_timeout: float = Field(10, gt=0)


class PointReq(BaseModel):
    ioa: int = Field(ge=0, le=0xFFFFFF)
    type_id: int
    name: str = ""
    value: Any = 0
    sim: str = "none"
    sim_period: float = 2.0
    sim_min: float = 0.0
    sim_max: float = 100.0
    tx: str = "spontaneous"
    tx_period: float = 10.0
    deadband: float = 0.0
    in_gi: bool = True


class PointUpdateReq(BaseModel):
    value: Any = None
    quality: int | None = Field(None, ge=0, le=255)
    name: str | None = None
    sim: str | None = None
    sim_period: float | None = None
    sim_min: float | None = None
    sim_max: float | None = None
    tx: str | None = None
    tx_period: float | None = None
    deadband: float | None = None
    in_gi: bool | None = None
    send: bool = True


class SendReq(BaseModel):
    cot: int = 3


class ControlReq(BaseModel):
    ioa: int = Field(ge=0, le=0xFFFFFF)
    type_id: int
    name: str = ""
    feedback_ioa: int | None = None
    sbo_required: bool = False


def parse_hex(text: str) -> bytes:
    cleaned = "".join(ch for ch in text if ch not in " \t\r\n,:-").replace("0x", "").replace("0X", "")
    try:
        data = bytes.fromhex(cleaned)
    except ValueError as e:
        raise ValueError(f"Geçersiz hex: {e}") from e
    if not data:
        raise ValueError("Boş veri")
    return data


def create_app(data_dir: Path | None = None) -> FastAPI:
    bus = EventBus()
    master = Master(bus)
    slave = Slave(bus)
    store = Store(data_dir or DATA_DIR)
    saved_slave = store.get("slave")
    if saved_slave:
        try:
            slave.import_config(saved_slave)
        except ValueError as e:
            bus.log("slave", str(e), "error")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await master.disconnect()
        await slave.stop()

    app = FastAPI(title="104 Tester", lifespan=lifespan)
    app.state.bus, app.state.master, app.state.slave = bus, master, slave
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    async def run(coro_or_fn, *a, **kw):
        """Hataları 400 olarak döndürür."""
        try:
            r = coro_or_fn(*a, **kw)
            if asyncio.iscoroutine(r):
                r = await r
            return r
        except (ValueError, RuntimeError, ConnectionError, OSError) as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    # --- meta ---------------------------------------------------------------
    @app.get("/api/meta")
    async def meta():
        return {
            "types": [{"id": s.type_id, "name": s.name, "desc": s.desc, "category": s.category,
                       "time": s.time} for s in TYPES.values()],
            "cots": {c: cot_name(c) for c in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 20, 37, 44, 45, 46, 47]},
            "sim_modes": SIM_MODES,
            "tx_modes": TX_MODES,
            "version": __version__,
        }

    @app.get("/api/state")
    async def state():
        return {"master": master.info(), "slave": slave.info()}

    # --- depo -------------------------------------------------------------
    @app.get("/api/store/{key}")
    async def store_get(key: str):
        if key not in STORE_KEYS:
            raise HTTPException(404, "Bilinmeyen anahtar")
        return {"key": key, "value": store.get(key)}

    @app.put("/api/store/{key}")
    async def store_put(key: str, body: dict):
        if key not in STORE_KEYS or key == "slave":
            raise HTTPException(404, "Bilinmeyen anahtar")
        await run(store.put, key, body.get("value"))
        return {"ok": True}

    # --- çerçeve çözücü (rehber) -------------------------------------------
    @app.post("/api/decode")
    async def decode(req: DecodeReq):
        try:
            raw = parse_hex(req.hex)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return dissect(raw)

    # --- ağ testleri ----------------------------------------------------------
    @app.post("/api/net/ping")
    async def net_ping(req: NetReq):
        return await run(net.ping, req.host, req.count)

    @app.post("/api/net/port")
    async def net_port(req: NetReq):
        if req.port is None:
            raise HTTPException(400, "Port gerekli")
        return await run(net.port_check, req.host, req.port, req.timeout)

    @app.post("/api/log/clear")
    async def clear_log():
        bus.clear()
        bus.emit("log_cleared", source="ui")
        return {"ok": True}

    # --- master -------------------------------------------------------------
    @app.post("/api/master/connect")
    async def master_connect(req: MasterConnectReq):
        cfg = MasterConfig(req.host.strip(), req.port, req.ca, await run(req.params.build),
                           req.auto_startdt, req.auto_gi, req.tz_offset, await run(req.health.build))
        await run(master.connect, cfg)
        return master.info()

    @app.post("/api/master/options")
    async def master_options(req: OptionsReq):
        health = await run(req.health.build) if req.health else None
        await run(master.set_options, health, req.tz_offset, req.auto_gi)
        return master.info()

    @app.post("/api/master/disconnect")
    async def master_disconnect():
        await master.disconnect()
        return master.info()

    @app.post("/api/master/read")
    async def master_read(req: ReadReq):
        await run(master.read, req.ioa, req.ca, req.label)
        return {"ok": True}

    @app.post("/api/master/command")
    async def master_command(req: CommandReq):
        result = await run(master.command, req.type_id, req.ioa, req.value, req.mode, req.qualifier,
                           req.ca, label=req.label)
        return {"ok": True, "result": result}

    @app.post("/api/master/raw")
    async def master_raw(req: RawReq):
        data = await run(parse_hex, req.hex)
        await run(master.send_raw, data)
        return {"ok": True, "bytes": len(data)}

    @app.get("/api/master/points")
    async def master_points():
        return sorted(master.points.values(), key=lambda p: (p["ca"], p["ioa"]))

    @app.get("/api/master/commands")
    async def master_commands():
        return list(master.commands)

    # Genel işlem rotası en sonda: yukarıdaki özel rotaları gölgelememeli.
    @app.post("/api/master/{action}")
    async def master_action(action: str, req: CaReq | None = None):
        req = req or CaReq()
        q = req.qualifier
        actions = {
            "startdt": lambda: master.startdt(),
            "stopdt": lambda: master.stopdt(),
            "testfr": lambda: master.testfr(),
            "gi": lambda: master.general_interrogation(req.ca, 20 if q is None else q, req.label),
            "ci": lambda: master.counter_interrogation(req.ca, 5 if q is None else q, req.label),
            "clock": lambda: master.clock_sync(req.ca, tz_offset=req.tz_offset, label=req.label),
            "test": lambda: master.test_command(req.ca, label=req.label),
            "clear_points": lambda: master.clear_points(),
            "clear_commands": lambda: master.clear_commands(),
        }
        if action not in actions:
            raise HTTPException(404, f"Bilinmeyen işlem: {action}")
        await run(actions[action])
        return {"ok": True}

    # --- slave --------------------------------------------------------------
    @app.post("/api/slave/start")
    async def slave_start(req: SlaveStartReq):
        cfg = SlaveConfig(req.host, req.port, req.ca, await run(req.params.build),
                          req.send_eoi, req.select_timeout)
        await run(slave.start, cfg)
        return slave.info()

    @app.post("/api/slave/stop")
    async def slave_stop():
        await slave.stop()
        return slave.info()

    @app.post("/api/slave/points")
    async def slave_add_point(req: PointReq):
        await run(slave.add_point, **req.model_dump())
        return slave.info()

    @app.patch("/api/slave/points/{ioa}")
    async def slave_update_point(ioa: int, req: PointUpdateReq):
        cfg = {k: v for k, v in req.model_dump().items() if k in POINT_CONFIG_KEYS and v is not None}
        if cfg:
            await run(slave.update_point_config, ioa, **cfg)
        if req.value is not None or req.quality is not None:
            await run(slave.set_point, ioa, req.value, req.quality, send=req.send)
        return {"ok": True}

    @app.post("/api/slave/points/{ioa}/send")
    async def slave_send_point(ioa: int, req: SendReq | None = None):
        await run(slave.send_point, ioa, (req or SendReq()).cot)
        return {"ok": True}

    @app.delete("/api/slave/points/{ioa}")
    async def slave_delete_point(ioa: int):
        await run(slave.remove_point, ioa)
        return slave.info()

    @app.post("/api/slave/controls")
    async def slave_add_control(req: ControlReq):
        await run(slave.add_control, **req.model_dump())
        return slave.info()

    @app.delete("/api/slave/controls/{ioa}")
    async def slave_delete_control(ioa: int):
        await run(slave.remove_control, ioa)
        return slave.info()

    @app.post("/api/slave/demo")
    async def slave_demo():
        await run(slave.load_demo)
        return slave.info()

    @app.post("/api/slave/save")
    async def slave_save():
        await run(store.put, "slave", slave.export_config())
        bus.log("slave", "Slave nokta listesi kaydedildi")
        return {"ok": True}

    # --- canlı olaylar --------------------------------------------------------
    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        q = bus.subscribe()
        try:
            await sock.send_json({"kind": "history", "events": list(bus.history)})
            while True:
                ev = await q.get()
                batch = [ev]
                while not q.empty() and len(batch) < 200:
                    batch.append(q.get_nowait())
                await sock.send_json({"kind": "batch", "events": batch})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            bus.unsubscribe(q)

    return app


app = create_app()
