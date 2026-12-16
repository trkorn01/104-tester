"""Masaüstü sürümü: web sunucusunu arka planda çalıştırır, sistem tepsisinde simge gösterir.

Kurulu exe bu modülle açılır. Tepsi menüsü: arayüzü aç, adresi kopyala, veri klasörü, çıkış.
Aynı anda tek kopya çalışır; ikinci açılışta mevcut arayüz tarayıcıda açılır.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from . import __version__

APP_NAME = "104 Tester"
MUTEX_NAME = "Global\\Tester104SingleInstance"  # kurulum programı da bunu denetler (AppMutex)
DEFAULT_PORT = 8104
PORT_RANGE = range(DEFAULT_PORT, DEFAULT_PORT + 10)


def _resource(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "tester104" / rel


def _is_ours(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/meta", timeout=1.5) as r:
            return "types" in json.loads(r.read().decode("utf-8"))
    except Exception:
        return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _single_instance() -> bool:
    """Windows adlandırılmış mutex; başka kopya varsa False."""
    if os.name != "nt":
        return True
    k32 = ctypes.windll.kernel32
    _single_instance.handle = k32.CreateMutexW(None, False, MUTEX_NAME)
    return k32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def _message(text: str) -> None:
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x40)
    else:
        print(text)


def _setup_logging(data_dir: Path) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    log = data_dir.parent / "104tester.log"
    # pencere modunda (konsolsuz exe) stdout/stderr yoktur
    if sys.stdout is None or sys.stderr is None:
        f = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or f
        sys.stderr = sys.stderr or f
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(log, encoding="utf-8")],
    )
    return log


def main() -> None:
    from .web.app import DATA_DIR, create_app

    if not _single_instance():
        try:  # çalışan kopyanın yazdığı port
            p = json.loads((DATA_DIR.parent / "instance.json").read_text(encoding="utf-8"))["port"]
            if _is_ours(p):
                webbrowser.open(f"http://127.0.0.1:{p}/")
                return
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for p in PORT_RANGE:
            if _is_ours(p):
                webbrowser.open(f"http://127.0.0.1:{p}/")
                return
        _message("104 Tester zaten çalışıyor (sistem tepsisine bakın).")
        return

    log_path = _setup_logging(DATA_DIR)
    port = next((p for p in PORT_RANGE if _port_free(p)), None)
    if port is None:
        _message(f"8104-{PORT_RANGE[-1]} portlarının hepsi dolu; 104 Tester başlatılamadı.")
        return
    url = f"http://127.0.0.1:{port}/"

    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_config=None, log_level="warning")
    server = uvicorn.Server(config)
    th = threading.Thread(target=server.run, name="web", daemon=True)
    th.start()
    for _ in range(100):  # sunucu hazır olana kadar en çok 10 s
        if server.started:
            break
        time.sleep(0.1)
    if not server.started:
        _message(f"Web sunucusu başlatılamadı. Ayrıntı: {log_path}")
        return
    logging.info("104 Tester %s başladı: %s", __version__, url)
    inst = DATA_DIR.parent / "instance.json"
    try:
        inst.write_text(json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")
    except OSError:
        pass

    if "--no-browser" not in sys.argv:
        webbrowser.open(url)

    import pystray
    from PIL import Image

    def open_ui(icon=None, item=None):
        webbrowser.open(url)

    def copy_url(icon, item):
        try:
            subprocess.run(["clip"], input=url.encode("utf-16-le"), check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            pass

    def open_data(icon, item):
        os.startfile(DATA_DIR.parent) if os.name == "nt" else None  # noqa: B018

    def quit_app(icon, item):
        server.should_exit = True
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Arayüzü aç", open_ui, default=True),
        pystray.MenuItem(f"Adres: {url}", copy_url),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Ayar ve kayıt klasörü", open_data),
        pystray.MenuItem(f"Sürüm {__version__}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Çıkış", quit_app),
    )
    icon = pystray.Icon("tester104", Image.open(_resource("assets/tray.png")), f"{APP_NAME} — {url}", menu)
    icon.run()  # çıkışa kadar bekler
    server.should_exit = True
    th.join(timeout=5)
    try:
        inst.unlink()
    except OSError:
        pass


if __name__ == "__main__":
    main()
