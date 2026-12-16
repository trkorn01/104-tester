"""Çalıştırma: python -m tester104 [--port 8104] [--no-browser]"""
import argparse
import threading
import webbrowser

import uvicorn


def main() -> None:
    ap = argparse.ArgumentParser(description="104 Tester web arayüzü")
    ap.add_argument("--host", default="127.0.0.1", help="Web arayüzü adresi (varsayılan 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8104, help="Web arayüzü portu (varsayılan 8104)")
    ap.add_argument("--no-browser", action="store_true", help="Tarayıcıyı otomatik açma")
    ap.add_argument("--tray", action="store_true", help="Sistem tepsisi simgesiyle çalış (masaüstü sürümü)")
    args = ap.parse_args()
    if args.tray:
        from .tray import main as tray_main
        tray_main()
        return

    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}/"
    print(f"104 Tester: {url}")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run("tester104.web.app:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
