"""Web API dumanı testi: uygulama açılıyor, rotalar doğru eşleşiyor."""
from fastapi.testclient import TestClient

from tester104.web.app import create_app, parse_hex


def test_api_routes():
    with TestClient(create_app()) as c:
        assert c.get("/").status_code == 200
        meta = c.get("/api/meta").json()
        assert any(t["name"] == "C_SC_NA_1" for t in meta["types"])
        st = c.get("/api/state").json()
        assert st["master"]["state"] == "disconnected"
        assert len(st["slave"]["points"]) > 0
        # Bağlı değilken komutlar 400 dönmeli (404 değil: rota sırası doğru)
        r = c.post("/api/master/read", json={"ioa": 1})
        assert r.status_code == 400 and "Bağlı değil" in r.json()["detail"]
        assert c.post("/api/master/gi", json={}).status_code == 400
        assert c.post("/api/master/nope").status_code == 404
        # Slave nokta düzenleme (sunucu kapalıyken de çalışır)
        assert c.patch("/api/slave/points/200", json={"value": 30.5}).status_code == 200
        assert c.post("/api/slave/points", json={"ioa": 200, "type_id": 13}).status_code == 400
        assert c.post("/api/slave/points", json={"ioa": 5000, "type_id": 45}).status_code == 400


def test_parse_hex():
    assert parse_hex("68 04 43 00 00 00") == bytes.fromhex("680443000000")
    assert parse_hex("0x68,0x04") == b"\x68\x04"


def test_store_net_and_options(tmp_path):
    from tester104.net import check_host
    with TestClient(create_app(tmp_path)) as c:
        assert c.get("/api/store/buttons").json()["value"] is None
        btns = [{"id": "b1", "label": "Kesici kapat", "type_id": 46, "ioa": 1001, "value": 2}]
        assert c.put("/api/store/buttons", json={"value": btns}).status_code == 200
        assert c.get("/api/store/buttons").json()["value"] == btns
        assert (tmp_path / "buttons.json").exists()
        assert c.get("/api/store/../x").status_code == 404
        assert c.put("/api/store/slave", json={"value": {}}).status_code == 404
        # ağ testi: seçenek enjeksiyonu reddedilir
        assert c.post("/api/net/ping", json={"host": "-t 127.0.0.1"}).status_code == 400
        r = c.post("/api/net/port", json={"host": "127.0.0.1", "port": 1, "timeout": 1}).json()
        assert r["open"] is False
        # bağlı değilken de sağlık/zaman ayarları değişebilir
        r = c.post("/api/master/options", json={"tz_offset": 2, "health": {"gi_interval": 60}})
        assert r.status_code == 200 and r.json()["config"]["tz_offset"] == 2
        assert c.post("/api/master/options", json={"health": {"gi_interval": 0.2}}).status_code == 400
        # slave nokta listesi kaydedilir ve yeni uygulamada yüklenir
        assert c.patch("/api/slave/points/200", json={"tx": "cyclic", "tx_period": 3}).status_code == 200
        assert c.patch("/api/slave/points/200", json={"tx": "nope"}).status_code == 400
        assert c.post("/api/slave/save").status_code == 200
    with TestClient(create_app(tmp_path)) as c:
        p200 = next(p for p in c.get("/api/state").json()["slave"]["points"] if p["ioa"] == 200)
        assert p200["tx"] == "cyclic" and p200["tx_period"] == 3
    for bad in ["-n", "a b", "x;rm", ""]:
        try:
            check_host(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    assert check_host("192.168.1.10") == "192.168.1.10"
