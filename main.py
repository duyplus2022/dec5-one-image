#!/usr/bin/env python3
"""One-day world news in one image: Saturday 5 December 2026.

Draws a 1024x1024 PNG news poster with pure-stdlib Python. The picture is
rendered from vector shapes and a built-in 5x7 bitmap font (no external
assets, no network, no randomness, no timestamps), so two runs produce
byte-identical output.

Usage:
    MAKEFUN_OUTPUT_DIR=out python3 main.py   # writes out/entry.png
    python3 main.py                          # writes /output/entry.png
"""

import math
import os
import struct
import zlib
from pathlib import Path

# ---------------------------------------------------------------- canvas ---

W, H = 1024, 1024
SS = 2  # supersampling factor: draw at 2048, downsample to 1024
CW, CH = W * SS, H * SS

BG = (12, 26, 46)
PANEL = (21, 42, 69)
BORDER = (42, 74, 110)
WHITE = (238, 242, 246)
MUTED = (186, 198, 212)
GOLD = (242, 183, 5)
RED = (229, 72, 77)
ORANGE = (247, 107, 21)
BLUE = (62, 155, 255)
GREEN = (70, 167, 88)
TEAL = (18, 165, 148)


class Canvas:
    """RGB canvas at supersampled resolution; all coords in final pixels."""

    def __init__(self, w, h, ss, bg):
        self.w, self.h, self.ss = w * ss, h * ss, ss
        self.buf = bytearray(self.w * self.h * 3)
        self.fill_rect(0, 0, w, h, bg)

    def _px(self, x, y):
        return (int(y) * self.w + int(x)) * 3

    def fill_rect(self, x, y, w, h, color):
        x0, y0 = int(x * self.ss), int(y * self.ss)
        x1, y1 = int((x + w) * self.ss), int((y + h) * self.ss)
        x0 = max(x0, 0)
        y0 = max(y0, 0)
        x1 = min(x1, self.w)
        y1 = min(y1, self.h)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1 - x0)
        stride = self.w * 3
        for yy in range(y0, y1):
            base = yy * stride + x0 * 3
            self.buf[base:base + len(row)] = row

    def rect_outline(self, x, y, w, h, color, t=2):
        self.fill_rect(x, y, w, t, color)
        self.fill_rect(x, y + h - t, w, t, color)
        self.fill_rect(x, y, t, h, color)
        self.fill_rect(x + w - t, y, t, h, color)

    def fill_circle(self, cx, cy, r, color):
        cx, cy, r = cx * self.ss, cy * self.ss, r * self.ss
        r2 = r * r
        for dy in range(-int(r), int(r) + 1):
            dx = int(math.sqrt(max(r2 - dy * dy, 0)))
            self.fill_rect((cx - dx) / self.ss, (cy + dy) / self.ss,
                           (2 * dx) / self.ss, 1 / self.ss, color)

    def circle_outline(self, cx, cy, r, color, t=2):
        cx, cy, r = cx * self.ss, cy * self.ss, r * self.ss
        steps = max(48, int(2 * math.pi * r / 3))
        for i in range(steps):
            a = 2 * math.pi * i / steps
            self.fill_rect((cx + r * math.cos(a)) / self.ss,
                           (cy + r * math.sin(a)) / self.ss,
                           t / self.ss, t / self.ss, color)

    def ellipse_outline(self, cx, cy, rx, ry, rot, color, t=2):
        cx, cy = cx * self.ss, cy * self.ss
        rx, ry = rx * self.ss, ry * self.ss
        steps = max(64, int(2 * math.pi * max(rx, ry) / 3))
        co, si = math.cos(rot), math.sin(rot)
        for i in range(steps):
            a = 2 * math.pi * i / steps
            ex, ey = rx * math.cos(a), ry * math.sin(a)
            px, py = cx + ex * co - ey * si, cy + ex * si + ey * co
            self.fill_rect(px / self.ss, py / self.ss, t / self.ss, t / self.ss, color)

    def line(self, x0, y0, x1, y1, color, t=2):
        n = int(max(abs(x1 - x0), abs(y1 - y0)) * self.ss) + 1
        for i in range(n + 1):
            f = i / max(n, 1)
            self.fill_rect(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f,
                           t / self.ss, t / self.ss, color)

    def fill_triangle(self, p0, p1, p2, color):
        (x0, y0), (x1, y1), (x2, y2) = p0, p1, p2
        ys = sorted([y0, y1, y2])
        for y in range(int(ys[0]), int(ys[2]) + 1):
            xs = []
            for (ax, ay), (bx, by) in ((p0, p1), (p1, p2), (p2, p0)):
                if ay == by:
                    continue
                if min(ay, by) <= y < max(ay, by):
                    xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
            if len(xs) >= 2:
                xa, xb = min(xs), max(xs)
                self.fill_rect(xa, y, xb - xa + 1, 1, color)

    def downsample(self):
        out = bytearray(W * H * 3)
        src = self.buf
        sw = self.w
        for oy in range(H):
            r0 = (oy * 2) * sw * 3
            r1 = r0 + sw * 3
            for ox in range(W):
                i00 = r0 + ox * 6
                i01 = i00 + 3
                i10 = r1 + ox * 6
                i11 = i10 + 3
                o = (oy * W + ox) * 3
                out[o] = (src[i00] + src[i01] + src[i10] + src[i11] + 2) // 4
                out[o + 1] = (src[i00 + 1] + src[i01 + 1] + src[i10 + 1] + src[i11 + 1] + 2) // 4
                out[o + 2] = (src[i00 + 2] + src[i01 + 2] + src[i10 + 2] + src[i11 + 2] + 2) // 4
        return bytes(out)


# ------------------------------------------------------------------ font ---

# 5x7 bitmap font, '#' = on. All poster text is uppercase.
_GLYPHS = {
    'A': ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    'B': ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    'C': ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    'D': ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    'E': ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    'F': ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    'G': ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    'H': ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    'I': ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    'J': ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    'K': ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    'L': ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    'M': ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    'N': ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    'O': ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    'P': ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    'Q': ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    'R': ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    'S': ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    'T': ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    'U': ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    'V': ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    'W': ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    'X': ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    'Y': ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    'Z': ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    '0': ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    '1': ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    '2': ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    '3': ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    '4': ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    '5': ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    '6': ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    '7': ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    '8': ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    '9': ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    ' ': ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    '.': ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ',': ("00000", "00000", "00000", "00000", "01100", "00100", "01000"),
    "'": ("00100", "00100", "01000", "00000", "00000", "00000", "00000"),
    ':': ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    ';': ("00000", "01100", "01100", "00000", "01100", "00100", "01000"),
    '-': ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    '/': ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    '(': ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ')': ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    '&': ("01100", "10010", "10100", "01000", "10101", "10010", "01101"),
    '%': ("11001", "11010", "00010", "00100", "01000", "01011", "10011"),
    '+': ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    '!': ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    '?': ("01110", "10001", "00001", "00110", "00100", "00000", "00100"),
    '"': ("01010", "01010", "00000", "00000", "00000", "00000", "00000"),
    '\u2022': ("00000", "00000", "01100", "01100", "01100", "00000", "00000"),
}

CHAR_W, CHAR_H = 6, 7  # glyph cell incl. 1px spacing


def text_width(text, scale):
    return len(text) * CHAR_W * scale - scale


def draw_text(cv, text, x, y, scale, color, align="left"):
    w = text_width(text, scale)
    if align == "center":
        x = x - w // 2
    elif align == "right":
        x = x - w
    for ci, ch in enumerate(text):
        glyph = _GLYPHS.get(ch)
        if glyph is None:
            raise ValueError("no glyph for character: %r" % ch)
        cx = x + ci * CHAR_W * scale
        for row, bits in enumerate(glyph):
            for col, bit in enumerate(bits):
                if bit == '1':
                    cv.fill_rect(cx + col * scale, y + row * scale,
                                 scale, scale, color)
    return w


def wrap_text(text, scale, max_width):
    """Greedy word wrap; returns a list of lines fitting max_width."""
    lines, cur = [], ""
    for word in text.split(" "):
        trial = word if not cur else cur + " " + word
        if text_width(trial, scale) <= max_width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


# ----------------------------------------------------------------- icons ---

def icon_atom(cv, cx, cy, r, color):
    """Nuclear / blast mark: three orbit ellipses, nucleus, burst rays."""
    cv.ellipse_outline(cx, cy, r, r * 0.42, 0.0, color, 3)
    cv.ellipse_outline(cx, cy, r, r * 0.42, math.pi / 3, color, 3)
    cv.ellipse_outline(cx, cy, r, r * 0.42, -math.pi / 3, color, 3)
    cv.fill_circle(cx, cy, r * 0.16, color)
    for i in range(8):
        a = math.pi * i / 4 + math.pi / 8
        x0, y0 = cx + math.cos(a) * r * 1.12, cy + math.sin(a) * r * 1.12
        x1, y1 = cx + math.cos(a) * r * 1.38, cy + math.sin(a) * r * 1.38
        cv.line(x0, y0, x1, y1, color, 3)


def icon_warning(cv, cx, cy, s, color):
    """Warning triangle with exclamation mark."""
    cv.fill_triangle((cx, cy - s), (cx - s, cy + s * 0.8), (cx + s, cy + s * 0.8), color)
    cv.fill_triangle((cx, cy - s * 0.62), (cx - s * 0.66, cy + s * 0.52),
                     (cx + s * 0.66, cy + s * 0.52), PANEL)
    cv.fill_rect(cx - s * 0.07, cy - s * 0.34, s * 0.14, s * 0.5, color)
    cv.fill_rect(cx - s * 0.07, cy + s * 0.28, s * 0.14, s * 0.14, color)


def icon_scales(cv, cx, cy, s, color):
    """Scales of justice."""
    cv.fill_rect(cx - 2, cy - s, 4, 2 * s, color)              # post
    cv.fill_rect(cx - s, cy - s + 6, 2 * s, 4, color)          # beam
    cv.fill_rect(cx - s * 0.72, cy + s - 6, 2 * s * 0.72, 4, color)  # base
    cv.line(cx - s + 8, cy - s + 10, cx - s + 22, cy - s + 34, color, 2)
    cv.line(cx - s + 8, cy - s + 10, cx - s - 6, cy - s + 34, color, 2)
    cv.line(cx + s - 8, cy - s + 10, cx + s - 22, cy - s + 34, color, 2)
    cv.line(cx + s - 8, cy - s + 10, cx + s + 6, cy - s + 34, color, 2)
    cv.fill_triangle((cx - s - 8, cy - s + 34), (cx - s + 24, cy - s + 34),
                     (cx - s + 8, cy - s + 52), color)
    cv.fill_triangle((cx + s - 24, cy - s + 34), (cx + s + 8, cy - s + 34),
                     (cx + s - 8, cy - s + 52), color)


def icon_chart(cv, cx, cy, s, color):
    """Falling bar chart with a down arrow."""
    bars = [0.95, 0.7, 0.85, 0.45]
    bw = s * 0.34
    gap = s * 0.12
    x = cx - s + 4
    for b in bars:
        bh = s * 2 * b
        cv.fill_rect(x, cy + s - bh, bw, bh, color)
        x += bw + gap
    cv.line(cx - s, cy - s - 6, cx + s, cy + s * 0.1, color, 3)
    cv.line(cx + s, cy + s * 0.1, cx + s - 16, cy + s * 0.1 - 2, color, 3)
    cv.line(cx + s, cy + s * 0.1, cx + s - 2, cy + s * 0.1 - 16, color, 3)


def icon_globe(cv, cx, cy, r, color):
    """Globe with meridians, plus a small star marker."""
    cv.circle_outline(cx, cy, r, color, 3)
    cv.ellipse_outline(cx, cy, r * 0.45, r, 0.0, color, 2)
    cv.line(cx - r, cy, cx + r, cy, color, 2)
    cv.line(cx - r * 0.86, cy - r * 0.5, cx + r * 0.86, cy - r * 0.5, color, 2)
    cv.line(cx - r * 0.86, cy + r * 0.5, cx + r * 0.86, cy + r * 0.5, color, 2)
    sx, sy = cx + r * 0.52, cy - r * 0.55
    cv.fill_rect(sx - 2, sy - 8, 4, 16, color)
    cv.fill_rect(sx - 8, sy - 2, 16, 4, color)


# ---------------------------------------------------------------- layout ---

def tag_chip(cv, text, x_right, y, color):
    tw = text_width(text, 2)
    pad = 12
    cv.fill_rect(x_right - tw - 2 * pad, y, tw + 2 * pad, 26, color)
    draw_text(cv, text, x_right - tw - pad, y + 6, 2, WHITE)


def hero_tile(cv, x, y, w, h):
    cv.fill_rect(x, y, w, h, PANEL)
    cv.rect_outline(x, y, w, h, BORDER, 2)
    cv.fill_rect(x, y, 8, h, RED)
    icon_atom(cv, x + 118, y + h // 2 + 6, 52, RED)
    tag_chip(cv, "RUSSIA", x + w - 20, y + 18, RED)
    hx = x + 210
    hw = x + w - 24 - hx
    lines = wrap_text("BLAST KILLS 5 AT RUSSIA'S NUCLEAR ARMS CENTRE", 6, hw)
    ly = y + 30
    for ln in lines:
        draw_text(cv, ln, hx, ly, 6, WHITE)
        ly += 46
    sub = wrap_text("EXPLOSION AT THE SAROV RESEARCH SITE; OFFICIALS SAY NO RADIATION LEAKED.",
                    3, hw)
    ly += 8
    for ln in sub:
        draw_text(cv, ln, hx, ly, 3, MUTED)
        ly += 26


def grid_tile(cv, x, y, w, h, tag, color, headline, sub, icon):
    cv.fill_rect(x, y, w, h, PANEL)
    cv.rect_outline(x, y, w, h, BORDER, 2)
    cv.fill_rect(x, y, 8, h, color)
    icon(cv, x + 54, y + 52, 34, color)
    tag_chip(cv, tag, x + w - 18, y + 16, color)
    lines = wrap_text(headline, 5, w - 40)
    ly = y + 92
    for ln in lines:
        draw_text(cv, ln, x + 20, ly, 5, WHITE)
        ly += 39
    sub_lines = wrap_text(sub, 3, w - 40)
    ly = y + 176
    for ln in sub_lines:
        draw_text(cv, ln, x + 20, ly, 3, MUTED)
        ly += 26


def build():
    cv = Canvas(W, H, SS, BG)

    # Header: kicker + the date, the biggest text on the poster.
    draw_text(cv, "THE WORLD IN ONE IMAGE", W // 2, 26, 3, GOLD, align="center")
    draw_text(cv, "SATURDAY", W // 2, 58, 10, WHITE, align="center")
    draw_text(cv, "5 DECEMBER 2026", W // 2, 134, 10, WHITE, align="center")
    cv.fill_rect(24, 214, W - 48, 4, GOLD)

    # Hero story + 2x2 grid.
    hero_tile(cv, 24, 228, W - 48, 224)
    grid_tile(cv, 24, 466, 478, 240, "INDONESIA", ORANGE,
              "62 KILLED IN PAPUA UNREST",
              "62 DEAD IN PAPUA RIOTS, POLICE SAY.",
              icon_warning)
    grid_tile(cv, 522, 466, 478, 240, "USA", BLUE,
              "FORT HOOD EXECUTION SET",
              "COURT WON'T HALT FIRING-SQUAD EXECUTION.",
              icon_scales)
    grid_tile(cv, 24, 722, 478, 240, "ECONOMY", GREEN,
              "US JOBS FALL IN NOVEMBER",
              "6,000 JOBS CUT, BELOW FORECASTS.",
              icon_chart)
    grid_tile(cv, 522, 722, 478, 240, "ASIA", TEAL,
              "KIM ENDS CHINA VISIT",
              "KIM HEADS HOME AFTER TALKS WITH XI.",
              icon_globe)

    # Footer: sources.
    cv.fill_rect(24, 976, W - 48, 2, BORDER)
    draw_text(cv, "SOURCES: BBC \u2022 AP \u2022 REUTERS \u2022 AFP \u2022 XINHUA",
              W // 2, 990, 2, MUTED, align="center")
    return cv.downsample()


# ------------------------------------------------------------------- png ---

def write_png(path, w, h, rgb):
    raw = bytearray()
    for yy in range(h):
        raw.append(0)
        raw += rgb[yy * w * 3:(yy + 1) * w * 3]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    Path(path).write_bytes(png)
    return len(png)


def main():
    out_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    rgb = build()
    n = write_png(out_dir / "entry.png", W, H, rgb)
    print("wrote %s (%d bytes, %dx%d)" % (out_dir / "entry.png", n, W, H))


if __name__ == "__main__":
    main()
