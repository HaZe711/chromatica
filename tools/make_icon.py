"""Рисует иконку Chromatica: chromatica.ico (ярлык) и web/icon.png (вкладка браузера).

Запуск: uv run --with pillow python tools/make_icon.py
"""

import colorsys
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SIZE = 1024  # рисуем крупно и уменьшаем — так края гладкие
SEGMENTS = 12
GAP = 7  # градусов между дугами


def hue(i: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb((0.72 + i) % 1.0, 0.78, 1.0)  # от фиолетового, как акцент интерфейса
    return int(r * 255), int(g * 255), int(b * 255)


def render() -> Image.Image:
    s = SIZE
    image = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Фон: тёмный скруглённый квадрат с лёгким градиентом сверху вниз.
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((16, 16, s - 16, s - 16), radius=220, fill=255)
    gradient = Image.new("RGBA", (s, s))
    top, bottom = (28, 30, 42), (10, 11, 16)
    for y in range(s):
        t = y / (s - 1)
        ImageDraw.Draw(gradient).line((0, y, s, y), fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
    image.paste(gradient, (0, 0), mask)

    # Кольцо из цветных дуг — как лента по кругу.
    ring = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ring)
    c, radius, width = s / 2, s * 0.33, int(s * 0.1)
    box = (c - radius, c - radius, c + radius, c + radius)
    for i in range(SEGMENTS):
        start = -90 + i * 360 / SEGMENTS + GAP / 2
        end = start + 360 / SEGMENTS - GAP
        draw.arc(box, start, end, fill=hue(i / SEGMENTS) + (255,), width=width)

    # Свечение под кольцом и точкой.
    dot = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    r = s * 0.085
    ImageDraw.Draw(dot).ellipse((c - r, c - r, c + r, c + r), fill=(255, 255, 255, 255))
    glow = Image.alpha_composite(ring, dot).filter(ImageFilter.GaussianBlur(s * 0.035))
    glow.putalpha(glow.getchannel("A").point(lambda a: int(a * 0.85)))
    image = Image.alpha_composite(image, Image.composite(glow, Image.new("RGBA", (s, s)), mask))
    halo = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    hr = s * 0.16
    ImageDraw.Draw(halo).ellipse((c - hr, c - hr, c + hr, c + hr), fill=(139, 123, 255, 150))
    image = Image.alpha_composite(image, halo.filter(ImageFilter.GaussianBlur(s * 0.05)))
    image = Image.alpha_composite(image, ring)
    image = Image.alpha_composite(image, dot)

    # Всё, что вылезло за скруглённый квадрат (свечение), обрезаем.
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    return image


def main() -> None:
    image = render()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    image.resize((256, 256), Image.LANCZOS).save(ROOT / "chromatica.ico", sizes=[(n, n) for n in sizes])
    image.resize((128, 128), Image.LANCZOS).save(ROOT / "web" / "icon.png")
    print("chromatica.ico, web/icon.png")


if __name__ == "__main__":
    main()
