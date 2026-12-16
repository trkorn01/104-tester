"""logo.svg'nin Pillow ile çizilmiş karşılığı: packaging/icon.ico ve tester104/assets/tray.png üretir.

Çalıştırma: python packaging/make_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
S = 1024  # çizim ölçeği; 64'lük SVG koordinatları x16
K = S / 64


def P(*xy):
    return [v * K for v in xy]


def font(size: float):
    for name in ("seguibl.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, int(size))
        except OSError:
            continue
    return ImageFont.load_default()


def draw() -> Image.Image:
    # degrade zemin
    grad = Image.new("RGB", (S, S))
    gd = ImageDraw.Draw(grad)
    a, b = (0x3B, 0x93, 0xFF), (0x0B, 0x4A, 0xA8)
    for i in range(2 * S):
        t = i / (2 * S - 1)
        c = tuple(int(a[j] + (b[j] - a[j]) * t) for j in range(3))
        gd.line([(i, 0), (0, i)], fill=c, width=2)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(P(2, 2, 62, 62), radius=14 * K, fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    w = int(3.2 * K)
    white, wave = (255, 255, 255, 255), (0xA9, 0xD4, 0xFF, 255)
    # direk
    d.line(P(14, 56, 22, 16, 30, 56), fill=white, width=w, joint="curve")
    for seg in ((10, 25, 34, 25), (13, 34, 31, 34), (16.5, 42, 27.5, 52), (27.5, 42, 16.5, 52)):
        d.line(P(*seg), fill=white, width=w)
    for x, y in ((14, 56), (30, 56), (10, 25), (34, 25), (13, 34), (31, 34)):
        r = w / 2
        d.ellipse([x * K - r, y * K - r, x * K + r, y * K + r], fill=white)
    d.ellipse(P(19, 11, 25, 17), fill=white)
    # sinyal dalgaları
    d.arc(P(12, 4, 32, 24), start=-50, end=50, fill=wave, width=w)
    d.arc(P(5, -3, 39, 31), start=-45, end=45, fill=wave, width=w)
    # 104
    f = font(15 * K)
    d.text((47 * K, 55 * K), "104", font=f, fill=white, anchor="ms")
    return img


def main() -> None:
    img = draw()
    ico = ROOT / "packaging" / "icon.ico"
    img.save(ico, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    assets = ROOT / "tester104" / "assets"
    assets.mkdir(exist_ok=True)
    img.resize((256, 256), Image.LANCZOS).save(assets / "tray.png")
    print("yazıldı:", ico, assets / "tray.png")


if __name__ == "__main__":
    main()
