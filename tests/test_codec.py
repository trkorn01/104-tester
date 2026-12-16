from datetime import datetime

import pytest

from tester104.protocol import (APDU, ASDU, TYPES, ASDUError, CP56Time2a, FrameError,
                                FrameParser, InformationObject, UFunc, coerce_value,
                                i_frame, objects_per_asdu, s_frame, seq_diff, u_frame)

GI_FRAME = bytes.fromhex("680E0000000064010600010000000014")


# --- APCI --------------------------------------------------------------------
def test_u_frames_known_bytes():
    assert u_frame(UFunc.STARTDT_ACT) == bytes.fromhex("680407000000")
    assert u_frame(UFunc.STARTDT_CON) == bytes.fromhex("68040B000000")
    assert u_frame(UFunc.TESTFR_ACT) == bytes.fromhex("680443000000")
    assert u_frame(UFunc.STOPDT_CON) == bytes.fromhex("680423000000")


def test_s_frame_roundtrip():
    f = s_frame(12345)
    a = APDU.decode(f)
    assert a.kind == "S" and a.nr == 12345


def test_i_frame_seq_numbers_15_bit():
    f = i_frame(32767, 1, b"\x01\x01\x03\x00\x01\x00\x01\x00\x00\x01")
    a = APDU.decode(f)
    assert (a.kind, a.ns, a.nr) == ("I", 32767, 1)


def test_gi_frame_decodes():
    a = APDU.decode(GI_FRAME)
    assert a.kind == "I" and a.ns == 0 and a.nr == 0
    asdu = ASDU.decode(a.asdu)
    assert asdu.type_id == 100 and asdu.cot == 6 and asdu.ca == 1
    assert asdu.objects[0].ioa == 0 and asdu.objects[0].value == 20


def test_gi_frame_encodes_identically():
    asdu = ASDU(100, 6, 1, [InformationObject(0, 20)])
    assert i_frame(0, 0, asdu.encode()) == GI_FRAME


def test_parser_handles_fragments_and_multiple_frames():
    p = FrameParser()
    data = GI_FRAME + u_frame(UFunc.TESTFR_ACT)
    out = p.feed(data[:3]) + p.feed(data[3:17]) + p.feed(data[17:])
    assert out == [GI_FRAME, u_frame(UFunc.TESTFR_ACT)]


def test_parser_reports_bad_start_byte():
    p = FrameParser()
    out = p.feed(u_frame(UFunc.TESTFR_ACT) + b"\x00\x01")
    assert out[0] == u_frame(UFunc.TESTFR_ACT)
    assert isinstance(out[1], FrameError)


def test_seq_diff_wraps():
    assert seq_diff(2, 32766) == 4
    assert seq_diff(5, 5) == 0


# --- ASDU --------------------------------------------------------------------
def _roundtrip(asdu: ASDU) -> ASDU:
    return ASDU.decode(asdu.encode())


T = CP56Time2a(datetime(2026, 12, 16, 13, 45, 7, 123000))

CASES = [
    (1, InformationObject(100, True, quality=0x80)),
    (3, InformationObject(200, 2, quality=0x40)),
    (5, InformationObject(300, -12, transient=True)),
    (7, InformationObject(400, 0xDEADBEEF)),
    (9, InformationObject(500, -0.5, quality=0x01)),
    (11, InformationObject(600, -1234)),
    (13, InformationObject(700, 3.25)),
    (15, InformationObject(800, -99999, seq=7, quality=0x20)),
    (21, InformationObject(900, 0.25)),
    (30, InformationObject(1000, True, time=T)),
    (36, InformationObject(1100, 50.0, time=T)),
    (45, InformationObject(2000, True, select=True, qualifier=1)),
    (46, InformationObject(2001, 1)),
    (47, InformationObject(2002, 2)),
    (48, InformationObject(2003, 0.75, select=True)),
    (49, InformationObject(2004, 321, qualifier=3)),
    (50, InformationObject(2005, -7.5)),
    (51, InformationObject(2006, 0x0F0F)),
    (58, InformationObject(2007, False, time=T)),
    (63, InformationObject(2008, 1.5, time=T)),
    (70, InformationObject(0, 0)),
    (101, InformationObject(0, 5)),
    (102, InformationObject(100)),
    (103, InformationObject(0, time=T)),
    (107, InformationObject(0, 0x55AA, time=T)),
    (112, InformationObject(3000, 9.5, qualifier=1)),
]


@pytest.mark.parametrize("type_id,io", CASES, ids=[TYPES[c[0]].name for c in CASES])
def test_type_roundtrip(type_id, io):
    out = _roundtrip(ASDU(type_id, 3, 7, [io]))
    got = out.objects[0]
    assert out.type_id == type_id and out.ca == 7
    assert got.ioa == io.ioa
    if isinstance(io.value, float):
        assert got.value == pytest.approx(io.value, abs=1e-4)
    elif io.value is not None:
        assert got.value == io.value
    assert (got.quality, got.select, got.qualifier, got.seq, got.transient) == (
        io.quality, io.select, io.qualifier, io.seq, io.transient)
    if io.time is not None:
        assert got.time.dt == T.dt


def test_sequence_asdu():
    objs = [InformationObject(10 + i, i % 2 == 0) for i in range(5)]
    a = ASDU(1, 20, 1, objs, sq=True)
    raw = a.encode()
    assert len(raw) == 6 + 3 + 5
    out = ASDU.decode(raw)
    assert [o.ioa for o in out.objects] == [10, 11, 12, 13, 14]
    assert [o.value for o in out.objects] == [True, False, True, False, True]


def test_cot_flags():
    a = _roundtrip(ASDU(45, 7, 1, [InformationObject(5, True)], negative=True, test=True, oa=3))
    assert a.negative and a.test and a.oa == 3 and a.cot == 7


def test_length_mismatch_raises():
    raw = ASDU(13, 3, 1, [InformationObject(1, 1.0)]).encode()
    with pytest.raises(ASDUError):
        ASDU.decode(raw + b"\x00")


def test_unknown_type_kept_raw():
    raw = bytes([200, 1, 6, 0, 1, 0, 1, 2, 3, 4])
    a = ASDU.decode(raw)
    assert a.spec is None and a.raw_payload == bytes([1, 2, 3, 4])
    assert a.encode() == raw


def test_max_objects_fit():
    n = objects_per_asdu(13)
    a = ASDU(13, 20, 1, [InformationObject(i, float(i)) for i in range(n)])
    assert len(a.encode()) <= 249
    with pytest.raises(ASDUError):
        ASDU(13, 20, 1, [InformationObject(i, 0.0) for i in range(n + 1)]).encode()


def test_cp56_invalid_date_kept():
    t = CP56Time2a.decode(bytes([0, 0, 0, 0, 0, 0, 0]))
    assert t.dt is None and t.encode() == bytes(7)


def test_coerce_value():
    assert coerce_value(45, "on") is True
    assert coerce_value(46, "2") == 2
    assert coerce_value(51, "0x10") == 16
    assert coerce_value(50, "1,5") == 1.5
    with pytest.raises(ValueError):
        coerce_value(48, 1.5)
