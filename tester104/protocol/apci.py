"""APCI katmanı: I / S / U çerçeveleri ve TCP akışından çerçeve ayıklama."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum

START = 0x68
MAX_APDU_LEN = 253  # uzunluk baytının alabileceği en büyük değer
MAX_ASDU_LEN = 249  # 253 - 4 kontrol baytı
SEQ_MOD = 32768  # 15 bit sıra numarası


class FrameError(Exception):
    """Çerçeve seviyesinde protokol hatası."""


class UFunc(IntEnum):
    STARTDT_ACT = 0x04
    STARTDT_CON = 0x08
    STOPDT_ACT = 0x10
    STOPDT_CON = 0x20
    TESTFR_ACT = 0x40
    TESTFR_CON = 0x80


U_NAMES = {
    UFunc.STARTDT_ACT: "STARTDT act",
    UFunc.STARTDT_CON: "STARTDT con",
    UFunc.STOPDT_ACT: "STOPDT act",
    UFunc.STOPDT_CON: "STOPDT con",
    UFunc.TESTFR_ACT: "TESTFR act",
    UFunc.TESTFR_CON: "TESTFR con",
}

# act -> con eşlemesi
U_CONFIRM = {
    UFunc.STARTDT_ACT: UFunc.STARTDT_CON,
    UFunc.STOPDT_ACT: UFunc.STOPDT_CON,
    UFunc.TESTFR_ACT: UFunc.TESTFR_CON,
}


def seq_diff(a: int, b: int) -> int:
    """(a - b) mod 32768: a, b'den kaç adım ileride."""
    return (a - b) % SEQ_MOD


@dataclass
class APDU:
    kind: str  # "I", "S" veya "U"
    ns: int = 0
    nr: int = 0
    ufunc: int = 0
    asdu: bytes = b""

    def encode(self) -> bytes:
        if self.kind == "I":
            if len(self.asdu) > MAX_ASDU_LEN:
                raise FrameError(f"ASDU çok uzun: {len(self.asdu)} > {MAX_ASDU_LEN}")
            ctrl = struct.pack("<HH", (self.ns << 1) & 0xFFFE, (self.nr << 1) & 0xFFFE)
        elif self.kind == "S":
            ctrl = bytes([0x01, 0x00]) + struct.pack("<H", (self.nr << 1) & 0xFFFE)
        elif self.kind == "U":
            ctrl = bytes([(self.ufunc & 0xFC) | 0x03, 0, 0, 0])
        else:
            raise FrameError(f"Bilinmeyen çerçeve türü {self.kind!r}")
        body = ctrl + (self.asdu if self.kind == "I" else b"")
        return bytes([START, len(body)]) + body

    @classmethod
    def decode(cls, frame: bytes) -> "APDU":
        if len(frame) < 6 or frame[0] != START:
            raise FrameError("Çerçeve 0x68 ile başlamıyor ya da çok kısa")
        length = frame[1]
        if len(frame) != length + 2:
            raise FrameError(f"Uzunluk alanı {length}, gerçek {len(frame) - 2}")
        c = frame[2:6]
        if c[0] & 0x01 == 0:
            ns = struct.unpack_from("<H", c, 0)[0] >> 1
            nr = struct.unpack_from("<H", c, 2)[0] >> 1
            return cls("I", ns=ns, nr=nr, asdu=bytes(frame[6:]))
        if length != 4:
            raise FrameError(f"S/U çerçevesinin uzunluğu 4 olmalı, gelen {length}")
        if c[0] & 0x03 == 0x01:
            return cls("S", nr=struct.unpack_from("<H", c, 2)[0] >> 1)
        return cls("U", ufunc=c[0] & 0xFC)

    def describe(self) -> str:
        if self.kind == "I":
            return f"I N(S)={self.ns} N(R)={self.nr}"
        if self.kind == "S":
            return f"S N(R)={self.nr}"
        try:
            return "U " + U_NAMES[UFunc(self.ufunc)]
        except ValueError:
            return f"U ?0x{self.ufunc:02X}"


def i_frame(ns: int, nr: int, asdu: bytes) -> bytes:
    return APDU("I", ns=ns, nr=nr, asdu=asdu).encode()


def s_frame(nr: int) -> bytes:
    return APDU("S", nr=nr).encode()


def u_frame(func: int) -> bytes:
    return APDU("U", ufunc=func).encode()


class FrameParser:
    """TCP akışından tam APDU'ları ayıklar.

    feed() bayt (tam çerçeve) veya FrameError döndürür. Hata sonrasında tampon
    temizlenir; standarda göre bağlantının kapatılması çağıranın işidir.
    """

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> list[bytes | FrameError]:
        self.buf += data
        out: list[bytes | FrameError] = []
        while self.buf:
            if self.buf[0] != START:
                out.append(FrameError(f"Geçersiz başlangıç baytı 0x{self.buf[0]:02X}"))
                self.buf.clear()
                break
            if len(self.buf) < 2:
                break
            length = self.buf[1]
            if length < 4:
                out.append(FrameError(f"Geçersiz uzunluk {length}"))
                self.buf.clear()
                break
            if len(self.buf) < length + 2:
                break
            out.append(bytes(self.buf[: length + 2]))
            del self.buf[: length + 2]
        return out
