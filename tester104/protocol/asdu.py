"""ASDU katmanı: tip tanımları, bilgi nesneleri, kodlama / çözümleme.

104 profilinde sabit boyutlar: COT 2 bayt, ortak adres (CA) 2 bayt, IOA 3 bayt.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable

from .apci import MAX_ASDU_LEN
from .cp56time import CP56Time2a

HEADER_LEN = 6
IOA_LEN = 3
TIME_LEN = 7
MAX_OBJECTS = 127


class ASDUError(Exception):
    """ASDU kodlama / çözümleme hatası."""


# --- Kalite bitleri ---------------------------------------------------------
IV, NT, SB, BL, OV = 0x80, 0x40, 0x20, 0x10, 0x01
QUALITY_FLAGS = [("IV", IV), ("NT", NT), ("SB", SB), ("BL", BL), ("OV", OV)]
BCR_FLAGS = [("IV", 0x80), ("CA", 0x40), ("CY", 0x20)]


class COT(IntEnum):
    PERIODIC = 1
    BACKGROUND = 2
    SPONTANEOUS = 3
    INITIALIZED = 4
    REQUEST = 5
    ACTIVATION = 6
    ACTIVATION_CON = 7
    DEACTIVATION = 8
    DEACTIVATION_CON = 9
    ACTIVATION_TERM = 10
    RETURN_REMOTE = 11
    RETURN_LOCAL = 12
    FILE_TRANSFER = 13
    INTERROGATED_STATION = 20
    REQUESTED_COUNTER = 37
    UNKNOWN_TYPE = 44
    UNKNOWN_COT = 45
    UNKNOWN_CA = 46
    UNKNOWN_IOA = 47


COT_NAMES = {
    1: "per/cyc", 2: "back", 3: "spont", 4: "init", 5: "req", 6: "act", 7: "actcon",
    8: "deact", 9: "deactcon", 10: "actterm", 11: "retrem", 12: "retloc", 13: "file",
    20: "inrogen", 37: "reqcogen", 44: "unk-type", 45: "unk-cot", 46: "unk-ca", 47: "unk-ioa",
}
COT_NAMES.update({20 + g: f"inro{g}" for g in range(1, 17)})
COT_NAMES.update({37 + g: f"reqco{g}" for g in range(1, 5)})


def cot_name(cot: int) -> str:
    return COT_NAMES.get(cot, f"cot{cot}")


# --- Bilgi nesnesi -----------------------------------------------------------
@dataclass
class InformationObject:
    ioa: int
    value: Any = None
    quality: int = 0  # SIQ/DIQ/QDS bayrak bitleri veya BCR bayrakları
    select: bool = False  # komutlarda S/E biti
    qualifier: int = 0  # QU (SC/DC/RC), QL (setpoint), QPM
    seq: int = 0  # BCR sıra numarası
    transient: bool = False  # VTI geçici durum biti
    time: CP56Time2a | None = None


# --- Eleman kodlayıcıları ----------------------------------------------------
Decoder = Callable[[bytes, InformationObject], None]
Encoder = Callable[[InformationObject], bytes]


def _nva_to_int(v: Any) -> int:
    i = round(float(v) * 32768)
    return max(-32768, min(32767, i))


def _dec_siq(b, io):
    io.value = bool(b[0] & 1)
    io.quality = b[0] & 0xF0


def _enc_siq(io):
    return bytes([(1 if io.value else 0) | (io.quality & 0xF0)])


def _dec_diq(b, io):
    io.value = b[0] & 0x03
    io.quality = b[0] & 0xF0


def _enc_diq(io):
    return bytes([(int(io.value) & 0x03) | (io.quality & 0xF0)])


def _dec_vti_qds(b, io):
    v = b[0] & 0x7F
    io.value = v - 128 if v & 0x40 else v
    io.transient = bool(b[0] & 0x80)
    io.quality = b[1]


def _enc_vti_qds(io):
    v = int(io.value)
    if not -64 <= v <= 63:
        raise ASDUError(f"Kademe değeri -64..63 olmalı: {v}")
    return bytes([(v & 0x7F) | (0x80 if io.transient else 0), io.quality & 0xF1])


def _dec_bsi_qds(b, io):
    io.value = struct.unpack_from("<I", b)[0]
    io.quality = b[4]


def _enc_bsi_qds(io):
    return struct.pack("<IB", int(io.value) & 0xFFFFFFFF, io.quality & 0xF1)


def _dec_nva_qds(b, io):
    io.value = struct.unpack_from("<h", b)[0] / 32768
    io.quality = b[2]


def _enc_nva_qds(io):
    return struct.pack("<hB", _nva_to_int(io.value), io.quality & 0xF1)


def _dec_sva_qds(b, io):
    io.value = struct.unpack_from("<h", b)[0]
    io.quality = b[2]


def _enc_sva_qds(io):
    return struct.pack("<hB", int(io.value), io.quality & 0xF1)


def _dec_r32_qds(b, io):
    io.value = struct.unpack_from("<f", b)[0]
    io.quality = b[4]


def _enc_r32_qds(io):
    return struct.pack("<fB", float(io.value), io.quality & 0xF1)


def _dec_bcr(b, io):
    io.value = struct.unpack_from("<i", b)[0]
    io.seq = b[4] & 0x1F
    io.quality = b[4] & 0xE0


def _enc_bcr(io):
    return struct.pack("<iB", int(io.value), (io.seq & 0x1F) | (io.quality & 0xE0))


def _dec_nva(b, io):
    io.value = struct.unpack_from("<h", b)[0] / 32768


def _enc_nva(io):
    return struct.pack("<h", _nva_to_int(io.value))


def _dec_byte(b, io):
    io.value = b[0]


def _enc_byte(io):
    return bytes([int(io.value or 0) & 0xFF])


def _dec_sco(b, io):
    io.value = bool(b[0] & 0x01)
    io.qualifier = (b[0] >> 2) & 0x1F
    io.select = bool(b[0] & 0x80)


def _enc_sco(io):
    return bytes([(1 if io.value else 0) | ((io.qualifier & 0x1F) << 2) | (0x80 if io.select else 0)])


def _dec_dco(b, io):
    io.value = b[0] & 0x03
    io.qualifier = (b[0] >> 2) & 0x1F
    io.select = bool(b[0] & 0x80)


def _enc_dco(io):
    return bytes([(int(io.value) & 0x03) | ((io.qualifier & 0x1F) << 2) | (0x80 if io.select else 0)])


def _qos(io) -> int:
    return (io.qualifier & 0x7F) | (0x80 if io.select else 0)


def _set_qos(io, q):
    io.qualifier = q & 0x7F
    io.select = bool(q & 0x80)


def _dec_nva_qos(b, io):
    io.value = struct.unpack_from("<h", b)[0] / 32768
    _set_qos(io, b[2])


def _enc_nva_qos(io):
    return struct.pack("<hB", _nva_to_int(io.value), _qos(io))


def _dec_sva_qos(b, io):
    io.value = struct.unpack_from("<h", b)[0]
    _set_qos(io, b[2])


def _enc_sva_qos(io):
    return struct.pack("<hB", int(io.value), _qos(io))


def _dec_r32_qos(b, io):
    io.value = struct.unpack_from("<f", b)[0]
    _set_qos(io, b[4])


def _enc_r32_qos(io):
    return struct.pack("<fB", float(io.value), _qos(io))


def _dec_bsi(b, io):
    io.value = struct.unpack_from("<I", b)[0]


def _enc_bsi(io):
    return struct.pack("<I", int(io.value) & 0xFFFFFFFF)


def _dec_nva_qpm(b, io):
    io.value = struct.unpack_from("<h", b)[0] / 32768
    io.qualifier = b[2]


def _enc_nva_qpm(io):
    return struct.pack("<hB", _nva_to_int(io.value), io.qualifier & 0xFF)


def _dec_sva_qpm(b, io):
    io.value = struct.unpack_from("<h", b)[0]
    io.qualifier = b[2]


def _enc_sva_qpm(io):
    return struct.pack("<hB", int(io.value), io.qualifier & 0xFF)


def _dec_r32_qpm(b, io):
    io.value = struct.unpack_from("<f", b)[0]
    io.qualifier = b[4]


def _enc_r32_qpm(io):
    return struct.pack("<fB", float(io.value), io.qualifier & 0xFF)


def _dec_tsc(b, io):
    io.value = struct.unpack_from("<H", b)[0]


def _enc_tsc(io):
    return struct.pack("<H", int(io.value or 0) & 0xFFFF)


def _dec_none(b, io):
    pass


def _enc_none(io):
    return b""


ELEMENTS: dict[str, tuple[int, Decoder, Encoder]] = {
    "SIQ": (1, _dec_siq, _enc_siq),
    "DIQ": (1, _dec_diq, _enc_diq),
    "VTI_QDS": (2, _dec_vti_qds, _enc_vti_qds),
    "BSI_QDS": (5, _dec_bsi_qds, _enc_bsi_qds),
    "NVA_QDS": (3, _dec_nva_qds, _enc_nva_qds),
    "SVA_QDS": (3, _dec_sva_qds, _enc_sva_qds),
    "R32_QDS": (5, _dec_r32_qds, _enc_r32_qds),
    "BCR": (5, _dec_bcr, _enc_bcr),
    "NVA": (2, _dec_nva, _enc_nva),
    "BYTE": (1, _dec_byte, _enc_byte),
    "SCO": (1, _dec_sco, _enc_sco),
    "DCO": (1, _dec_dco, _enc_dco),
    "RCO": (1, _dec_dco, _enc_dco),
    "NVA_QOS": (3, _dec_nva_qos, _enc_nva_qos),
    "SVA_QOS": (3, _dec_sva_qos, _enc_sva_qos),
    "R32_QOS": (5, _dec_r32_qos, _enc_r32_qos),
    "BSI": (4, _dec_bsi, _enc_bsi),
    "NVA_QPM": (3, _dec_nva_qpm, _enc_nva_qpm),
    "SVA_QPM": (3, _dec_sva_qpm, _enc_sva_qpm),
    "R32_QPM": (5, _dec_r32_qpm, _enc_r32_qpm),
    "TSC": (2, _dec_tsc, _enc_tsc),
    "NONE": (0, _dec_none, _enc_none),
}


# --- Tip tanımları -----------------------------------------------------------
@dataclass(frozen=True)
class TypeSpec:
    type_id: int
    name: str
    element: str
    time: bool
    category: str  # monitor | command | system | parameter
    desc: str

    @property
    def element_size(self) -> int:
        return ELEMENTS[self.element][0]

    @property
    def object_size(self) -> int:
        """IOA dahil tek bir bilgi nesnesinin bayt sayısı (SQ=0)."""
        return IOA_LEN + self.element_size + (TIME_LEN if self.time else 0)


_SPECS = [
    # Kontrol yönünde süreç bilgisi (izleme)
    TypeSpec(1, "M_SP_NA_1", "SIQ", False, "monitor", "Tekli nokta"),
    TypeSpec(3, "M_DP_NA_1", "DIQ", False, "monitor", "Çift nokta"),
    TypeSpec(5, "M_ST_NA_1", "VTI_QDS", False, "monitor", "Kademe konumu"),
    TypeSpec(7, "M_BO_NA_1", "BSI_QDS", False, "monitor", "32 bit dizisi"),
    TypeSpec(9, "M_ME_NA_1", "NVA_QDS", False, "monitor", "Ölçüm, normalize"),
    TypeSpec(11, "M_ME_NB_1", "SVA_QDS", False, "monitor", "Ölçüm, ölçekli"),
    TypeSpec(13, "M_ME_NC_1", "R32_QDS", False, "monitor", "Ölçüm, kısa kayan nokta"),
    TypeSpec(15, "M_IT_NA_1", "BCR", False, "monitor", "Entegre toplam (sayaç)"),
    TypeSpec(21, "M_ME_ND_1", "NVA", False, "monitor", "Ölçüm, normalize, kalitesiz"),
    TypeSpec(30, "M_SP_TB_1", "SIQ", True, "monitor", "Tekli nokta + CP56"),
    TypeSpec(31, "M_DP_TB_1", "DIQ", True, "monitor", "Çift nokta + CP56"),
    TypeSpec(32, "M_ST_TB_1", "VTI_QDS", True, "monitor", "Kademe konumu + CP56"),
    TypeSpec(33, "M_BO_TB_1", "BSI_QDS", True, "monitor", "32 bit dizisi + CP56"),
    TypeSpec(34, "M_ME_TD_1", "NVA_QDS", True, "monitor", "Ölçüm, normalize + CP56"),
    TypeSpec(35, "M_ME_TE_1", "SVA_QDS", True, "monitor", "Ölçüm, ölçekli + CP56"),
    TypeSpec(36, "M_ME_TF_1", "R32_QDS", True, "monitor", "Ölçüm, kayan nokta + CP56"),
    TypeSpec(37, "M_IT_TB_1", "BCR", True, "monitor", "Entegre toplam + CP56"),
    # Kontrol yönünde süreç bilgisi (komutlar)
    TypeSpec(45, "C_SC_NA_1", "SCO", False, "command", "Tekli komut"),
    TypeSpec(46, "C_DC_NA_1", "DCO", False, "command", "Çift komut"),
    TypeSpec(47, "C_RC_NA_1", "RCO", False, "command", "Kademe komutu"),
    TypeSpec(48, "C_SE_NA_1", "NVA_QOS", False, "command", "Setpoint, normalize"),
    TypeSpec(49, "C_SE_NB_1", "SVA_QOS", False, "command", "Setpoint, ölçekli"),
    TypeSpec(50, "C_SE_NC_1", "R32_QOS", False, "command", "Setpoint, kayan nokta"),
    TypeSpec(51, "C_BO_NA_1", "BSI", False, "command", "32 bit dizisi komutu"),
    TypeSpec(58, "C_SC_TA_1", "SCO", True, "command", "Tekli komut + CP56"),
    TypeSpec(59, "C_DC_TA_1", "DCO", True, "command", "Çift komut + CP56"),
    TypeSpec(60, "C_RC_TA_1", "RCO", True, "command", "Kademe komutu + CP56"),
    TypeSpec(61, "C_SE_TA_1", "NVA_QOS", True, "command", "Setpoint, normalize + CP56"),
    TypeSpec(62, "C_SE_TB_1", "SVA_QOS", True, "command", "Setpoint, ölçekli + CP56"),
    TypeSpec(63, "C_SE_TC_1", "R32_QOS", True, "command", "Setpoint, kayan nokta + CP56"),
    TypeSpec(64, "C_BO_TA_1", "BSI", True, "command", "32 bit dizisi komutu + CP56"),
    # Sistem bilgisi
    TypeSpec(70, "M_EI_NA_1", "BYTE", False, "system", "Başlatma sonu"),
    TypeSpec(100, "C_IC_NA_1", "BYTE", False, "system", "Genel sorgu"),
    TypeSpec(101, "C_CI_NA_1", "BYTE", False, "system", "Sayaç sorgusu"),
    TypeSpec(102, "C_RD_NA_1", "NONE", False, "system", "Okuma komutu"),
    TypeSpec(103, "C_CS_NA_1", "NONE", True, "system", "Saat senkronizasyonu"),
    TypeSpec(105, "C_RP_NA_1", "BYTE", False, "system", "Süreç sıfırlama"),
    TypeSpec(107, "C_TS_TA_1", "TSC", True, "system", "Test komutu + CP56"),
    # Parametreler
    TypeSpec(110, "P_ME_NA_1", "NVA_QPM", False, "parameter", "Parametre, normalize"),
    TypeSpec(111, "P_ME_NB_1", "SVA_QPM", False, "parameter", "Parametre, ölçekli"),
    TypeSpec(112, "P_ME_NC_1", "R32_QPM", False, "parameter", "Parametre, kayan nokta"),
    TypeSpec(113, "P_AC_NA_1", "BYTE", False, "parameter", "Parametre aktivasyonu"),
]

TYPES: dict[int, TypeSpec] = {s.type_id: s for s in _SPECS}
TYPES_BY_NAME: dict[str, TypeSpec] = {s.name: s for s in _SPECS}

# Zaman etiketli tip -> zamansız karşılığı
TIME_TO_PLAIN = {30: 1, 31: 3, 32: 5, 33: 7, 34: 9, 35: 11, 36: 13, 37: 15,
                 58: 45, 59: 46, 60: 47, 61: 48, 62: 49, 63: 50, 64: 51}


def base_type(type_id: int) -> int:
    return TIME_TO_PLAIN.get(type_id, type_id)


def type_name(type_id: int) -> str:
    spec = TYPES.get(type_id)
    return spec.name if spec else f"TYPE{type_id}"


def quality_text(type_id: int, quality: int) -> str:
    flags = BCR_FLAGS if base_type(type_id) == 15 else QUALITY_FLAGS
    return ",".join(n for n, bit in flags if quality & bit)


def value_text(type_id: int, io: InformationObject) -> str:
    t = base_type(type_id)
    v = io.value
    if t == 1 or t == 45:
        s = "ON" if v else "OFF"
    elif t in (3, 46):
        s = {0: "ARA(0)", 1: "OFF", 2: "ON", 3: "HATALI(3)"}.get(v, str(v))
    elif t == 47:
        s = {0: "izinsiz(0)", 1: "AŞAĞI", 2: "YUKARI", 3: "izinsiz(3)"}.get(v, str(v))
    elif t in (7, 51):
        s = f"0x{int(v):08X}"
    elif isinstance(v, float):
        s = f"{v:.6g}"
    elif t == 100:
        s = f"QOI={v}" + (" (istasyon)" if v == 20 else f" (grup {v - 20})" if 21 <= (v or 0) <= 36 else "")
    elif t == 101:
        s = f"QCC=0x{int(v or 0):02X}"
    elif t == 70:
        s = f"COI={v}"
    elif v is None:
        s = ""
    else:
        s = str(v)
    if t == 5 and io.transient:
        s += " T"
    if t == 15:
        s += f" sq={io.seq}"
    if t in (45, 46, 47):
        s += (" SELECT" if io.select else " EXEC") + (f" QU={io.qualifier}" if io.qualifier else "")
    if t in (48, 49, 50):
        s += (" SELECT" if io.select else " EXEC") + (f" QL={io.qualifier}" if io.qualifier else "")
    return s


# --- ASDU --------------------------------------------------------------------
@dataclass
class ASDU:
    type_id: int
    cot: int
    ca: int
    objects: list[InformationObject] = field(default_factory=list)
    sq: bool = False
    negative: bool = False
    test: bool = False
    oa: int = 0
    raw_payload: bytes = b""  # bilinmeyen tiplerde nesne baytları olduğu gibi
    raw_vsq: int | None = None

    @property
    def spec(self) -> TypeSpec | None:
        return TYPES.get(self.type_id)

    def encode(self) -> bytes:
        spec = self.spec
        cot_b = (self.cot & 0x3F) | (0x40 if self.negative else 0) | (0x80 if self.test else 0)
        if spec is None or (self.raw_payload and not self.objects):
            vsq = self.raw_vsq if self.raw_vsq is not None else (0x80 if self.sq else 0) | len(self.objects)
            out = bytes([self.type_id & 0xFF, vsq, cot_b, self.oa & 0xFF]) + struct.pack("<H", self.ca & 0xFFFF)
            return out + self.raw_payload
        n = len(self.objects)
        if n > MAX_OBJECTS:
            raise ASDUError(f"Bir ASDU'da en fazla {MAX_OBJECTS} nesne olabilir: {n}")
        vsq = (0x80 if self.sq else 0) | n
        out = bytearray([self.type_id, vsq, cot_b, self.oa & 0xFF])
        out += struct.pack("<H", self.ca & 0xFFFF)
        _, _, enc = ELEMENTS[spec.element]
        try:
            for i, io in enumerate(self.objects):
                if not self.sq or i == 0:
                    out += int(io.ioa).to_bytes(IOA_LEN, "little")
                out += enc(io)
                if spec.time:
                    out += (io.time or CP56Time2a.now()).encode()
        except (struct.error, ValueError, TypeError, OverflowError) as e:
            raise ASDUError(f"{spec.name} kodlanamadı: {e}") from e
        if len(out) > MAX_ASDU_LEN:
            raise ASDUError(f"ASDU çok uzun: {len(out)} > {MAX_ASDU_LEN}")
        return bytes(out)

    @classmethod
    def decode(cls, data: bytes) -> "ASDU":
        if len(data) < HEADER_LEN:
            raise ASDUError(f"ASDU başlığı eksik ({len(data)} bayt)")
        type_id, vsq, cot_b, oa = data[0], data[1], data[2], data[3]
        ca = struct.unpack_from("<H", data, 4)[0]
        sq = bool(vsq & 0x80)
        n = vsq & 0x7F
        asdu = cls(type_id, cot_b & 0x3F, ca, sq=sq, negative=bool(cot_b & 0x40),
                   test=bool(cot_b & 0x80), oa=oa)
        spec = asdu.spec
        if spec is None:
            asdu.raw_payload = bytes(data[HEADER_LEN:])
            asdu.raw_vsq = vsq
            return asdu
        esize, dec, _ = ELEMENTS[spec.element]
        tsize = TIME_LEN if spec.time else 0
        if n == 0:
            expected = HEADER_LEN
        elif sq:
            expected = HEADER_LEN + IOA_LEN + n * (esize + tsize)
        else:
            expected = HEADER_LEN + n * (IOA_LEN + esize + tsize)
        if len(data) != expected:
            raise ASDUError(f"{spec.name}: uzunluk {len(data)}, beklenen {expected} ({n} nesne, SQ={int(sq)})")
        off = HEADER_LEN
        base_ioa = 0
        if sq and n:
            base_ioa = int.from_bytes(data[off:off + IOA_LEN], "little")
            off += IOA_LEN
        for i in range(n):
            if sq:
                ioa = base_ioa + i
            else:
                ioa = int.from_bytes(data[off:off + IOA_LEN], "little")
                off += IOA_LEN
            io = InformationObject(ioa)
            dec(data[off:off + esize], io)
            off += esize
            if tsize:
                io.time = CP56Time2a.decode(data[off:off + tsize])
                off += tsize
            asdu.objects.append(io)
        return asdu

    def header_text(self) -> str:
        s = f"{type_name(self.type_id)}({self.type_id}) COT={self.cot}/{cot_name(self.cot)}"
        if self.negative:
            s += " NEG"
        if self.test:
            s += " TEST"
        s += f" CA={self.ca}"
        if self.oa:
            s += f" OA={self.oa}"
        if self.sq:
            s += " SQ"
        return s

    def describe(self, max_objects: int = 8) -> str:
        if self.spec is None:
            return self.header_text() + f" [bilinmeyen tip, {len(self.raw_payload)} bayt]"
        parts = [object_text(self.type_id, io) for io in self.objects[:max_objects]]
        if len(self.objects) > max_objects:
            parts.append(f"... +{len(self.objects) - max_objects}")
        return self.header_text() + (" | " + "; ".join(parts) if parts else "")


def object_text(type_id: int, io: InformationObject) -> str:
    s = f"IOA={io.ioa}"
    v = value_text(type_id, io)
    if v:
        s += " " + v
    q = quality_text(type_id, io.quality) if TYPES.get(type_id) and TYPES[type_id].category == "monitor" else ""
    if q:
        s += f" [{q}]"
    if io.time is not None:
        s += f" @{io.time}"
    return s


def objects_per_asdu(type_id: int) -> int:
    """SQ=0 ile bir ASDU'ya sığan en fazla nesne sayısı."""
    spec = TYPES[type_id]
    return min(MAX_OBJECTS, (MAX_ASDU_LEN - HEADER_LEN) // spec.object_size)
