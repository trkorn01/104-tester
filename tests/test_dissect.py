from fastapi.testclient import TestClient

from tester104.protocol import ASDU, CP56Time2a, InformationObject, i_frame
from tester104.protocol.dissect import dissect, parse_hex
from tester104.web.app import create_app


def test_parse_hex_variants():
    assert parse_hex("68 04 07 00 00 00") == bytes([0x68, 4, 7, 0, 0, 0])
    assert parse_hex("0x68,0x04;43-00:00 00") == bytes([0x68, 4, 0x43, 0, 0, 0])
    for bad in ("", "6", "zz", "68 0"):
        try:
            parse_hex(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_dissect_u_s():
    r = dissect(bytes([0x68, 4, 0x07, 0, 0, 0]))
    assert r["kind"] == "U" and "STARTDT" in r["summary"] and not r["error"]
    r = dissect(bytes([0x68, 4, 0x01, 0, 0x0A, 0]))
    assert r["kind"] == "S" and "5" in r["summary"]


def test_dissect_i_with_time_and_ioa_struct():
    io = InformationObject((10 << 16) | (1 << 8) | 2, value=230.5, quality=0)
    io.time = CP56Time2a.now()
    raw = i_frame(3, 7, ASDU(36, 3, 1, [io]).encode())
    r = dissect(raw)
    assert not r["error"], r
    names = [f["name"] for f in r["fields"]]
    assert any("IOA" in n for n in names)
    ioa = next(f for f in r["fields"] if f["group"] == "ioa")
    assert "10.1.2" in ioa["value"]
    assert sum(1 for f in r["fields"] if f["group"] == "time") == 6
    assert sum(f["len"] for f in r["fields"]) == len(raw)
    assert "N(S)=3" in r["summary"]


def test_dissect_truncated_reports_error():
    raw = i_frame(0, 0, ASDU(13, 3, 1, [InformationObject(100, value=1.0)]).encode())[:-2]
    raw = bytes([0x68, len(raw) - 2]) + raw[2:]
    r = dissect(raw)
    assert r["error"]


def test_decode_api(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        r = c.post("/api/decode", json={"hex": "68 0E 00 00 00 00 64 01 06 00 01 00 00 00 00 14"})
        assert r.status_code == 200
        d = r.json()
        assert "C_IC_NA_1" in d["summary"] and not d["error"]
        assert c.post("/api/decode", json={"hex": "xyz"}).status_code == 400
