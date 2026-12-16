"""Master <-> Slave uçtan uca testleri (127.0.0.1, rastgele port)."""
import asyncio

import pytest

from tester104.events import EventBus
from tester104.link import LinkParams
from tester104.master import Master, MasterConfig
from tester104.protocol import ASDU, COT, InformationObject, UFunc, i_frame
from tester104.slave import Slave, SlaveConfig


async def wait_for(cond, timeout=3.0):
    end = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > end:
            raise AssertionError("Koşul zaman aşımına uğradı")
        await asyncio.sleep(0.02)


def frames(bus, source_prefix, direction=None):
    return [e for e in bus.history if e["kind"] == "frame" and e["source"].startswith(source_prefix)
            and (direction is None or e["dir"] == direction)]


@pytest.fixture
async def pair():
    bus = EventBus()
    slave = Slave(bus)
    await slave.start(SlaveConfig(host="127.0.0.1", port=0))
    master = Master(bus)
    yield bus, master, slave
    await master.disconnect()
    await slave.stop()


async def connect(master, slave, **params):
    await master.connect(MasterConfig(port=slave.port, params=LinkParams(**params)))
    await wait_for(lambda: master.state == "started")


async def test_startdt_and_end_of_init(pair):
    bus, master, slave = pair
    await connect(master, slave)
    await wait_for(lambda: any("M_EI_NA_1" in e["asdu"] for e in frames(bus, "master", "rx")))


async def test_general_interrogation_returns_all_points(pair):
    bus, master, slave = pair
    for p in slave.points.values():
        p.sim = "none"
    await connect(master, slave)
    master.general_interrogation()
    await wait_for(lambda: any("C_IC_NA_1" in e["asdu"] and "actterm" in e["asdu"]
                               for e in frames(bus, "master", "rx")))
    gi_ioas = {p.ioa for p in slave.points.values() if p.type_id not in (15, 37)}
    assert {p["ioa"] for p in master.points.values()} == gi_ioas
    # zaman etiketli kesici noktası GI'de zamansız tiple gelir
    assert master.points["1:100"]["type"] == "M_SP_NA_1"
    assert all(p["cot"] == "inrogen" for p in master.points.values())


async def test_counter_interrogation(pair):
    bus, master, slave = pair
    await connect(master, slave)
    master.counter_interrogation()
    await wait_for(lambda: "1:400" in master.points)
    assert master.points["1:400"]["cot"] == "reqcogen"


async def test_sbo_command_updates_feedback(pair):
    bus, master, slave = pair
    await connect(master, slave)
    result = await master.command(46, 1001, 2, mode="sbo")
    assert "execute" in result
    await wait_for(lambda: slave.points[100].value is True)
    await wait_for(lambda: master.points.get("1:100", {}).get("cot") == "retrem")


async def test_execute_without_select_is_rejected_when_sbo_required(pair):
    bus, master, slave = pair
    await connect(master, slave)
    await master.command(46, 1001, 2, mode="execute")
    await wait_for(lambda: any(e["negative"] and "actcon" in e["asdu"] for e in frames(bus, "master", "rx")))
    assert slave.points[100].value is False


async def test_unknown_ioa_and_ca(pair):
    bus, master, slave = pair
    await connect(master, slave)
    await master.command(45, 9999, 1)
    master.general_interrogation(ca=55)
    await wait_for(lambda: any("unk-ioa" in e["asdu"] for e in frames(bus, "master", "rx")))
    await wait_for(lambda: any("unk-ca" in e["asdu"] for e in frames(bus, "master", "rx")))


async def test_spontaneous_change_reaches_master(pair):
    bus, master, slave = pair
    await connect(master, slave)
    slave.set_point(204, value=99.5, quality=0x80)
    await wait_for(lambda: master.points.get("1:204", {}).get("value") == 99.5)
    p = master.points["1:204"]
    assert p["cot"] == "spont" and p["quality_text"] == "IV"


async def test_k_window_limits_outstanding_frames(pair):
    bus, master, slave = pair
    await connect(master, slave, k=3, w=2)
    link = master.link
    # Master tarafı GI sonrası slave'den çok çerçeve alır; slave'in k=3 penceresi aşılmamalı
    for p in slave.points.values():
        p.sim = "none"
    for i in range(20):
        slave.set_point(204, value=float(i))
    await wait_for(lambda: all(l.queued == 0 for l in slave.links))
    assert all(l.outstanding <= 3 for l in slave.links)
    assert link.vr >= 20


async def test_t3_sends_testfr(pair):
    bus, master, slave = pair
    await connect(master, slave, t1=2.0, t2=1.0, t3=0.3)
    await wait_for(lambda: any("TESTFR act" in e["apci"] for e in frames(bus, "master", "tx")))
    await wait_for(lambda: any("TESTFR con" in e["apci"] for e in frames(bus, "master", "rx")))
    assert master.state == "started"


async def test_t2_sends_s_frame(pair):
    bus, master, slave = pair
    await connect(master, slave, k=12, w=8, t1=3.0, t2=0.3, t3=20)
    slave.set_point(203, value=0.25)
    await wait_for(lambda: any(e["frame"] == "S" for e in frames(bus, "master", "tx")))


async def test_wrong_sequence_number_closes_connection(pair):
    bus, master, slave = pair
    await connect(master, slave)
    bad = ASDU(100, COT.ACTIVATION, 1, [InformationObject(0, 20)]).encode()
    await master.send_raw(i_frame(77, 0, bad))  # slave N(S)=0 bekliyor
    await wait_for(lambda: master.state == "disconnected")
    assert any("Sıra hatası" in e.get("msg", "") for e in bus.history if e["kind"] == "log")


async def test_t1_timeout_when_peer_silent():
    """Cevap vermeyen bir sunucuya STARTDT: t1 sonunda bağlantı kapanmalı."""
    async def silent(reader, writer):
        await reader.read(100)
        await asyncio.sleep(5)

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    bus = EventBus()
    master = Master(bus)
    try:
        await master.connect(MasterConfig(port=port, params=LinkParams(t1=0.4, t2=0.2, t3=5)))
        await wait_for(lambda: master.state == "disconnected", timeout=3)
        assert "t1" in master.last_reason
    finally:
        await master.disconnect()
        server.close()


async def test_stopdt_blocks_data_until_restart(pair):
    bus, master, slave = pair
    await connect(master, slave)
    await master.link.send_u(UFunc.STOPDT_ACT, wait=True)
    assert master.state == "connected"
    for p in slave.points.values():
        p.sim = "none"
    slave.set_point(204, value=-0.5)
    await asyncio.sleep(0.3)
    assert master.points.get("1:204", {}).get("value") != -0.5
    await master.startdt()
    await wait_for(lambda: master.points.get("1:204", {}).get("value") == -0.5)


# --- Revizyon 1: iletim modları, komut kaydı, sağlık ---------------------------

async def test_tx_modes_control_transmission(pair):
    bus, master, slave = pair
    for p in slave.points.values():
        p.sim = "none"
    slave.update_point_config(203, tx="gi_only")
    slave.update_point_config(204, tx="spontaneous", deadband=1.0)
    await connect(master, slave)
    slave.set_point(203, value=0.25)  # sadece GI: gönderilmez
    slave.set_point(204, value=34.5)  # ilk gönderim
    await wait_for(lambda: "1:204" in master.points)
    slave.set_point(204, value=35.0)  # ölü bant altında: gönderilmez
    await asyncio.sleep(0.3)
    assert "1:203" not in master.points
    assert master.points["1:204"]["value"] == 34.5
    slave.set_point(204, value=36.0)  # ölü bandı aştı
    await wait_for(lambda: master.points["1:204"]["value"] == 36.0)
    slave.send_point(203)  # elle gönderim modu yok sayar
    await wait_for(lambda: master.points.get("1:203", {}).get("value") == 0.25)


async def test_cyclic_points_use_periodic_cot(pair):
    bus, master, slave = pair
    for p in slave.points.values():
        p.sim = "none"
    slave.update_point_config(202, tx="cyclic", tx_period=0.5)
    await connect(master, slave)
    await wait_for(lambda: master.points.get("1:202", {}).get("count", 0) >= 2)
    assert master.points["1:202"]["cot"] == "per/cyc"
    assert master.points["1:202"]["type"] == "M_ME_NB_1"


async def test_gi_excludes_points_not_in_gi(pair):
    bus, master, slave = pair
    slave.update_point_config(300, in_gi=False)
    await connect(master, slave)
    master.general_interrogation()
    await wait_for(lambda: any(r["type_id"] == 100 and r["status"] == "done" for r in master.commands))
    assert "1:300" not in master.points and "1:100" in master.points


async def test_command_log_tracks_confirmations(pair):
    bus, master, slave = pair
    await connect(master, slave)
    await master.command(46, 1001, 2, "sbo", label="Kesici kapat")
    await master.command(45, 9999, 1, "direct")
    await wait_for(lambda: all(r["status"] in ("done", "rejected") for r in master.commands))
    by_ioa = {r["ioa"]: r for r in master.commands}
    assert by_ioa[1001]["status"] == "done" and by_ioa[1001]["label"] == "Kesici kapat"
    assert by_ioa[1001]["rtt_ms"] is not None
    assert by_ioa[9999]["status"] == "rejected"
    assert master.health()["negatives"] >= 1


async def test_command_timeout_marks_record(pair):
    bus, master, slave = pair
    await connect(master, slave)
    master.config.health.cmd_timeout = 0.3
    slave._handle = lambda link, asdu: None  # slave hiç yanıt vermez
    master.read(100)
    await wait_for(lambda: master.commands[-1]["status"] == "timeout")


async def test_clock_sync_uses_gmt_offset(pair):
    from datetime import datetime, timedelta, timezone
    bus, master, slave = pair
    await connect(master, slave)
    got = []
    orig = slave._handle
    slave._handle = lambda link, asdu: (got.append(asdu), orig(link, asdu))
    master.clock_sync(tz_offset=-5)
    await wait_for(lambda: any(a.type_id == 103 for a in got))
    t = next(a for a in got if a.type_id == 103).objects[0].time.dt
    expect = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=5)
    assert abs((t - expect).total_seconds()) < 5
    assert "GMT-5" in master.commands[-1]["value"]


async def test_testfr_rtt_and_health(pair):
    bus, master, slave = pair
    await connect(master, slave)
    await master.link.send_u(UFunc.TESTFR_ACT, wait=True)
    h = master.health()
    assert h["level"] == "ok" and h["rtt_last"] is not None and h["rtt_last"] < 1000


async def test_auto_reconnect_after_slave_restart(pair):
    bus, master, slave = pair
    cfg = MasterConfig(port=slave.port)
    cfg.health.reconnect_interval = 1.0
    await master.connect(cfg)
    await wait_for(lambda: master.state == "started")
    port = slave.port
    await slave.stop()
    await wait_for(lambda: master.state == "disconnected")
    assert master.health()["level"] == "bad"
    await slave.start(SlaveConfig(host="127.0.0.1", port=port))
    await wait_for(lambda: master.state == "started", timeout=5)
    assert master.counters["reconnects"] >= 1


async def test_user_disconnect_does_not_reconnect(pair):
    bus, master, slave = pair
    await connect(master, slave)
    await master.disconnect()
    await asyncio.sleep(0.3)
    assert master.state == "disconnected" and master.next_reconnect is None
    assert master.health()["level"] == "off"
