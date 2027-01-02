"""Puts a plain picture of keys or a widget on a stage for the store.

The background takes the colour of the plugin. The first picture of a plugin
introduces it with icon, name and summary, every other one says what it shows.
The picture itself is only scaled, never changed.
"""

from __future__ import annotations

import colorsys
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

WHITE, SOFT, DARK = (255, 255, 255), (196, 200, 212), (11, 12, 17)


@lru_cache
def _file(style: str) -> str:
    return subprocess.run(["fc-match", "-f", "%{file}", f"Noto Sans:style={style}"],
                          capture_output=True, text=True, check=True).stdout


def font(size: float, style: str = "Regular") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(_file(style), round(size))


def mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def parse(colour: str) -> tuple[int, int, int] | None:
    text = (colour or "").lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4)) if len(text) == 6 else None


def main_colour(picture: Image.Image) -> tuple[int, int, int]:
    """The most common strong colour, for plugins that name none."""
    small = picture.convert("RGB").resize((96, 48)).quantize(24).convert("RGB")
    rated = [(count ** 0.5 * (max(c) - min(c)), c) for count, c in small.getcolors(96 * 48)]
    return max(rated)[1]


def readable(colour) -> tuple[int, int, int]:
    """The same hue, light enough for text and lines on a dark ground."""
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in colour))
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, max(l, 0.8), s))


def wrap(text: str, face, width: float) -> list[str]:
    lines = [""]
    for word in text.split():
        attempt = f"{lines[-1]} {word}".strip()
        if face.getlength(attempt) <= width or not lines[-1]:
            lines[-1] = attempt
        else:
            lines.append(word)
    return lines


def fitting(text: str, width: float, sizes, style: str, most: int):
    """The largest size at which the text stays within ``most`` lines."""
    for size in sizes:
        face = font(size, style)
        lines = wrap(text, face, width)
        if len(lines) <= most and all(face.getlength(line) <= width for line in lines):
            break
    return face, lines[:most]


def _ground(size, accent, centre) -> Image.Image:
    w, h = size
    low = (w // 8, h // 8)
    across = Image.linear_gradient("L").rotate(90).resize(low)
    down = Image.linear_gradient("L").resize(low)
    ground = Image.composite(Image.new("RGB", low, mix(DARK, accent, 0.10)),
                             Image.new("RGB", low, mix(DARK, accent, 0.34)),
                             Image.blend(across, down, 0.5))
    glow = Image.new("L", low, 0)
    x, y, r = centre[0] // 8, centre[1] // 8, h // 14
    ImageDraw.Draw(glow).ellipse((x - r * 3, y - r * 2.4, x + r * 3, y + r * 2.4), fill=130)
    glow = glow.filter(ImageFilter.GaussianBlur(h // 32))
    ground = Image.composite(Image.new("RGB", low, mix(DARK, accent, 0.85)), ground, glow)
    ground = ground.resize(size, Image.BICUBIC)
    # The two slashes of the name, large and barely visible.
    marks = Image.new("L", size, 0)
    pen = ImageDraw.Draw(marks)
    for left in (0.02, 0.17):
        pen.polygon([(w * (left + 0.19), -10), (w * (left + 0.27), -10), (w * (left + 0.08), h + 10),
                     (w * left, h + 10)], fill=13)
    return Image.composite(Image.new("RGB", size, WHITE), ground, marks)


def _place(stage: Image.Image, picture: Image.Image, box, unit: float) -> None:
    """Centres the picture in ``box``, in a housing with a shadow."""
    rim = round(13 * unit)
    room = (box[2] - box[0] - 2 * rim, box[3] - box[1] - 2 * rim)
    scale = min(room[0] / picture.width, room[1] / picture.height)
    size = (round(picture.width * scale), round(picture.height * scale))
    inner = picture.convert("RGB").resize(size, Image.LANCZOS)
    outer = (size[0] + 2 * rim, size[1] + 2 * rim)
    x = (box[0] + box[2] - outer[0]) // 2
    y = (box[1] + box[3] - outer[1]) // 2
    round_outer, round_inner = round(30 * unit), round(18 * unit)

    shadow = Image.new("L", stage.size, 0)
    ImageDraw.Draw(shadow).rounded_rectangle(
        (x, y + round(20 * unit), x + outer[0], y + outer[1] + round(20 * unit)), round_outer, fill=190)
    shadow = shadow.filter(ImageFilter.GaussianBlur(26 * unit))
    stage.paste((0, 0, 0), (0, 0), shadow)

    def mask(measure, radius):
        big = Image.new("L", (measure[0] * 3, measure[1] * 3), 0)
        ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * 3, fill=255)
        return big.resize(measure, Image.LANCZOS)

    shade = Image.linear_gradient("L").resize(outer)
    body = Image.composite(Image.new("RGB", outer, (22, 23, 28)), Image.new("RGB", outer, (62, 64, 74)), shade)
    whole = mask(outer, round_outer)
    line = max(1, round(1.5 * unit))
    core = Image.new("L", outer, 0)
    core.paste(mask((outer[0] - 2 * line, outer[1] - 2 * line), round_outer - line), (line, line))
    edge = ImageChops.subtract(whole, core)
    body.paste(Image.composite(Image.new("RGB", outer, (48, 50, 58)), Image.new("RGB", outer, (128, 132, 146)),
                               shade), (0, 0), edge)
    body.paste(inner, (rim, rim), mask(size, round_inner))
    stage.paste(body, (x, y), whole)


def _brand(pen, x, y, size, brand, accent, anchor="ls") -> None:
    first, second = brand.split("//")
    face = font(size, "Bold")
    if anchor == "rs":
        x -= face.getlength(first + "//" + second)
    for text, colour in ((first, SOFT), ("//", accent), (second, SOFT)):
        pen.text((x, y), text, font=face, fill=colour, anchor="ls")
        x += face.getlength(text)


def stage(picture: Image.Image, *, name: str, summary: str, heading: str, accent: str, brand: str,
          icon: Path | None = None, size: tuple[int, int] = (1600, 800)) -> Image.Image:
    """``heading`` is empty for the first picture, which introduces the plugin."""
    w, h = size
    unit = h / 800
    colour = parse(accent) or main_colour(picture)
    light = readable(colour)
    edge = round(64 * unit)
    badge = None
    if icon and icon.is_file():
        badge = Image.open(icon).convert("RGBA")
    # Tall or square pictures stand beside the text, wide ones below it.
    beside = picture.width / picture.height < 1.75
    title = heading or name

    if beside:
        column = round(w * 0.35)
        box = (edge + column + round(20 * unit), round(46 * unit), w - round(50 * unit), h - round(54 * unit))
    else:
        column = w - 2 * edge
        box = (edge, round((212 if not heading else 158) * unit), w - edge, h - round(66 * unit))
    canvas = _ground(size, colour, ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2))
    _place(canvas, picture, box, unit)
    pen = ImageDraw.Draw(canvas)

    def paste_badge(x, y, measure):
        if badge is not None:
            small = badge.resize((measure, measure), Image.LANCZOS)
            canvas.paste(small, (round(x), round(y)), small)
            return measure
        return 0

    if beside:
        big, lines = fitting(title, column, [s * unit for s in (76, 68, 60, 52, 46, 40, 34)], "Bold", 2)
        small, text = fitting("" if heading else summary, column, [s * unit for s in (29, 27, 25, 23)],
                              "Regular", 7)
        text = [t for t in text if t]
        step, under = big.size * 1.14, small.size * 1.42
        mark = round((96 if not heading else 52) * unit)
        total = mark + 30 * unit + len(lines) * step + (22 * unit + len(text) * under if text else 0)
        y = (h - total) / 2 - 10 * unit
        used = paste_badge(edge, y, mark)
        if heading:
            pen.text((edge + used + (16 * unit if used else 0), y + mark / 2), name,
                     font=font(27 * unit, "SemiBold"), fill=light, anchor="lm")
        y += mark + 30 * unit
        for line in lines:
            pen.text((edge, y + big.size), line, font=big, fill=WHITE, anchor="ls")
            y += step
        y += 22 * unit
        for line in text:
            pen.text((edge, y + small.size), line, font=small, fill=SOFT, anchor="ls")
            y += under
        _brand(pen, edge, h - 42 * unit, 20 * unit, brand, light)
    else:
        mark = round((116 if not heading else 64) * unit)
        top = round(50 * unit)
        used = paste_badge(edge, top, mark)
        x = edge + used + (28 * unit if used else 0)
        room = w - edge - x
        if heading:
            big, lines = fitting(title, room * 0.7, [s * unit for s in (50, 44, 38, 32)], "Bold", 1)
            pen.text((x, top + mark / 2), lines[0], font=big, fill=WHITE, anchor="lm")
            pen.text((w - edge, top + mark / 2), name, font=font(26 * unit, "SemiBold"), fill=light,
                     anchor="rm")
        else:
            big, lines = fitting(title, room, [s * unit for s in (58, 50, 42)], "Bold", 1)
            small, text = fitting(summary, room, [s * unit for s in (26, 24, 22, 20)], "Regular", 2)
            text = [line for line in text if line]
            if text:
                pen.text((x, top + big.size * 0.82), lines[0], font=big, fill=WHITE, anchor="ls")
            else:
                pen.text((x, top + mark / 2), lines[0], font=big, fill=WHITE, anchor="lm")
            y = top + big.size * 0.82 + small.size * 1.6
            for line in text:
                pen.text((x, y), line, font=small, fill=SOFT, anchor="ls")
                y += small.size * 1.38
        _brand(pen, w - edge, h - 26 * unit, 18 * unit, brand, light, "rs")
    return canvas
