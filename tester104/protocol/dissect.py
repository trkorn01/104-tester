"""Çerçeve çözücü: bir APDU'yu bayt bayt açıklar (rehberdeki canlı çözücü için)."""
from __future__ import annotations

import re
import struct

from .apci import START, U_NAMES, UFunc
from .asdu import (ELEMENTS, HEADER_LEN, IOA_LEN, TIME_LEN, TYPES, InformationObject,
                   cot_name, quality_text, value_text)
from .cp56time import CP56Time2a

ELEMENT_DESC = {
    "SIQ": "SIQ: tekli nokta + kalite (bit0 = SPI)",
    "DIQ": "DIQ: çift nokta + kalite (bit0-1 = DPI)",
    "VTI_QDS": "VTI (kademe) + QDS kalite",
    "BSI_QDS": "BSI (32 bit) + QDS kalite",
    "NVA_QDS": "NVA (normalize, 2 bayt) + QDS",
    "SVA_QDS": "SVA (ölçekli, 2 bayt) + QDS",
    "R32_QDS": "IEEE 754 float (4 bayt) + QDS",
    "BCR": "BCR sayaç (4 bayt) + sıra no/bayraklar",
    "NVA": "NVA (normalize, 2 bayt)",
    "BYTE": "Niteleyici (QOI / QCC / QRP / COI)",
    "SCO": "SCO: tekli komut (bit0 = SCS, bit7 = S/E)",
    "DCO": "DCO: çift komut (bit0-1 = DCS, bit7 = S/E)",
    "RCO": "RCO: kademe komutu (bit0-1 = RCS, bit7 = S/E)",
    "NVA_QOS": "NVA + QOS (bit7 = S/E)",
    "SVA_QOS": "SVA + QOS (bit7 = S/E)",
    "R32_QOS": "float + QOS (bit7 = S/E)",
    "BSI": "BSI (32 bit)",
    "NVA_QPM": "NVA + QPM", "SVA_QPM": "SVA + QPM", "R32_QPM": "float + QPM",
    "TSC": "TSC test sayacı (2 bayt)",
    "NONE": "",
}


def parse_hex(text: str) -> bytes:
    t = re.sub(r"0x", "", text, flags=re.I)
    t = re.sub(r"[\s,;:\-]", "", t)
    if not t or len(t) % 2 or not re.fullmatch(r"[0-9A-Fa-f]+", t):
        raise ValueError("Geçersiz hex: çift sayıda 0-9/A-F karakteri girin (ör. 68 04 07 00 00 00)")
    if len(t) > 600:
        raise ValueError("En fazla 300 bayt çözülebilir")
    return bytes.fromhex(t)


def _f(fields, off, data, group, name, value, n=1):
    fields.append({"off": off, "len": n, "hex": data[off:off + n].hex(" ").upper(),
                   "group": group, "name": name, "value": value})


def _cp56(fields, off, data, ioa_label):
    b = data[off:off + TIME_LEN]
    ms = struct.unpack_from("<H", b, 0)[0]
    t = CP56Time2a.decode(b)
    _f(fields, off, data, "time", f"{ioa_label}CP56 milisaniye (2 bayt, LE)", f"{ms} → {ms // 1000} s {ms % 1000} ms", 2)
    _f(fields, off + 2, data, "time", f"{ioa_label}CP56 dakika + IV", f"dakika {b[2] & 0x3F}" + (", IV=1 (geçersiz zaman)" if b[2] & 0x80 else ""))
    _f(fields, off + 3, data, "time", f"{ioa_label}CP56 saat + SU", f"saat {b[3] & 0x1F}" + (", SU=1 (yaz saati)" if b[3] & 0x80 else ""))
    dow = (b[4] >> 5) & 0x07
    _f(fields, off + 4, data, "time", f"{ioa_label}CP56 gün + haftanın günü", f"gün {b[4] & 0x1F}" + (f", haftanın {dow}. günü" if dow else ", hafta günü kullanılmıyor"))
    _f(fields, off + 5, data, "time", f"{ioa_label}CP56 ay", f"ay {b[5] & 0x0F}")
    _f(fields, off + 6, data, "time", f"{ioa_label}CP56 yıl (0-99)", f"20{b[6] & 0x7F:02d}  → {t}")


def dissect(raw: bytes) -> dict:
    fields: list[dict] = []
    res = {"len": len(raw), "fields": fields, "summary": "", "error": None}
    try:
        if len(raw) < 6:
            raise ValueError("Bir APDU en az 6 bayttır (68 + uzunluk + 4 kontrol baytı)")
        _f(fields, 0, raw, "apci", "Başlangıç (START)", "0x68 = her 104 çerçevesinin ilk baytı" if raw[0] == START else "HATA: 0x68 olmalı")
        if raw[0] != START:
            raise ValueError("Çerçeve 0x68 ile başlamıyor")
        ln = raw[1]
        _f(fields, 1, raw, "apci", "APDU uzunluğu", f"{ln} bayt (bu bayttan sonraki)")
        if len(raw) != ln + 2:
            res["error"] = f"Uzunluk alanı {ln}, ama sonrasında {len(raw) - 2} bayt var"
        c = raw[2:6]
        if c[0] & 1 == 0:
            ns = struct.unpack_from("<H", c, 0)[0] >> 1
            nr = struct.unpack_from("<H", c, 2)[0] >> 1
            _f(fields, 2, raw, "apci", "Gönderme sıra no N(S)", f"{ns}  (bit0 = 0 → I çerçevesi; değer = 2 bayt LE ÷ 2)", 2)
            _f(fields, 4, raw, "apci", "Alma sıra no N(R)", f"{nr}  (karşıdan {nr} adet I çerçevesi alındı)", 2)
            res["kind"] = "I"
            res["summary"] = f"I çerçevesi N(S)={ns} N(R)={nr}"
        elif c[0] & 3 == 1:
            nr = struct.unpack_from("<H", c, 2)[0] >> 1
            _f(fields, 2, raw, "apci", "Kontrol 1-2", "01 00 → S çerçevesi (yalnız onay)", 2)
            _f(fields, 4, raw, "apci", "Alma sıra no N(R)", f"{nr}", 2)
            res["kind"] = "S"
            res["summary"] = f"S çerçevesi: {nr} adet I çerçevesi onaylandı"
            return res
        else:
            try:
                name = U_NAMES[UFunc(c[0] & 0xFC)]
            except ValueError:
                name = f"bilinmeyen U 0x{c[0]:02X}"
            _f(fields, 2, raw, "apci", "Kontrol 1 (U fonksiyonu)", f"0x{c[0]:02X} → {name}")
            _f(fields, 3, raw, "apci", "Kontrol 2-4", "00 00 00", 3)
            res["kind"] = "U"
            res["summary"] = f"U çerçevesi: {name}"
            return res
        data = raw[6:]
        base = 6
        if len(data) < HEADER_LEN:
            raise ValueError("ASDU başlığı eksik")
        tid, vsq, cotb, oa = data[0], data[1], data[2], data[3]
        ca = struct.unpack_from("<H", data, 4)[0]
        spec = TYPES.get(tid)
        _f(fields, base, raw, "head", "Tip (TypeID)", f"{tid} = {spec.name + ' · ' + spec.desc if spec else 'bilinmeyen tip'}")
        n, sq = vsq & 0x7F, bool(vsq & 0x80)
        _f(fields, base + 1, raw, "head", "VSQ (değişken yapı niteleyici)", f"SQ={int(sq)} ({'ardışık IOA, tek adres' if sq else 'her nesnenin kendi IOA’sı var'}), nesne sayısı {n}")
        cot = cotb & 0x3F
        flags = (" · P/N=1 NEGATİF onay" if cotb & 0x40 else "") + (" · T=1 TEST" if cotb & 0x80 else "")
        _f(fields, base + 2, raw, "head", "İletim nedeni (COT)", f"{cot} = {cot_name(cot)}{flags}")
        _f(fields, base + 3, raw, "head", "Kaynak adres (OA)", f"{oa}" + (" (kullanılmıyor)" if oa == 0 else ""))
        _f(fields, base + 4, raw, "head", "Ortak adres (CA, 2 bayt LE)", f"{ca}" + (" = yayın (tüm istasyonlar)" if ca == 0xFFFF else ""), 2)
        res["summary"] += f" · {spec.name if spec else tid} COT {cot} CA {ca} · {n} nesne"
        if spec is None:
            return res
        esize, dec, _ = ELEMENTS[spec.element]
        off = HEADER_LEN
        base_ioa = None
        for i in range(n):
            if not sq or i == 0:
                if off + IOA_LEN > len(data):
                    raise ValueError("Veri bitti: IOA eksik")
                ioa = int.from_bytes(data[off:off + IOA_LEN], "little")
                base_ioa = ioa if base_ioa is None else base_ioa
                p = data[off:off + IOA_LEN]
                _f(fields, base + off, raw, "ioa", f"Nesne {i + 1}: IOA (3 bayt LE)",
                   f"{ioa}  (x.y.z = {p[2]}.{p[1]}.{p[0]})", IOA_LEN)
                off += IOA_LEN
            else:
                ioa = base_ioa + i
            lbl = f"Nesne {i + 1} (IOA {ioa}): " if n > 1 else ""
            if esize:
                if off + esize > len(data):
                    raise ValueError("Veri bitti: eleman eksik")
                io = InformationObject(ioa)
                dec(data[off:off + esize], io)
                v = value_text(tid, io)
                q = quality_text(tid, io.quality) if spec.category == "monitor" else ""
                _f(fields, base + off, raw, "elem", f"{lbl}{ELEMENT_DESC.get(spec.element, spec.element)}",
                   (v or "") + (f"  · kalite: {q}" if q else ("  · kalite: iyi" if spec.category == "monitor" else "")), esize)
                off += esize
            if spec.time:
                if off + TIME_LEN > len(data):
                    raise ValueError("Veri bitti: CP56Time2a eksik")
                _cp56(fields, base + off, raw, lbl)
                off += TIME_LEN
        if off < len(data):
            _f(fields, base + off, raw, "err", "Fazla bayt", "ASDU tanımına sığmayan baytlar", len(data) - off)
    except ValueError as e:
        res["error"] = str(e)
    return res
