"""CP56Time2a — IEC 60870-5-4 7 baytlık zaman etiketi."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

SIZE = 7


@dataclass
class CP56Time2a:
    dt: datetime | None
    invalid: bool = False  # IV biti (dakika baytı, bit 7)
    summer: bool = False  # SU biti (saat baytı, bit 7)
    raw: bytes | None = None  # çözümlenemeyen tarihlerde ham veri

    @classmethod
    def now(cls) -> "CP56Time2a":
        return cls(datetime.now())

    def encode(self) -> bytes:
        if self.dt is None:
            if self.raw is not None and len(self.raw) == SIZE:
                return self.raw
            raise ValueError("CP56Time2a: tarih yok")
        d = self.dt
        ms = d.second * 1000 + d.microsecond // 1000
        return bytes(
            [
                ms & 0xFF,
                (ms >> 8) & 0xFF,
                (d.minute & 0x3F) | (0x80 if self.invalid else 0),
                (d.hour & 0x1F) | (0x80 if self.summer else 0),
                (d.day & 0x1F) | ((d.isoweekday() & 0x07) << 5),
                d.month & 0x0F,
                d.year % 100,
            ]
        )

    @classmethod
    def decode(cls, b: bytes) -> "CP56Time2a":
        if len(b) != SIZE:
            raise ValueError(f"CP56Time2a 7 bayt olmalı, gelen {len(b)}")
        ms = b[0] | (b[1] << 8)
        invalid = bool(b[2] & 0x80)
        summer = bool(b[3] & 0x80)
        try:
            dt = datetime(
                2000 + (b[6] & 0x7F),
                b[5] & 0x0F,
                b[4] & 0x1F,
                b[3] & 0x1F,
                b[2] & 0x3F,
                ms // 1000,
                (ms % 1000) * 1000,
            )
        except ValueError:
            dt = None
        return cls(dt, invalid, summer, bytes(b))

    def __str__(self) -> str:
        if self.dt is None:
            text = "GEÇERSİZ-TARİH(" + (self.raw.hex(" ") if self.raw else "?") + ")"
        else:
            text = self.dt.strftime("%Y-%m-%d %H:%M:%S.") + f"{self.dt.microsecond // 1000:03d}"
        if self.invalid:
            text += " IV"
        if self.summer:
            text += " SU"
        return text
