"""Kullanıcı girişini (JSON / form) tipe uygun Python değerine çevirir."""
from __future__ import annotations

from typing import Any

from .asdu import base_type

_TRUE = {"1", "true", "on", "yes", "evet"}
_FALSE = {"0", "false", "off", "no", "hayır", "hayir"}


def _to_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    s = str(v).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    raise ValueError(f"Mantıksal değer bekleniyordu: {v!r}")


def _to_int(v: Any) -> int:
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).strip().lower()
    return int(s, 16) if s.startswith("0x") else int(float(s))


def _to_float(v: Any) -> float:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    return float(str(v).strip().replace(",", "."))


def coerce_value(type_id: int, v: Any) -> Any:
    """Tip numarasına göre değeri doğrular ve dönüştürür. Hata: ValueError."""
    t = base_type(type_id)
    if t in (1, 45):
        return _to_bool(v)
    if t in (3, 46, 47):
        i = _to_int(v)
        if not 0 <= i <= 3:
            raise ValueError("Değer 0..3 olmalı")
        return i
    if t == 5:
        i = _to_int(v)
        if not -64 <= i <= 63:
            raise ValueError("Kademe değeri -64..63 olmalı")
        return i
    if t in (7, 51):
        return _to_int(v) & 0xFFFFFFFF
    if t in (9, 21, 48, 110):
        f = _to_float(v)
        if not -1.0 <= f < 1.0:
            raise ValueError("Normalize değer -1.0 ≤ x < 1.0 olmalı")
        return f
    if t in (11, 49, 111):
        i = _to_int(v)
        if not -32768 <= i <= 32767:
            raise ValueError("Ölçekli değer -32768..32767 olmalı")
        return i
    if t in (13, 50, 112):
        return _to_float(v)
    if t == 15:
        i = _to_int(v)
        if not -(2**31) <= i < 2**31:
            raise ValueError("Sayaç değeri 32 bit işaretli olmalı")
        return i
    if t in (70, 100, 101, 105, 113):
        i = _to_int(v)
        if not 0 <= i <= 255:
            raise ValueError("Niteleyici 0..255 olmalı")
        return i
    return v


def json_value(v: Any) -> Any:
    """JSON'a güvenli çevrim (NaN/inf metin olur)."""
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return str(v)
    return v
