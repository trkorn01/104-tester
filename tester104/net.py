"""Ağ teşhis yardımcıları: ping ve TCP port testi."""
from __future__ import annotations

import asyncio
import re
import sys
import time

# Seçenek enjeksiyonunu önlemek için: '-' ile başlayamaz, yalnızca ad/IP karakterleri
_HOST_RE = re.compile(r"^[A-Za-z0-9_.:\[\]%][A-Za-z0-9_.:\-\[\]%]{0,252}$")
_TIME_RE = re.compile(r"[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", re.IGNORECASE)


def check_host(host: str) -> str:
    host = (host or "").strip()
    if not _HOST_RE.match(host):
        raise ValueError(f"Geçersiz adres: {host!r}")
    return host


def _decode(b: bytes) -> str:
    if sys.platform == "win32":
        try:
            return b.decode("oem")
        except (LookupError, UnicodeDecodeError):
            pass
    return b.decode("utf-8", errors="replace")


async def ping(host: str, count: int = 4, timeout_ms: int = 1000) -> dict:
    host = check_host(host)
    if not 1 <= count <= 20:
        raise ValueError("Ping sayısı 1..20 olmalı")
    timeout_ms = max(100, min(int(timeout_ms), 10000))
    if sys.platform == "win32":
        args = ["ping", "-n", str(count), "-w", str(timeout_ms), host]
    else:
        args = ["ping", "-c", str(count), "-W", str(max(1, timeout_ms // 1000)), host]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    except FileNotFoundError as e:
        raise RuntimeError("ping komutu bulunamadı") from e
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), count * (timeout_ms / 1000 + 1) + 5)
    except asyncio.TimeoutError:
        proc.kill()
        raise RuntimeError("ping zaman aşımına uğradı") from None
    text = _decode(out)
    reply_lines = [ln for ln in text.splitlines() if "ttl=" in ln.lower()]
    times = []
    for ln in reply_lines:
        m = _TIME_RE.search(ln)
        if m:
            times.append(float(m.group(1).replace(",", ".")))
    received = len(reply_lines)
    return {
        "host": host, "sent": count, "received": received,
        "loss": round(100 * (count - received) / count),
        "min": min(times) if times else None,
        "avg": round(sum(times) / len(times), 1) if times else None,
        "max": max(times) if times else None,
        "ok": received > 0,
        "output": text.strip(),
    }


async def port_check(host: str, port: int, timeout: float = 3.0) -> dict:
    host = check_host(host)
    if not 1 <= port <= 65535:
        raise ValueError("Port 1..65535 olmalı")
    t0 = time.perf_counter()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except asyncio.TimeoutError:
        return {"host": host, "port": port, "open": False, "ms": None,
                "error": f"{timeout:g} s içinde yanıt yok (filtrelenmiş olabilir)"}
    except OSError as e:
        return {"host": host, "port": port, "open": False, "ms": None, "error": e.strerror or str(e)}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    writer.close()
    try:
        await writer.wait_closed()
    except OSError:
        pass
    return {"host": host, "port": port, "open": True, "ms": ms, "error": ""}
