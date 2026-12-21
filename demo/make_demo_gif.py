#!/usr/bin/env python3
"""Build the skydive-grounder demo animation and cover image.

Outputs (written next to this script):
  demo.gif   960x540, ~25 s, looping, 80 ms frames, optimised adaptive palette
  cover.png  1280x720 static cover (scene 1 at rest)

Usage:
  /usr/bin/python3 demo/make_demo_gif.py
  /usr/bin/python3 demo/make_demo_gif.py --preview-dir /tmp/skydive_demo_preview

Only dependency: Pillow (tested with Pillow 11.3 on the system Python). The
script uses the macOS system fonts SF Pro (variable SFNS.ttf), Menlo and
Arial Bold; it falls back gracefully where a font is missing.

All numbers and strings come from the repository's fact sheet; nothing here is
invented. The animation is deterministic, so re-running reproduces the same
GIF and cover byte-for-byte apart from encoder metadata.
"""

from __future__ import annotations

import argparse
import math
import time
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# --------------------------------------------------------------------------
# Global timing / layout
# --------------------------------------------------------------------------
W, H = 960, 540
DT = 0.08  # seconds per GIF frame (80 ms, 12.5 fps)

# Start times are aligned to the 80 ms frame grid: 4.00, 12.00, 21.04, 25.04.
SCENE_DURS = [4.00, 8.00, 9.04, 4.00]
SCENE_STARTS = [0.00, 4.00, 12.00, 21.04]
TOTAL = SCENE_STARTS[-1] + SCENE_DURS[-1]  # 25.04 s
BOUNDARIES = SCENE_STARTS[1:]  # scene changes at 4.00, 12.00, 21.04
TRANS_HALF = 0.16  # each side of a boundary fades through the clean backdrop
SCENE_LABELS = ["TITLE", "LEADERBOARD", "RECIPE", "RESULTS"]
N_FRAMES = int(round(TOTAL / DT))  # 313 frames -> 25.04 s

# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------
BG = (11, 18, 32)  # #0b1220
PANEL = (15, 27, 48)
PANEL_HI = (18, 33, 58)
BORDER = (30, 49, 80)
BORDER_SOFT = (23, 39, 64)
TEXT = (241, 246, 252)
TEXT_SOFT = (207, 220, 238)
MUTED = (146, 165, 192)
MUTED_DIM = (108, 127, 155)
BLUE = (96, 165, 250)  # #60a5fa
BLUE_LIGHT = (147, 197, 253)
GREEN = (52, 211, 153)  # #34d399
GREEN_LIGHT = (110, 231, 183)
GREEN_PALE = (167, 243, 208)
DARK_INK = (6, 22, 34)

# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------
SFNS = Path("/System/Library/Fonts/SFNS.ttf")
MENLO = Path("/System/Library/Fonts/Menlo.ttc")
ARIAL = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
ARIAL_BOLD = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")


@lru_cache(maxsize=None)
def sf_font(px: int, weight: int, opt: int):
    """SF Pro at a pixel size and weight axis (400..900)."""
    px = max(1, int(round(px)))
    if SFNS.exists():
        f = ImageFont.truetype(str(SFNS), px)
        try:
            f.set_variation_by_axes([100, float(opt), 400, float(weight)])
            return f
        except Exception:
            return f
    path = ARIAL_BOLD if weight >= 600 else ARIAL
    if path.exists():
        return ImageFont.truetype(str(path), px)
    return ImageFont.load_default()


@lru_cache(maxsize=None)
def mono_font(px: int, bold: bool = False):
    px = max(1, int(round(px)))
    if MENLO.exists():
        return ImageFont.truetype(str(MENLO), px, index=1 if bold else 0)
    path = ARIAL_BOLD if bold else ARIAL
    if path.exists():
        return ImageFont.truetype(str(path), px)
    return ImageFont.load_default()


# --------------------------------------------------------------------------
# Math / colour helpers
# --------------------------------------------------------------------------
def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def seg(t, t0, t1):
    """Linear progress of t through [t0, t1], clamped to [0, 1]."""
    if t1 <= t0:
        return 1.0 if t >= t1 else 0.0
    return clamp((t - t0) / (t1 - t0))


def ease_out(p):
    p = clamp(p)
    return 1.0 - (1.0 - p) ** 3


def ease_in_out(p):
    p = clamp(p)
    return 4 * p * p * p if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2


def ease_out_back(p, s=1.45):
    p = clamp(p)
    c3 = s + 1
    return 1 + c3 * (p - 1) ** 3 + s * (p - 1) ** 2


def lerp(a, b, p):
    return a + (b - a) * p


def lerp_col(c1, c2, p):
    p = clamp(p)
    if len(c1) == 4 or len(c2) == 4:
        a = c1[3] if len(c1) == 4 else 255
        b = c2[3] if len(c2) == 4 else 255
        return tuple(
            int(round(lerp(c1[i], c2[i], p))) for i in range(3)
        ) + (int(round(lerp(a, b, p))),)
    return tuple(int(round(lerp(c1[i], c2[i], p))) for i in range(3))


def rgba(col, alpha=1.0):
    return (col[0], col[1], col[2], int(round(255 * clamp(alpha))))


def _to_rgba(col, alpha=1.0):
    if len(col) == 4:
        return (col[0], col[1], col[2], int(round(col[3] * clamp(alpha))))
    return (col[0], col[1], col[2], int(round(255 * clamp(alpha))))


def smoothstep(p):
    p = clamp(p)
    return p * p * (3 - 2 * p)


# --------------------------------------------------------------------------
# Canvas: logical coordinates -> supersampled pixels
# --------------------------------------------------------------------------
class Canvas:
    """A tiny drawing layer with logical 960x540-style coordinates.

    All geometry and font sizes are given in logical pixels; `scale` is the
    number of device pixels per logical unit (2x for supersampling). Text
    with alpha < 1 is rendered to a small temporary RGBA tile and pasted,
    because PIL's ImageDraw does not alpha-blend text fills.
    """

    def __init__(self, logical_w=W, logical_h=H, scale=2.0, bg=BG, base=None,
                 out_size=None):
        self.lw = logical_w
        self.lh = logical_h
        self.k = scale
        self.pw = int(round(logical_w * scale))
        self.ph = int(round(logical_h * scale))
        self.out_size = out_size
        if base is not None:
            self.im = base.copy()
        else:
            self.im = Image.new("RGB", (self.pw, self.ph), bg)
        self.d = ImageDraw.Draw(self.im, "RGBA")

    # -- coordinate helpers -------------------------------------------------
    def _font(self, size, weight, font):
        px = max(1, int(round(size * self.k)))
        if font == "mono":
            return mono_font(px, bold=weight >= 600)
        opt = int(round(clamp(size, 17, 96)))
        return sf_font(px, int(weight), opt)

    def text_width(self, s, size, weight=400, font="sf", tracking=0.0):
        f = self._font(size, weight, font)
        if tracking:
            tr = tracking * self.k
            return (sum(f.getlength(ch) for ch in s) + tr * max(0, len(s) - 1)) / self.k
        return f.getlength(s) / self.k

    def tracked_width(self, s, size, weight=600, tracking=0.0, font="sf"):
        f = self._font(size, weight, font)
        tr = tracking * self.k
        return (sum(f.getlength(ch) for ch in s) + tr * max(0, len(s) - 1)) / self.k

    # -- primitives ---------------------------------------------------------
    def rect(self, x, y, w, h, fill=None, outline=None, width=1):
        if w <= 0 or h <= 0:
            return
        k = self.k
        self.d.rectangle(
            [x * k, y * k, (x + w) * k, (y + h) * k],
            fill=fill, outline=outline,
            width=max(1, int(round(width * k))) if outline else 1,
        )

    def rrect(self, x, y, w, h, r=0, fill=None, outline=None, width=1):
        if w <= 0 or h <= 0:
            return
        k = self.k
        rr = max(0.0, min(r, w / 2.0, h / 2.0))
        self.d.rounded_rectangle(
            [x * k, y * k, (x + w) * k, (y + h) * k],
            radius=rr * k, fill=fill, outline=outline,
            width=max(1, int(round(width * k))) if outline else 1,
        )

    def line(self, x1, y1, x2, y2, fill=(255, 255, 255, 255), width=1.0,
             joint=None):
        k = self.k
        self.d.line(
            [(x1 * k, y1 * k), (x2 * k, y2 * k)],
            fill=fill, width=max(1, int(round(width * k))), joint=joint,
        )

    def polyline(self, pts, fill=(255, 255, 255, 255), width=1.0, joint="curve"):
        k = self.k
        self.d.line(
            [(x * k, y * k) for x, y in pts],
            fill=fill, width=max(1, int(round(width * k))), joint=joint,
        )

    def circle(self, cx, cy, r, fill=None, outline=None, width=1.0):
        if r <= 0:
            return
        k = self.k
        self.d.ellipse(
            [(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k],
            fill=fill, outline=outline,
            width=max(1, int(round(width * k))) if outline else 1,
        )

    def ellipse(self, x, y, w, h, fill=None, outline=None, width=1.0):
        if w <= 0 or h <= 0:
            return
        k = self.k
        self.d.ellipse(
            [x * k, y * k, (x + w) * k, (y + h) * k],
            fill=fill, outline=outline,
            width=max(1, int(round(width * k))) if outline else 1,
        )

    def polygon(self, pts, fill=None, outline=None):
        k = self.k
        self.d.polygon([(x * k, y * k) for x, y in pts], fill=fill, outline=outline)

    def arc(self, x, y, w, h, start, end, fill=(255, 255, 255, 255), width=1.0):
        k = self.k
        self.d.arc(
            [x * k, y * k, (x + w) * k, (y + h) * k],
            start=start, end=end, fill=fill,
            width=max(1, int(round(width * k))),
        )

    # -- text ---------------------------------------------------------------
    def text(self, x, y, s, size, color=TEXT, weight=400, anchor="ls",
             alpha=1.0, font="sf"):
        if not s:
            return
        k = self.k
        f = self._font(size, weight, font)
        full = _to_rgba(color, alpha)
        if full[3] <= 0:
            return
        if full[3] >= 250:
            self.d.text((x * k, y * k), s, font=f, fill=full[:3], anchor=anchor)
            return
        # Alpha path: render a tight RGBA tile and paste it as a mask.
        l, t, r, b = f.getbbox(s, anchor=anchor)
        pad = 3
        tw = max(1, int(math.ceil(r - l)) + 2 * pad)
        th = max(1, int(math.ceil(b - t)) + 2 * pad)
        tile = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        td.text((pad - l, pad - t), s, font=f, fill=full, anchor=anchor)
        px = int(round(x * k + l - pad))
        py = int(round(y * k + t - pad))
        self.im.paste(tile, (px, py), tile)

    def text_tracked(self, x, y, s, size, color=TEXT, weight=600, tracking=1.0,
                     anchor="ls", alpha=1.0, font="sf"):
        """Letter-spaced text. `anchor` must be a baseline anchor (l/m/r + s)."""
        if not s:
            return
        k = self.k
        f = self._font(size, weight, font)
        full = _to_rgba(color, alpha)
        if full[3] <= 0:
            return
        adv = [f.getlength(ch) for ch in s]
        tr = tracking * k
        total = sum(adv) + tr * max(0, len(s) - 1)
        start = {"l": 0.0, "m": -total / 2.0, "r": -total}[anchor[0]]
        top = f.getbbox("Mg|", anchor="ls")[1]
        bot = f.getbbox("Mg|", anchor="ls")[3]
        pad = 3
        tw = max(1, int(math.ceil(total)) + 2 * pad)
        th = max(1, int(math.ceil(bot - top)) + 2 * pad)
        tile = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        base_y = pad - top
        cx = pad
        for ch, a in zip(s, adv):
            td.text((cx, base_y), ch, font=f, fill=full, anchor="ls")
            cx += a + tr
        px = int(round(x * k + start - pad))
        py = int(round(y * k - base_y))
        self.im.paste(tile, (px, py), tile)

    def rich(self, x, y, spans, alpha=1.0):
        """Draw baseline-aligned rich text spans. Returns the end x."""
        cx = x
        for sp in spans:
            s = sp["t"]
            size = sp.get("size", 18)
            weight = sp.get("weight", 500)
            font = sp.get("font", "sf")
            color = sp.get("color", TEXT)
            tracking = sp.get("tracking", 0.0)
            if tracking:
                self.text_tracked(cx, y, s, size, color, weight, tracking,
                                  anchor="ls", alpha=alpha, font=font)
                cx += self.tracked_width(s, size, weight, tracking, font)
            else:
                self.text(cx, y, s, size, color, weight, anchor="ls",
                          alpha=alpha, font=font)
                cx += self.text_width(s, size, weight, font)
        return cx

    def rich_width(self, spans):
        total = 0.0
        for sp in spans:
            size = sp.get("size", 18)
            weight = sp.get("weight", 500)
            font = sp.get("font", "sf")
            tracking = sp.get("tracking", 0.0)
            if tracking:
                total += self.tracked_width(sp["t"], size, weight, tracking, font)
            else:
                total += self.text_width(sp["t"], size, weight, font)
        return total

    # -- gradients & images -------------------------------------------------
    def grad_rrect(self, x, y, w, h, r, c1, c2, alpha=1.0, horizontal=True):
        if w <= 0 or h <= 0 or alpha <= 0:
            return
        k = self.k
        px, py = int(round(x * k)), int(round(y * k))
        pw, ph = max(1, int(round(w * k))), max(1, int(round(h * k)))
        g = Image.new("RGB", (pw, ph))
        gd = ImageDraw.Draw(g)
        if horizontal:
            for i in range(pw):
                gd.line([(i, 0), (i, ph)], fill=lerp_col(c1, c2, i / max(1, pw - 1)))
        else:
            for i in range(ph):
                gd.line([(0, i), (pw, i)], fill=lerp_col(c1, c2, i / max(1, ph - 1)))
        mask = Image.new("L", (pw, ph), 0)
        md = ImageDraw.Draw(mask)
        rr = max(0.0, min(r, w / 2.0, h / 2.0)) * k
        md.rounded_rectangle((0, 0, pw - 1, ph - 1), radius=rr,
                             fill=int(round(255 * clamp(alpha))))
        self.im.paste(g, (px, py), mask)

    def paste_rounded(self, src, x, y, w, h, r=0, alpha=1.0, src_box=None,
                      resample=Image.Resampling.LANCZOS):
        if w <= 0 or h <= 0 or alpha <= 0:
            return
        k = self.k
        px, py = int(round(x * k)), int(round(y * k))
        pw, ph = max(1, int(round(w * k))), max(1, int(round(h * k)))
        if src_box is not None:
            img = src.resize((pw, ph), resample, box=src_box)
        elif src.size != (pw, ph):
            img = src.resize((pw, ph), resample)
        else:
            img = src
        mask = Image.new("L", (pw, ph), 0)
        md = ImageDraw.Draw(mask)
        rr = max(0.0, min(r, w / 2.0, h / 2.0)) * k
        md.rounded_rectangle((0, 0, pw - 1, ph - 1), radius=rr,
                             fill=int(round(255 * clamp(alpha))))
        self.im.paste(img, (px, py), mask)

    def check(self, cx, cy, size, color=GREEN, alpha=1.0, width=2.4):
        """A crisp vector check mark centred around (cx, cy)."""
        s = size / 2.0
        pts = [
            (cx - 0.55 * s, cy + 0.02 * s),
            (cx - 0.16 * s, cy + 0.43 * s),
            (cx + 0.62 * s, cy - 0.42 * s),
        ]
        col = _to_rgba(color, alpha)
        if col[3] <= 0:
            return
        self.polyline(pts, fill=col, width=width)
        for px, py in pts:
            self.circle(px, py, width * 0.48, fill=col)

    def finalize(self, out_size=None):
        im = self.im
        target = out_size or self.out_size
        if target and im.size != target:
            im = im.resize(target, Image.Resampling.LANCZOS)
        return im


# --------------------------------------------------------------------------
# Background & persistent chrome
# --------------------------------------------------------------------------
@lru_cache(maxsize=None)
def background_base(pw: int, ph: int):
    """Dark #0b1220 canvas with soft blue/green glows and a faint dot grid."""
    gw, gh = 480, 270
    low = Image.new("RGB", (gw, gh))
    pix = low.load()
    for j in range(gh):
        v = j / (gh - 1)
        for i in range(gw):
            u = i / (gw - 1)
            r, g, b = BG
            # cool blue glow, top-left
            d1 = math.hypot((u + 0.06) / 0.62, (v + 0.12) / 0.72)
            f1 = smoothstep(max(0.0, 1.0 - d1))
            r += 19 * f1
            g += 39 * f1
            b += 76 * f1
            # blue glow, right edge
            d2 = math.hypot((u - 1.02) / 0.42, (v - 0.30) / 0.58)
            f2 = max(0.0, 1.0 - d2) ** 2
            r += 10 * f2
            g += 28 * f2
            b += 60 * f2
            # soft green glow, bottom centre
            d3 = math.hypot((u - 0.56) / 0.56, (v - 1.10) / 0.46)
            f3 = max(0.0, 1.0 - d3) ** 2
            r += 5 * f3
            g += 33 * f3
            b += 29 * f3
            pix[i, j] = (int(clamp(r, 0, 255)), int(clamp(g, 0, 255)),
                         int(clamp(b, 0, 255)))
    base = low.resize((pw, ph), Image.Resampling.BICUBIC)
    c = Canvas(W, H, scale=pw / W, bg=BG, base=base)
    for yy in range(18, H, 28):
        for xx in range(22, W, 28):
            c.circle(xx, yy, 0.8, fill=rgba((130, 165, 222), 0.115))
    return c.im.copy()


def new_main_canvas(out_w=960, out_h=540):
    scale = 2.0 * out_w / W
    pw, ph = int(round(out_w * 2)), int(round(out_h * 2))
    base = background_base(pw, ph)
    return Canvas(W, H, scale=scale, base=base, out_size=(out_w, out_h))


def draw_chrome(c, scene_idx, tg, label_alpha=1.0, progress_alpha=1.0):
    """Persistent header brand, scene marker, hairline and bottom progress."""
    # Logo: rounded tile with a grounding crosshair.
    x0, y0 = 44, 21
    c.rrect(x0, y0, 26, 26, r=7.5, fill=rgba((17, 33, 60), 1.0),
            outline=rgba(BLUE, 0.42), width=1.2)
    cx, cy = x0 + 13, y0 + 13
    c.circle(cx, cy, 5.4, outline=rgba(BLUE, 0.95), width=1.7)
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        c.line(cx + dx * 8.2, cy + dy * 8.2, cx + dx * 10.6, cy + dy * 10.6,
               fill=rgba(BLUE, 0.95), width=1.7)
    c.circle(cx, cy, 1.75, fill=rgba(GREEN, 0.98))

    c.text(80, 38.8, "skydive-grounder", 15.5, TEXT, 600, anchor="ls")
    c.line(222, 27, 222, 42, fill=rgba((135, 165, 210), 0.22), width=1)
    c.text(233, 37.6, "2B GUI grounder recipe", 12.5, MUTED, 500, anchor="ls")

    # Right scene marker: 01 / 04 · TITLE
    if label_alpha > 0.002:
        num = f"{scene_idx + 1:02d}"
        rest = f" / 04 · {SCENE_LABELS[scene_idx]}"
        tr = 1.15
        w1 = c.tracked_width(num, 10, 600, tr)
        w2 = c.tracked_width(rest, 10, 600, tr)
        sx = 916 - (w1 + w2)
        c.text_tracked(sx, 38, num, 10, BLUE_LIGHT, 600, tr,
                       anchor="ls", alpha=0.95 * label_alpha)
        c.text_tracked(sx + w1, 38, rest, 10, (158, 178, 206), 600, tr,
                       anchor="ls", alpha=0.9 * label_alpha)

    # Hairline below the header.
    c.line(44, 60, 916, 60, fill=rgba((130, 162, 212), 0.10), width=1)

    # Bottom progress bar.
    prog = clamp(tg / TOTAL)
    c.rect(0, 536, W, 4, fill=rgba((17, 31, 53), 0.95))
    if prog > 0 and progress_alpha > 0.002:
        fw = W * prog
        col = lerp_col(BLUE, GREEN, smoothstep((prog - 0.45) / 0.55))
        c.rect(0, 536, fw, 4, fill=rgba(col, progress_alpha))
        c.circle(max(1.5, fw - 1.5), 538, 2.2, fill=rgba((220, 250, 238), 0.8 * progress_alpha))


# --------------------------------------------------------------------------
# Scene 1 — title card (0.00 .. 4.00 s)
# On-screen copy:
#   "2B GUI grounder · 67.68% ScreenSpot-Pro"
#   "full 1,581 · ScreenSpot-v2 full 1,272 → 93.95% · open recipe (Apache-2.0 base)"
# --------------------------------------------------------------------------
def draw_s1_decor(c, t):
    """Blueprint-style zoom target on the right; low contrast behind the type."""
    a = ease_out(seg(t, 0.05, 0.90))
    if a <= 0:
        return
    cx, cy = 834, 198
    # concentric rings
    for r, al, w in ((132, 0.11, 1.2), (92, 0.18, 1.2), (46, 0.24, 1.2)):
        c.circle(cx, cy, r, outline=rgba(BLUE, al * a), width=w)
    # crosshair ticks outside the outer ring
    for ang in (0, 90, 180, 270):
        rad = math.radians(ang)
        dx, dy = math.cos(rad), math.sin(rad)
        c.line(cx + dx * 138, cy + dy * 138, cx + dx * 149, cy + dy * 149,
               fill=rgba(BLUE, 0.34 * a), width=1.6)
    # slowly rotating dashed orbit + single green satellite
    rot = t * 9.0 - 30.0
    for i in range(18):
        a0 = rot + i * 20.0
        c.arc(cx - 144, cy - 144, 288, 288, a0, a0 + 9.0,
              fill=rgba(BLUE, 0.26 * a), width=1.4)
    sat = math.radians(rot * 2.0 + 20.0)
    sx, sy = cx + 144 * math.cos(sat), cy + 144 * math.sin(sat)
    c.circle(sx, sy, 8.5, fill=rgba(GREEN, 0.12 * a))
    c.circle(sx, sy, 3.2, fill=rgba(GREEN, 0.9 * a))
    # crop-frame corner brackets sliding inward at the start
    p = ease_out(seg(t, 0.18, 0.95))
    half = lerp(84, 62, p)
    arm = 17.0
    col = rgba(BLUE, 0.58 * a)
    for sx_ in (-1, 1):
        for sy_ in (-1, 1):
            ax, ay = cx + sx_ * half, cy + sy_ * half
            c.line(ax, ay, ax - sx_ * arm, ay, fill=col, width=2.2)
            c.line(ax, ay, ax, ay - sy_ * arm, fill=col, width=2.2)
    # centre point + soft pulse
    beat = 0.5 + 0.5 * math.sin(2 * math.pi * t / 2.2)
    c.circle(cx, cy, 24 + 8 * beat, fill=rgba(GREEN, 0.06 * (1 - 0.4 * beat) * a))
    c.circle(cx, cy, 10.5, outline=rgba(GREEN, 0.38 * a), width=1.5)
    c.circle(cx, cy, 5.6, fill=rgba(GREEN, 0.95 * a))
    # small plus marks around the target
    for dx, dy in ((-108, -58), (112, 62), (-74, 88)):
        px, py = cx + dx, cy + dy
        c.line(px - 3.5, py, px + 3.5, py, fill=rgba(BLUE, 0.32 * a), width=1.2)
        c.line(px, py - 3.5, px, py + 3.5, fill=rgba(BLUE, 0.32 * a), width=1.2)


def draw_scene1(c, t, tg):
    draw_s1_decor(c, t)

    X0 = 60
    # Eyebrow pill
    a = ease_out(seg(t, 0.05, 0.48))
    if a > 0:
        dy = 10 * (1 - a)
        label = "OPEN RECIPE · APACHE-2.0 BASE"
        tr = 1.35
        tw = c.tracked_width(label, 10, 600, tr)
        pw = 14 + 11 + 9 + tw + 16
        py = 104 + dy
        c.rrect(X0, py, pw, 28, r=14, fill=rgba(BLUE, 0.10 * a),
                outline=rgba(BLUE, 0.36 * a), width=1.2)
        icx, icy = X0 + 19, py + 14
        c.circle(icx, icy, 4.4, outline=rgba(BLUE, 0.95 * a), width=1.5)
        c.circle(icx, icy, 1.5, fill=rgba(GREEN, 0.95 * a))
        c.text_tracked(X0 + 30, py + 18.2, label, 10, BLUE_LIGHT, 600, tr,
                       anchor="ls", alpha=a)

    # Title line 1: 2B GUI grounder ·
    a1 = ease_out(seg(t, 0.12, 0.58))
    if a1 > 0:
        dy = 16 * (1 - a1)
        spans = [
            {"t": "2B GUI grounder", "size": 56, "weight": 700, "color": TEXT},
            {"t": " ·", "size": 56, "weight": 700, "color": BLUE},
        ]
        c.rich(X0, 204 + dy, spans, alpha=a1)

    # Title line 2: [67.68% counting up] ScreenSpot-Pro
    a2 = ease_out(seg(t, 0.32, 0.62))
    if a2 > 0:
        p_count = ease_out(seg(t, 0.32, 1.12))
        val = 67.68 * p_count
        num_str = f"{val:.2f}%"
        num_full = "67.68%"
        w_num = c.text_width(num_full, 112, 800)
        name_a = ease_out(seg(t, 0.42, 0.90))
        dy = 10 * (1 - ease_out(seg(t, 0.32, 0.82)))
        base_y = 304 + dy
        # soft glow behind the hero number
        c.ellipse(X0 - 26, base_y - 128, w_num + 80, 150,
                  fill=rgba(BLUE, 0.055 * a2))
        # right-aligned so the width never jitters while counting
        c.text(X0 + w_num, base_y, num_str, 112, BLUE, 800, anchor="rs", alpha=a2)
        name_x = X0 + w_num + 15
        ga = min(a2, name_a) if name_a > 0 else 0
        if name_a > 0:
            c.text(name_x, base_y + 2 * (1 - name_a), "ScreenSpot-Pro", 48, TEXT,
                   700, anchor="ls", alpha=name_a)

    # Subtitle with colour emphasis
    a3 = ease_out(seg(t, 0.74, 1.20))
    if a3 > 0:
        dy = 10 * (1 - a3)
        spans = [
            {"t": "full 1,581", "size": 19, "weight": 600, "color": TEXT},
            {"t": " · ScreenSpot-v2 full 1,272 ", "size": 19, "weight": 500, "color": MUTED},
            {"t": "→ 93.95%", "size": 19, "weight": 600, "color": GREEN},
            {"t": " · open recipe (Apache-2.0 base)", "size": 19, "weight": 500, "color": MUTED},
        ]
        c.rich(X0, 360 + dy, spans, alpha=a3)

    # Four-step recipe strip
    chips = [
        ("01", "pass-1 point", BLUE),
        ("02", "0.40× zoom", BLUE),
        ("03", "winner-stays", GREEN),
        ("04", "refusal-retry", GREEN),
    ]
    cx = X0
    for i, (num, label, accent) in enumerate(chips):
        a = ease_out(seg(t, 1.02 + i * 0.11, 1.02 + i * 0.11 + 0.36))
        if a <= 0:
            continue
        dy = 10 * (1 - a)
        py = 398 + dy
        wn = c.text_width(num, 10.5, 700, font="mono")
        wl = c.text_width(label, 13, 500)
        pw = 12 + wn + 7 + wl + 14
        c.rrect(cx, py, pw, 30, r=15, fill=rgba((14, 27, 49), 0.86 * a),
                outline=rgba(accent, 0.30 * a), width=1.1)
        c.circle(cx + 15, py + 15, 2.2, fill=rgba(accent, 0.95 * a))
        c.text(cx + 23, py + 19.6, num, 10.5, accent, 700, anchor="ls", alpha=a, font="mono")
        c.text(cx + 23 + wn + 7, py + 19.8, label, 13, TEXT_SOFT, 500, anchor="ls", alpha=a)
        cx += pw + 8

    draw_chrome(c, 0, tg, label_alpha=ease_out(seg(t, 0.04, 0.40)))


# --------------------------------------------------------------------------
# Scene 2 — ScreenSpot-Pro bar chart (4.00 .. 12.00 s)
# --------------------------------------------------------------------------
# Displayed top-to-bottom from highest to lowest (leaderboard order). Bars grow
# in the brief's order: MAI-UI-2B -> HuzzleWorld-1B -> ours -> HuzzleWorld-2B -> GAMA.
S2_ROWS = [
    dict(name="GAMA-27B-LoRA", desc="single", val=71.73, start=5.25, dur=0.90, ours=False),
    dict(name="HuzzleWorld-2B", desc="Zoom (closed)", val=70.84, start=4.25, dur=0.90, ours=False),
    dict(name="UI-Venus-1.5-2B + recipe", desc="", val=67.68, start=2.85, dur=1.18, ours=True),
    dict(name="HuzzleWorld-1B", desc="Zoom (closed)", val=63.50, start=1.85, dur=0.90, ours=False),
    dict(name="MAI-UI-2B", desc="Zoom", val=62.81, start=0.85, dur=0.90, ours=False),
]
S2_FOOT = "official leaderboard snapshot 2026-12-21 · self-reported"


def draw_scene2(c, t, tg):
    X0, X1 = 60, 900
    a0 = ease_out(seg(t, 0.04, 0.48))
    if a0 > 0:
        dy = 10 * (1 - a0)
        c.text_tracked(X0, 88 + dy, "SCENESPOT-PRO · FULL 1,581", 10.5, BLUE_LIGHT,
                       600, 1.35, anchor="ls", alpha=a0)
        c.text(X0, 122 + dy, "Where a 2B recipe lands", 30, TEXT, 700, anchor="ls", alpha=a0)
        c.text(X1, 122 + dy, "selected rows · accuracy (%)", 13, MUTED, 500,
               anchor="rs", alpha=a0)

    X_B0, X_B1 = 352.0, 852.0
    AXIS_MAX = 80.0
    def bx(v):
        return X_B0 + (v / AXIS_MAX) * (X_B1 - X_B0)

    ROW_TOP = 164.0
    ROW_H = 56.0
    centers = [ROW_TOP + ROW_H * (i + 0.5) for i in range(5)]  # 192, 248, 304, 360, 416

    # Grid + axis
    a_grid = ease_out(seg(t, 0.14, 0.66))
    if a_grid > 0:
        for tick in (0, 20, 40, 60, 80):
            gx = bx(tick)
            alpha_g = 0.14 if tick == 0 else 0.085
            c.line(gx, 158, gx, 442, fill=rgba((140, 170, 215), alpha_g * a_grid), width=1)
            c.text(gx, 466, str(tick), 11.5, MUTED_DIM, 500, anchor="ms", alpha=a_grid)
        c.line(344, 446, 864, 446, fill=rgba((140, 170, 215), 0.16 * a_grid), width=1)

    # Ours highlight plate (appears just before its bar grows)
    ours_idx = 2
    ours_cy = centers[ours_idx]
    a_plate = ease_out(seg(t, 2.52, 3.02))
    if a_plate > 0:
        beat = 0.5 + 0.5 * math.sin(2 * math.pi * (t - 4.05) / 1.6)
        border_a = (0.40 + 0.18 * beat if t > 4.05 else 0.44) * a_plate
        c.rrect(48, ours_cy - 27, 850, 54, r=14, fill=rgba(GREEN, 0.075 * a_plate),
                outline=rgba(GREEN, border_a), width=1.2)

    for i, row in enumerate(S2_ROWS):
        cy = centers[i]
        start = row["start"]
        dur = row["dur"]
        ours = row["ours"]
        p = ease_out(seg(t, start, start + dur))
        a_row = ease_out(seg(t, start - 0.42, start - 0.10))
        dx_in = -10 * (1 - a_row)

        # ---- label column
        if a_row > 0:
            if ours:
                # [★ ours] badge + model name
                label = "★ ours"
                tr = 0.6
                tw = c.tracked_width(label, 11, 600, tr)
                pw = 10 + tw + 11
                px = X0 + dx_in
                py = cy - 22 + 4 * (1 - a_row)
                c.rrect(px, py, pw, 21, r=10.5, fill=rgba(GREEN, 0.15 * a_row),
                        outline=rgba(GREEN, 0.65 * a_row), width=1.2)
                c.text_tracked(px + 10, py + 14.8, label, 11, GREEN_LIGHT, 600, tr,
                               anchor="ls", alpha=a_row)
                c.text(X0 + dx_in, cy + 18, row["name"], 16, TEXT, 600,
                       anchor="ls", alpha=a_row)
            else:
                dy = 6 * (1 - a_row)
                c.text(X0 + dx_in, cy - 3 + dy, row["name"], 16, TEXT, 600,
                       anchor="ls", alpha=a_row)
                c.text(X0 + dx_in, cy + 16 + dy, row["desc"], 13, MUTED, 400,
                       anchor="ls", alpha=a_row)

        # ---- bar
        if p > 0:
            w = max(0.0, (bx(row["val"]) - X_B0) * p)
            if ours:
                x, y, h = X_B0, cy - 14, 28
                # soft layered glow
                c.rrect(x - 3, y - 3, w + 6, h + 6, r=11, fill=rgba(GREEN, 0.08 * p))
                c.rrect(x - 7, y - 7, w + 14, h + 14, r=15, fill=rgba(GREEN, 0.04 * p))
                c.grad_rrect(x, y, w, h, r=9, c1=BLUE, c2=GREEN, horizontal=True)
                # glass highlight along the top
                c.rrect(x + 6, y + 3, max(0.0, w - 12), 3.2, r=1.6,
                        fill=rgba((255, 255, 255), 0.26 * p))
                # bright bead riding the leading edge while growing
                if p < 0.999:
                    c.circle(x + w - 3, cy, 4.2, fill=rgba((240, 255, 250), 0.9 * p))
            else:
                x, y, h = X_B0, cy - 12, 24
                c.grad_rrect(x, y, w, h, r=8, c1=(76, 120, 178), c2=(42, 73, 117),
                             horizontal=False)
                c.rrect(x + 5, y + 2.6, max(0.0, w - 10), 2.6, r=1.3,
                        fill=rgba((190, 218, 252), 0.22 * p))

            # ---- value label at bar end
            a_val = ease_out(seg(p, 0.06, 0.38))
            if a_val > 0:
                v_txt = f"{row['val'] * p:.2f}"
                if ours:
                    c.text(x + w + 13, cy + 7.5, v_txt, 21, GREEN, 800,
                           anchor="ls", alpha=a_val)
                    vx = x + w + 13 + c.text_width(v_txt, 21, 800) + 2.0
                    c.text(vx, cy + 7.5, "%", 12, GREEN, 600, anchor="ls",
                           alpha=a_val * 0.9)
                else:
                    c.text(x + w + 10, cy + 6, v_txt, 16.5, TEXT_SOFT, 500,
                           anchor="ls", alpha=a_val)
                    vx = x + w + 10 + c.text_width(v_txt, 16.5, 500) + 1.5
                    c.text(vx, cy + 6, "%", 11, MUTED_DIM, 500, anchor="ls",
                           alpha=a_val * 0.9)

    # Footnote
    a_f = ease_out(seg(t, 0.55, 1.02))
    if a_f > 0:
        dy = 6 * (1 - a_f)
        c.circle(64, 496.5 + dy, 2.1, fill=rgba(BLUE, 0.85 * a_f))
        c.text(73, 501.5 + dy, S2_FOOT, 12.5, MUTED, 400, anchor="ls", alpha=a_f)

    draw_chrome(c, 1, tg, label_alpha=ease_out(seg(t, 0.04, 0.40)))


# --------------------------------------------------------------------------
# Scene 3 — the recipe, with mock screenshot & zoom (12.00 .. 21.04 s)
# --------------------------------------------------------------------------
# Screenshot viewport in logical 960x540 space
VP_X, VP_Y, VP_W, VP_H = 60.0, 182.0, 444.0, 260.0

# Points and crop box, in screenshot-local coordinates (444 x 260).
# pass-1 lands in the gap between Discard and Save; the 0.40x crop is centred
# exactly on pass-1 (no clamping needed: 259.2 + 177.6 = 436.8 < 444 and
# 156 + 104 = 260). pass-2 lands on the Save icon at (374.2, 208), leaving the
# "Save" label legible while still clicking the button.
P1 = (348.0, 208.0)
P2 = (374.2, 208.0)
CROP_W, CROP_H = 0.40 * VP_W, 0.40 * VP_H  # 177.6 x 104.0
CROP_X = clamp(P1[0] - CROP_W / 2, 0.0, VP_W - CROP_W)  # 259.2
CROP_Y = clamp(P1[1] - CROP_H / 2, 0.0, VP_H - CROP_H)  # 156.0
ZOOM_S = VP_W / CROP_W  # 2.5 (derived from the 0.40x crop)

# Scene-3 timing (local seconds)
T_TYPE0, T_CHAR = 0.30, 0.038
T_SCAN0, T_SCAN1 = 0.84, 1.22
T_STEP1 = 0.95
T_P1_0, T_P1_1 = 1.10, 1.68
T_STEP2 = 2.10
T_CROP_0, T_CROP_1 = 2.10, 2.74
T_ZOOM_0, T_ZOOM_1 = 3.06, 4.18
T_STEP3 = 4.40
T_P2_0, T_P2_1 = 4.62, 5.06
T_OUTCOME = 5.22
T_STEP4 = 6.15
T_MORPH_0, T_MORPH_1 = 6.15, 6.62
S3_ACTS = [T_STEP1, T_STEP2, T_STEP3, T_STEP4]
S3_INSTRUCTION = "Click the Save button"
S3_FORMULA_3 = "lp2 − lp1 > −0.10 ? use zoom : keep pass-1"
S3_FORMULA_4 = "+ refusal-retry if [-1,-1]"


def _doc_icon(c, x, y, col, size=7.5):
    c.rrect(x, y, size, size * 1.12, r=1.6, outline=col, width=1.0)
    c.line(x + size * 0.25, y + size * 0.42, x + size * 0.75, y + size * 0.42, fill=col, width=0.9)
    c.line(x + size * 0.25, y + size * 0.64, x + size * 0.62, y + size * 0.64, fill=col, width=0.9)


@lru_cache(maxsize=None)
def mock_source():
    """A 4x-resolution mock document editor (444x260 logical, 1776x1040 px).

    It reads as a real light-mode app: title bar, toolbar, sidebar, a document
    page with goals, a launch checklist and inline Discard / Save buttons.
    Only one Save button exists in the screenshot.
    """
    S = 4.0
    c = Canvas(VP_W, VP_H, scale=S, bg=(244, 247, 251), out_size=None)
    c.rect(0, 0, VP_W, VP_H, fill=(244, 247, 251))

    # ---- title bar
    c.rect(0, 0, VP_W, 26, fill=(232, 236, 244))
    c.line(0, 26, VP_W, 26, fill=(213, 220, 233), width=1)
    for i, col in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        c.circle(15 + i * 13.5, 13, 3.8, fill=col)
    c.text(222, 16.4, "Q4 Launch Brief — Acme Docs", 9.2, (74, 84, 100), 600, anchor="ms")
    c.circle(407, 13, 3.3, outline=(132, 146, 166), width=1.15)
    c.line(409.5, 15.5, 412.8, 18.8, fill=(132, 146, 166), width=1.15)
    c.circle(424, 13, 5.2, fill=(219, 234, 254))
    c.text(424, 15.3, "A", 6.4, (37, 99, 235), 800, anchor="ms")

    # ---- toolbar
    c.rect(0, 26, VP_W, 32, fill=(255, 255, 255))
    c.line(0, 58, VP_W, 58, fill=(221, 228, 240), width=1)
    c.rrect(12, 34, 16, 16, r=4.5, fill=(37, 99, 235))
    for dx, dy, col in ((4, 4, (255, 255, 255)), (9, 4, (191, 219, 254)),
                        (4, 9, (191, 219, 254)), (9, 9, (255, 255, 255))):
        c.rrect(12 + dx, 34 + dy, 3, 3, r=0.8, fill=col)
    c.text(34, 43.4, "Acme Docs", 10.5, (26, 35, 50), 700, anchor="ls")
    c.line(100, 36, 100, 50, fill=(226, 232, 242), width=1)
    for mx, m in ((110, "File"), (133, "Edit"), (157, "View")):
        c.text(mx, 43.0, m, 9.0, (100, 112, 130), 500, anchor="ls")
    c.circle(324, 43, 2.5, fill=(52, 211, 153))
    c.text(331, 45.8, "All changes saved", 8.2, (120, 133, 152), 500, anchor="ls")
    c.rrect(380, 33, 44, 22, r=6, fill=(255, 255, 255), outline=(203, 213, 228), width=1)
    c.text(402, 47.6, "Share", 9.2, (55, 65, 81), 600, anchor="ms")

    # ---- sidebar
    c.rect(0, 58, 92, 202, fill=(238, 241, 247))
    c.line(92, 58, 92, 260, fill=(221, 228, 240), width=1)
    c.text_tracked(12, 76, "WORKSPACE", 7.0, (136, 149, 168), 700, 0.8, anchor="ls")
    c.rrect(8, 84, 76, 24, r=6, fill=(224, 235, 255))
    _doc_icon(c, 14, 92, (37, 99, 235), 7.4)
    c.text(26, 99.4, "Q4 Launch Brief", 8.4, (29, 78, 216), 600, anchor="ls")
    for baseline, label in ((127, "Design review"), (151, "Pricing notes"), (175, "Launch checklist")):
        _doc_icon(c, 14, baseline - 7.5, (148, 163, 184), 7.4)
        c.text(26, baseline, label, 8.4, (75, 85, 99), 500, anchor="ls")
    c.line(12, 190, 80, 190, fill=(223, 229, 239), width=1)
    c.text_tracked(12, 206, "SHARED", 7.0, (148, 163, 184), 700, 0.8, anchor="ls")

    # ---- main canvas + page
    c.rect(92, 58, 352, 202, fill=(246, 248, 252))
    c.rrect(110, 71, 324, 184, r=8, fill=(228, 234, 244))  # soft shadow
    c.rrect(108, 68, 324, 184, r=8, fill=(255, 255, 255), outline=(226, 232, 242), width=1)

    # page header
    c.text_tracked(126, 88, "PRODUCT · Q4 PLANNING", 7.2, (37, 99, 235), 700, 0.65, anchor="ls")
    c.text(126, 109, "Q4 Launch Brief", 17, (15, 23, 42), 800, anchor="ls")
    c.text(126, 123, "Draft · edited 2 min ago", 7.8, (148, 163, 184), 500, anchor="ls")
    c.line(126, 135, 418, 135, fill=(232, 237, 245), width=1)

    # left column: goals + owner
    c.text(126, 153, "Launch goals", 9.5, (31, 41, 55), 700, anchor="ls")
    for baseline, line_txt in ((166, "Ship a focused Q4 release"),
                               (177, "with clear docs and a calm"),
                               (188, "rollout for every team.")):
        c.text(126, baseline, line_txt, 8.0, (100, 116, 139), 500, anchor="ls")
    c.text(126, 202, "Owner", 8.0, (100, 116, 139), 600, anchor="ls")
    c.text(126, 213, "Ava Chen · Product", 8.2, (55, 65, 81), 500, anchor="ls")

    # right column: checklist + inline Discard / Save (magnified by the crop)
    c.text(282, 153, "Launch checklist", 8.8, (31, 41, 55), 700, anchor="ls")
    checklist = [
        (166, "Beta sign-off", True, "Done", (5, 150, 105)),
        (177, "Docs reviewed", True, "Done", (5, 150, 105)),
        (188, "Rollout email", False, "Draft", (148, 163, 184)),
    ]
    for baseline, label, done, status, scol in checklist:
        top = baseline - 8.6
        if done:
            c.rrect(283, top, 9, 9, r=2.2, fill=(37, 99, 235))
            c.check(287.5, top + 4.6, 8.0, color=(255, 255, 255), width=1.5)
            c.text(298, baseline, label, 8.2, (51, 65, 85), 500, anchor="ls")
        else:
            c.rrect(283, top, 9, 9, r=2.2, fill=(255, 255, 255), outline=(203, 213, 225), width=1)
            c.text(298, baseline, label, 8.2, (100, 116, 139), 500, anchor="ls")
        c.text(418, baseline, status, 7.2, scol, 600, anchor="rs")

    # Discard button: x 288..336, y 196..220 (centre 312, 208)
    c.rrect(288, 196, 48, 24, r=6, fill=(255, 255, 255), outline=(203, 213, 228), width=1)
    c.text(312, 208.8, "Discard", 8.6, (71, 85, 105), 600, anchor="mm")

    # Save button: x 360..416, y 196..220 (centre 388, 208; icon centre = P2)
    c.rrect(360, 197.6, 56, 24, r=6, fill=(29, 78, 200))
    c.rrect(360, 196, 56, 24, r=6, fill=(37, 99, 235))
    ix, iy = P2[0] - 4.5, 203.0
    c.rrect(ix, iy, 9.0, 10.0, r=1.6, outline=(255, 255, 255), width=1.2)
    c.rect(ix + 2.4, iy - 0.1, 4.0, 3.2, fill=(255, 255, 255))
    c.rect(ix + 2.4, iy + 5.6, 4.2, 3.2, fill=(255, 255, 255))
    c.text(P2[0] + 8.6, 213.0, "Save", 10.4, (255, 255, 255), 700, anchor="ls")

    # footer status inside the page (also visible at the bottom of the zoom)
    c.circle(285.5, 234.5, 2.2, fill=(52, 211, 153))
    c.text(292, 237.4, "Draft · saved locally", 8.0, (148, 163, 184), 500, anchor="ls")

    return c.im.copy()


@lru_cache(maxsize=None)
def mock_view(pw: int, ph: int):
    return mock_source().resize((pw, ph), Image.Resampling.LANCZOS)


def _chip(c, cx, cy, text, accent, alpha, *, text_color=None, border_a=0.78,
          min_w=0.0, bg_a=0.94):
    """Small dark annotation pill with centred text; returns its rect."""
    if alpha <= 0.002:
        return None
    pad_x, h = 10.0, 22.0
    tw = c.text_width(text, 11, 600)
    w = max(min_w, pad_x * 2 + tw)
    x = cx - w / 2.0
    y = cy - h / 2.0
    c.rrect(x, y, w, h, r=7, fill=rgba((9, 17, 31), bg_a * alpha),
            outline=rgba(accent, border_a * alpha), width=1.15)
    c.text(cx, y + 15.0, text, 11, text_color or accent, 600, anchor="ms", alpha=alpha)
    return (x, y, w, h)


def draw_scene3(c, t, tg):
    X0, X1 = 60.0, 900.0

    # ---------------- header block
    a0 = ease_out(seg(t, 0.03, 0.45))
    if a0 > 0:
        dy = 10 * (1 - a0)
        c.text_tracked(X0, 86 + dy, "THE RECIPE · SKYDIVE-GROUNDER", 10.5, BLUE_LIGHT,
                       600, 1.35, anchor="ls", alpha=a0)
        c.text(X0, 118 + dy, "Two looks, one click.", 30, TEXT, 700, anchor="ls", alpha=a0)
        c.text(X1, 118 + dy, "UI-Venus-1.5-2B · official prompt · greedy", 12.5, MUTED,
               500, anchor="rs", alpha=a0)

    # ---------------- instruction bar
    a_bar = ease_out(seg(t, 0.05, 0.42))
    if a_bar > 0:
        dy = 8 * (1 - a_bar)
        by = 132 + dy
        c.rrect(X0, by, X1 - X0, 38, r=12, fill=rgba((15, 29, 52), 0.96 * a_bar),
                outline=rgba(BLUE, 0.25 * a_bar), width=1.1)
        # INSTRUCTION tag
        c.rrect(X0 + 12, by + 8, 102, 22, r=7, fill=rgba(BLUE, 0.14 * a_bar),
                outline=rgba(BLUE, 0.26 * a_bar), width=1)
        c.text_tracked(X0 + 63, by + 22.6, "INSTRUCTION", 9.0, BLUE_LIGHT, 600, 1.1,
                       anchor="ms", alpha=a_bar)
        # typewriter text + caret
        n_typed = int(clamp((t - T_TYPE0) / T_CHAR, 0, len(S3_INSTRUCTION)))
        shown = S3_INSTRUCTION[:n_typed]
        tx, ty = X0 + 128, by + 25.2
        if shown:
            c.text(tx, ty, shown, 20, TEXT, 600, anchor="ls", alpha=a_bar)
        typed_w = c.text_width(shown, 20, 600) if shown else 0.0
        caret_on = (t < T_STEP2 - 0.08) and ((t < T_TYPE0 + 0.05) or (math.sin(2 * math.pi * t / 1.0) > -0.2))
        if caret_on:
            c.rect(tx + typed_w + 2.5, by + 9.5, 2.2, 19, fill=rgba(BLUE, 0.9 * a_bar))

    # ---------------- screenshot viewport
    a_img = ease_out(seg(t, 0.10, 0.52))
    if a_img > 0:
        # frame glow + backdrop
        c.rrect(VP_X - 5, VP_Y - 5, VP_W + 10, VP_H + 10, r=17,
                fill=rgba((8, 15, 28), 0.55 * a_img))
        vp_pw, vp_ph = int(round(VP_W * c.k)), int(round(VP_H * c.k))
        base_img = mock_view(vp_pw, vp_ph)
        c.paste_rounded(base_img, VP_X, VP_Y, VP_W, VP_H, r=14, alpha=a_img)

        # crop / zoom geometry
        tc = ease_out(seg(t, T_CROP_0, T_CROP_1))
        pz = ease_in_out(seg(t, T_ZOOM_0, T_ZOOM_1))

        # dim outside crop + magnified crop inside (pz=0 is an exact no-op seam)
        if tc > 0:
            c.rrect(VP_X, VP_Y, VP_W, VP_H, r=14, fill=rgba((6, 12, 24), 0.44 * tc * a_img))
            if pz <= 0:
                rx = lerp(P1[0], CROP_X, tc)
                ry = lerp(P1[1], CROP_Y, tc)
                rw, rh = CROP_W * tc, CROP_H * tc
            else:
                rx = lerp(CROP_X, 0.0, pz)
                ry = lerp(CROP_Y, 0.0, pz)
                rw = lerp(CROP_W, VP_W, pz)
                rh = lerp(CROP_H, VP_H, pz)
            if rw > 0.6 and rh > 0.6:
                rr = lerp(min(10.0, rw / 2.0, rh / 2.0), 14.0, pz)
                src = mock_source()
                box = (CROP_X * 4.0, CROP_Y * 4.0,
                       (CROP_X + CROP_W) * 4.0, (CROP_Y + CROP_H) * 4.0)
                c.paste_rounded(src, VP_X + rx, VP_Y + ry, rw, rh, r=rr,
                                alpha=a_img, src_box=box)

        # viewport outer border
        c.rrect(VP_X, VP_Y, VP_W, VP_H, r=14, outline=rgba((92, 128, 178), 0.72 * a_img),
                width=1.4)

        # scanning sweep right before pass-1
        if T_SCAN0 <= t <= T_SCAN1 + 0.10:
            sp = seg(t, T_SCAN0, T_SCAN1)
            sy = lerp(VP_Y + 5, VP_Y + VP_H - 6, ease_in_out(sp))
            sa = math.sin(math.pi * clamp(sp)) * 0.9
            for k, (off, aa) in enumerate(((0, 0.62), (7, 0.22), (14, 0.10), (22, 0.045))):
                yy = sy - off
                if yy > VP_Y + 2:
                    c.line(VP_X + 9, yy, VP_X + VP_W - 9, yy, fill=rgba(BLUE, aa * sa * a_img),
                           width=1.4 if k == 0 else 1.0)

        # crop box border, corner brackets & label (visible before and faintly during zoom)
        crop_border_a = (1.0 - seg(pz, 0.0, 0.55)) * tc * a_img
        if tc > 0 and crop_border_a > 0.002:
            if pz <= 0:
                rx = lerp(P1[0], CROP_X, tc)
                ry = lerp(P1[1], CROP_Y, tc)
                rw, rh = CROP_W * tc, CROP_H * tc
            else:
                rx = lerp(CROP_X, 0.0, pz)
                ry = lerp(CROP_Y, 0.0, pz)
                rw = lerp(CROP_W, VP_W, pz)
                rh = lerp(CROP_H, VP_H, pz)
            rr = lerp(min(10.0, rw / 2.0, rh / 2.0), 14.0, pz)
            c.rrect(VP_X + rx, VP_Y + ry, rw, rh, r=rr, outline=rgba(BLUE, 0.95 * crop_border_a),
                    width=2.0)
            # corner brackets at the final crop box (fade in once the box settles)
            br_a = ease_out(seg(t, T_CROP_1 - 0.28, T_CROP_1 + 0.08)) * (1 - seg(pz, 0.0, 0.35)) * a_img
            if br_a > 0.002:
                arm = 15.0
                x0, y0 = VP_X + CROP_X, VP_Y + CROP_Y
                x1, y1 = x0 + CROP_W, y0 + CROP_H
                for bx_, by_, sx_, sy_ in ((x0, y0, 1, 1), (x1, y0, -1, 1),
                                            (x0, y1, 1, -1), (x1, y1, -1, -1)):
                    c.line(bx_, by_, bx_ + sx_ * arm, by_, fill=rgba(BLUE_LIGHT, 0.95 * br_a), width=3.0)
                    c.line(bx_, by_, bx_, by_ + sy_ * arm, fill=rgba(BLUE_LIGHT, 0.95 * br_a), width=3.0)

        # crop tag "0.40× crop"
        la_crop = ease_out(seg(t, T_CROP_0 + 0.28, T_CROP_1 + 0.02)) * (1 - seg(pz, 0.0, 0.35)) * a_img
        if la_crop > 0.002:
            chip_cx = VP_X + CROP_X + 44
            chip_cy = VP_Y + CROP_Y - 34
            _chip(c, chip_cx, chip_cy, "0.40× crop", BLUE, la_crop, text_color=BLUE_LIGHT)
            c.line(VP_X + CROP_X + 5, VP_Y + CROP_Y - 23, VP_X + CROP_X + 5, VP_Y + CROP_Y - 1,
                   fill=rgba(BLUE, 0.7 * la_crop), width=1.2)

        # status pill bottom-left: full image -> zoomed crop
        a_full_lbl = a_img * (1 - seg(pz, 0.20, 0.62))
        a_zoom_lbl = a_img * ease_out(seg(pz, 0.66, 0.98))
        if a_full_lbl > 0.002:
            _chip(c, VP_X + 50, VP_Y + VP_H - 21, "full image", (120, 148, 190),
                  a_full_lbl * 0.95, text_color=(196, 213, 236), border_a=0.45, bg_a=0.86, min_w=82)
        if a_zoom_lbl > 0.002:
            _chip(c, VP_X + 66, VP_Y + VP_H - 21, "zoomed crop · 0.40×", BLUE, a_zoom_lbl,
                  text_color=BLUE_LIGHT, border_a=0.55, bg_a=0.9, min_w=124)

        # ---------------- pass-1 marker (full view -> rides the zoom)
        a_p1 = ease_out_back(seg(t, T_P1_0, T_P1_1))
        if a_p1 > 0:
            m1x = VP_X + lerp(P1[0], (P1[0] - CROP_X) * ZOOM_S, pz)
            m1y = VP_Y + lerp(P1[1], (P1[1] - CROP_Y) * ZOOM_S, pz)
            # pulses
            for k in range(2):
                ph = ((t - T_P1_0) * 0.52 + k * 0.5) % 1.0
                pr = (10.5 + 15.5 * ph) * a_p1
                pa = (1 - ph) ** 1.4 * 0.5 * (1.0 - 0.45 * seg(t, T_STEP4, T_STEP4 + 0.5)) * a_img
                c.circle(m1x, m1y, pr, outline=rgba(BLUE, pa), width=2.0)
            # white halo, blue ring, white core, blue dot
            c.circle(m1x, m1y, 9.2 * a_p1, fill=rgba((255, 255, 255), 0.94 * a_img))
            c.circle(m1x, m1y, 9.2 * a_p1, outline=rgba(BLUE, 0.98 * a_img), width=2.7)
            c.circle(m1x, m1y, 2.5 * a_p1, fill=rgba(BLUE, 0.98 * a_img))
            # label chip above marker (nudged left once zoomed to keep room for pass-2)
            chip_a = ease_out(seg(t, T_P1_0 + 0.22, T_P1_0 + 0.62))
            chip_fade = (1 - seg(pz, 0.04, 0.38)) + seg(pz, 0.84, 1.0)
            chip_a *= clamp(chip_fade) * a_img
            if chip_a > 0.002:
                p1_chip_cx = m1x - 8.0 * pz
                p1_chip_cy = m1y - 42.0
                rct = _chip(c, p1_chip_cx, p1_chip_cy, "pass-1", BLUE, chip_a,
                            text_color=BLUE_LIGHT, min_w=64)
                if rct:
                    c.line(m1x, m1y - 12.5 * a_p1, p1_chip_cx, p1_chip_cy + rct[3] / 2.0 + 1.0,
                           fill=rgba(BLUE, 0.78 * chip_a), width=1.3)

        # ---------------- pass-2 -> final green click
        a_p2 = ease_out_back(seg(t, T_P2_0, T_P2_1))
        m = ease_in_out(seg(t, T_MORPH_0, T_MORPH_1))
        if a_p2 > 0:
            m2x = VP_X + (P2[0] - CROP_X) * ZOOM_S
            m2y = VP_Y + (P2[1] - CROP_Y) * ZOOM_S
            # pulses (blue while pass-2, green once accepted)
            col_pulse = lerp_col(BLUE, GREEN, m)
            for k in range(2):
                ph = ((t - T_P2_0) * 0.54 + k * 0.5) % 1.0
                pr = (11.5 + 17.0 * ph) * a_p2
                pa = (1 - ph) ** 1.4 * 0.52 * a_img
                c.circle(m2x, m2y, pr, outline=rgba(col_pulse, pa), width=2.0)
            # white halo
            c.circle(m2x, m2y, 11.4 * a_p2, fill=rgba((255, 255, 255), 0.95 * a_img))
            # ring + growing core disc: hollow blue target -> filled green check
            col = lerp_col(BLUE, GREEN, m)
            c.circle(m2x, m2y, 10.6 * a_p2, outline=rgba(col, 0.99 * a_img), width=lerp(2.8, 2.0, m))
            core_r = lerp(2.8, 10.6, m) * a_p2
            c.circle(m2x, m2y, core_r, fill=rgba(col, 0.99 * a_img))
            if m > 0.02:
                c.check(m2x, m2y, 12.5 * a_p2, color=(5, 28, 20), alpha=clamp(m * 1.6) * a_img, width=2.7)

            # label chips: sequential swap "pass-2" -> "✓ click" (no glyph overlap)
            ab = ease_out(seg(t, T_P2_0 + 0.20, T_P2_0 + 0.58)) * a_img
            if ab > 0.002:
                p2_chip_cx = m2x + 7.0
                p2_chip_cy = m2y - 42.0
                a_out = ab * (1.0 - seg(m, 0.0, 0.28))
                a_in = ab * seg(m, 0.34, 0.72)
                rct = None
                if a_out > 0.002:
                    rct = _chip(c, p2_chip_cx, p2_chip_cy, "pass-2", BLUE, a_out,
                                text_color=BLUE_LIGHT, min_w=66)
                if a_in > 0.002:
                    rct = _chip(c, p2_chip_cx, p2_chip_cy, "✓ click", GREEN, a_in,
                                text_color=GREEN_PALE, min_w=66)
                c.line(m2x, m2y - 13.0 * a_p2, p2_chip_cx, p2_chip_cy + 12.0,
                       fill=rgba(col, 0.8 * ab), width=1.3)

    # ---------------- right-hand step rail
    RX, RW = 524.0, 376.0
    row_geo = [(182.0, 52.0), (242.0, 52.0), (302.0, 72.0), (382.0, 60.0)]
    accents = [BLUE, BLUE, GREEN, GREEN]
    titles = ["Pass-1 · full image", "Zoom crop · 0.40×",
              "Pass-2 · winner-stays", "Final click · refusal-retry"]
    subs = ["point xy1 + mean token logprob lp1",
            "0.40×W × 0.40×H centered at xy1 → upscale (W, H)",
            None, None]

    a_rail = ease_out(seg(t, 0.10, 0.58))
    for i in range(4):
        ry, rh = row_geo[i]
        act = S3_ACTS[i]
        nxt = S3_ACTS[i + 1] if i < 3 else None
        p_act = ease_out(seg(t, act, act + 0.20)) * a_rail if t >= act else 0.0
        p_done = ease_out(seg(t, nxt, nxt + 0.20)) * a_rail if (nxt is not None and t >= nxt) else 0.0
        is_active = t >= act and (nxt is None or t < nxt)
        is_done = nxt is not None and t >= nxt
        acc = accents[i]
        # container colours: upcoming -> active -> done
        up_fill = rgba((13, 24, 43), 0.92 * a_rail)
        act_fill = rgba(lerp_col((16, 36, 61), (15, 41, 47), 1.0 if i >= 2 else 0.0), 0.98 * a_rail)
        done_fill = rgba((14, 27, 47), 0.94 * a_rail)
        fill = lerp_col(lerp_col(up_fill, act_fill, p_act), done_fill, p_done)
        up_line = rgba((28, 47, 77), 0.9 * a_rail)
        act_line = rgba(acc, 0.82 * a_rail)
        done_line = rgba(acc, 0.30 * a_rail)
        outline = lerp_col(lerp_col(up_line, act_line, p_act), done_line, p_done)
        c.rrect(RX, ry, RW, rh, r=12, fill=fill, outline=outline, width=1.35)

        # left accent bar
        if t >= act:
            base = ease_out(seg(t, act, act + 0.18))
            if nxt is not None:
                base *= lerp(1.0, 0.36, ease_out(seg(t, nxt, nxt + 0.18)))
            strip_a = base * a_rail
            if strip_a > 0.002:
                c.rrect(RX + 1.5, ry + 10, 3, rh - 20, r=1.5, fill=rgba(acc, 0.95 * strip_a))

        # badge: crisp state snap (no muddy in-between colours) + activation pulse
        bcx, bcy = RX + 27, ry + 24
        ap = seg(t, act, act + 0.60)
        if 0 < ap < 1:
            c.circle(bcx, bcy, 11 + 13 * ease_out(ap), outline=rgba(acc, (1 - ap) * 0.55 * a_rail), width=2.0)
        if is_active:
            bfill, bline, bt = rgba(acc, 1.0 * a_rail), rgba(acc, 1.0 * a_rail), rgba(DARK_INK, 1.0 * a_rail)
        elif is_done:
            bfill, bline, bt = rgba(acc, 0.17 * a_rail), rgba(acc, 0.72 * a_rail), rgba(acc, 0.98 * a_rail)
        else:
            bfill = rgba((24, 42, 70), 0.95 * a_rail)
            bline = rgba((48, 74, 112), 0.95 * a_rail)
            bt = rgba((122, 143, 172), 0.95 * a_rail)
        c.circle(bcx, bcy, 11, fill=bfill, outline=bline, width=1.3)
        c.text(bcx, bcy + 4.2, str(i + 1), 12, bt, 700, anchor="ms")

        # title & subtitle
        tx = RX + 48
        up_t = rgba((126, 146, 175), 0.95 * a_rail)
        act_t = rgba(TEXT, 1.0 * a_rail)
        done_t = rgba((212, 226, 242), 0.96 * a_rail)
        tcol = lerp_col(lerp_col(up_t, act_t, p_act), done_t, p_done)
        up_s = rgba((92, 113, 144), 0.95 * a_rail)
        act_s = rgba((203, 219, 238), 1.0 * a_rail)
        done_s = rgba((155, 175, 201), 0.96 * a_rail)
        scol = lerp_col(lerp_col(up_s, act_s, p_act), done_s, p_done)
        c.text(tx, ry + 22.5, titles[i], 14.5, tcol, 600, anchor="ls", alpha=a_rail)

        if i == 0:
            c.text(tx, ry + 40.5, subs[0], 12, scol, 500, anchor="ls", alpha=a_rail)
        elif i == 1:
            c.text(tx, ry + 40.5, subs[1], 12, scol, 500, anchor="ls", alpha=a_rail)
        elif i == 2:
            # formula reveals when step 3 activates
            fa = ease_out(seg(t, T_STEP3, T_STEP3 + 0.36)) * a_rail
            if fa > 0.002:
                c.rrect(RX + 46, ry + 37, RW - 56, 25, r=6.5,
                        fill=rgba((8, 17, 31), 0.82 * fa),
                        outline=rgba(GREEN, 0.28 * fa), width=1.0)
                c.text(RX + 55, ry + 54, S3_FORMULA_3, 12, (228, 240, 255), 500,
                       anchor="ls", alpha=fa, font="mono")
            # outcome badge: ✓ use zoom
            oa = ease_out(seg(t, T_OUTCOME, T_OUTCOME + 0.34)) * a_rail
            if oa > 0.002:
                out = "✓ use zoom"
                ow = c.text_width(out, 11, 600) + 18
                c.rrect(RX + RW - 12 - ow, ry + 10, ow, 21, r=10.5,
                        fill=rgba(GREEN, 0.16 * oa), outline=rgba(GREEN, 0.62 * oa), width=1.1)
                c.text(RX + RW - 12 - ow / 2, ry + 24.4, out, 11, GREEN_LIGHT, 600,
                       anchor="ms", alpha=oa)
        elif i == 3:
            fa = ease_out(seg(t, T_STEP4, T_STEP4 + 0.36)) * a_rail
            if fa > 0.002:
                c.text(tx, ry + 43.5, S3_FORMULA_4, 13, GREEN_PALE, 500,
                       anchor="ls", alpha=fa, font="mono")

        # done tick at top-right for steps 1 and 2 (step 3 has the use-zoom badge)
        if i in (0, 1) and p_done > 0.002:
            c.text(RX + RW - 16, ry + 24, "✓", 12.5, rgba(acc, 0.9 * p_done), 600,
                   anchor="rs", alpha=p_done)

    # ---------------- bottom decision strip
    a_strip = ease_out(seg(t, 0.10, 0.55))
    if a_strip > 0:
        sx, sy, sw, sh = 60.0, 454.0, 840.0, 40.0
        c.rrect(sx, sy, sw, sh, r=12, fill=rgba((14, 26, 46), 0.96 * a_strip),
                outline=rgba((96, 130, 180), 0.26 * a_strip), width=1.1)

        def strip_content(j, alpha, dx):
            if alpha <= 0.002:
                return
            acc = GREEN_LIGHT if j >= 2 else BLUE_LIGHT
            labels = ["STEP 1 · PASS-1", "STEP 2 · ZOOM", "STEP 3 · DECIDE", "STEP 4 · CLICK"]
            c.text_tracked(sx + 16 + dx, sy + 24.5, labels[j], 9.5, acc, 600, 1.15,
                           anchor="ls", alpha=alpha * 0.98)
            c.line(sx + 150 + dx, sy + 10, sx + 150 + dx, sy + 30,
                   fill=rgba((136, 166, 208), 0.20 * alpha), width=1)
            mx = sx + 166 + dx
            if j == 0:
                c.text(mx, sy + 25.5, "Full image → point xy1 + mean token logprob lp1",
                       15, TEXT, 600, anchor="ls", alpha=alpha)
                c.text(sx + sw - 14, sy + 24.5, "greedy · 0–1000 coords", 11.5, MUTED, 500,
                       anchor="rs", alpha=alpha * 0.9)
            elif j == 1:
                c.text(mx, sy + 25.5, "0.40×W × 0.40×H crop centered at xy1 → upscale to (W, H)",
                       15, TEXT, 600, anchor="ls", alpha=alpha)
                c.text(sx + sw - 14, sy + 24.5, "LANCZOS upscale · same prompt", 11.5, MUTED, 500,
                       anchor="rs", alpha=alpha * 0.9)
            elif j == 2:
                c.text(mx, sy + 25.2, S3_FORMULA_3, 15, (234, 243, 255), 500,
                       anchor="ls", alpha=alpha, font="mono")
                oa = ease_out(seg(t, T_OUTCOME, T_OUTCOME + 0.34)) * alpha
                if oa > 0.002:
                    out = "✓ use zoom"
                    ow = c.text_width(out, 11.5, 600) + 20
                    ox = sx + sw - 14 - ow
                    c.rrect(ox, sy + 8, ow, 24, r=12, fill=rgba(GREEN, 0.16 * oa),
                            outline=rgba(GREEN, 0.6 * oa), width=1.1)
                    c.text(ox + ow / 2, sy + 24.6, out, 11.5, GREEN_LIGHT, 600,
                           anchor="ms", alpha=oa)
            else:
                c.text(mx, sy + 25.2, S3_FORMULA_4, 15, GREEN_PALE, 500,
                       anchor="ls", alpha=alpha, font="mono")
                c.text(sx + sw - 14, sy + 24.5, "infeasible answer → re-ask with force prompt",
                       11.5, MUTED, 500, anchor="rs", alpha=alpha * 0.92)

        # step updates: crisp swap with a quick slide/fade-in (no glyph overlap, no dead frame)
        j = max([k for k, act in enumerate(S3_ACTS) if t >= act], default=0)
        if j > 0 and t < S3_ACTS[j] + 0.18:
            uu = ease_out(seg(t, S3_ACTS[j], S3_ACTS[j] + 0.18))
            strip_content(j, (0.35 + 0.65 * uu) * a_strip, 7 * (1 - uu))
        else:
            strip_content(j, a_strip, 0.0)

    draw_chrome(c, 2, tg, label_alpha=ease_out(seg(t, 0.04, 0.40)))


# --------------------------------------------------------------------------
# Scene 4 — closing card (21.04 .. 25.04 s)
# --------------------------------------------------------------------------
def draw_s4_decor(c, t, alpha):
    if alpha <= 0.002:
        return
    cx, cy = 480.0, 280.0
    for r, al in ((248, 0.075), (186, 0.105), (124, 0.16)):
        c.circle(cx, cy, r, outline=rgba(BLUE, al * alpha), width=1.2)
    # gentle green halo behind the hero number
    c.circle(cx, cy, 118, fill=rgba(GREEN, 0.035 * alpha))
    # side plus marks
    for px, py in ((84, 156), (876, 158), (92, 420), (872, 420)):
        c.line(px - 5, py, px + 5, py, fill=rgba(BLUE, 0.32 * alpha), width=1.3)
        c.line(px, py - 5, px, py + 5, fill=rgba(BLUE, 0.32 * alpha), width=1.3)
    # orbit dashes
    rot = t * 8.0
    for i in range(16):
        a0 = rot + i * 22.5
        c.arc(cx - 214, cy - 214, 428, 428, a0, a0 + 10.0,
              fill=rgba(GREEN, 0.22 * alpha), width=1.3)


def draw_scene4(c, t, tg):
    # content fades out at the end so the GIF loops cleanly back to S1
    fade_in = ease_out(seg(t, 0.04, 0.36))
    fade_out = 1.0 - ease_out(seg(t, 3.48, 3.88))
    body_a = fade_in * fade_out
    label_a = fade_in * fade_out
    prog_a = fade_out

    draw_s4_decor(c, t, body_a)

    CX = 480.0
    # Eyebrow pill
    a_eb = ease_out(seg(t, 0.06, 0.44)) * fade_out
    if a_eb > 0:
        dy = 10 * (1 - ease_out(seg(t, 0.06, 0.44)))
        label = "ALSO IN THE REPO · SECOND RECIPE"
        tr = 1.3
        tw = c.tracked_width(label, 10.5, 600, tr)
        pw = 16 + 11 + 9 + tw + 17
        px, py = CX - pw / 2.0, 104 + dy
        c.rrect(px, py, pw, 28, r=14, fill=rgba(GREEN, 0.10 * a_eb),
                outline=rgba(GREEN, 0.40 * a_eb), width=1.2)
        icx, icy = px + 20, py + 14
        c.circle(icx, icy, 4.4, outline=rgba(GREEN, 0.95 * a_eb), width=1.5)
        c.circle(icx, icy, 1.5, fill=rgba(GREEN, 0.95 * a_eb))
        c.text_tracked(px + 32, py + 18.2, label, 10.5, GREEN_LIGHT, 600, tr,
                       anchor="ls", alpha=a_eb)

    # Line 1: Solfan 0.8B + sys prompt
    a1 = ease_out(seg(t, 0.14, 0.56)) * fade_out
    if a1 > 0:
        dy = 14 * (1 - ease_out(seg(t, 0.14, 0.56)))
        c.text(CX, 198 + dy, "Solfan 0.8B + sys prompt", 40, TEXT, 700, anchor="ms", alpha=a1)

    # Line 2: → 61.23% SS-Pro (count-up, fixed layout)
    a2 = ease_out(seg(t, 0.34, 0.66)) * fade_out
    if a2 > 0:
        p_count = ease_out(seg(t, 0.36, 1.12))
        val = 61.23 * p_count
        num_full = "61.23%"
        w_num = c.text_width(num_full, 96, 800)
        w_arrow = c.text_width("→", 44, 700)
        w_ss = c.text_width("SS-Pro", 46, 700)
        gap1, gap2 = 14.0, 12.0
        total = w_arrow + gap1 + w_num + gap2 + w_ss
        x = CX - total / 2.0
        base_y = 296
        dy = 10 * (1 - ease_out(seg(t, 0.34, 0.86)))
        base_y += dy
        # arrow
        c.text(x, base_y, "→", 44, BLUE, 700, anchor="ls", alpha=a2)
        # number right-aligned inside fixed width, then SS-Pro
        nx = x + w_arrow + gap1
        c.text(nx + w_num, base_y, f"{val:.2f}%", 96, GREEN, 800, anchor="rs", alpha=a2)
        c.text(nx + w_num + gap2, base_y, "SS-Pro", 46, TEXT, 700, anchor="ls", alpha=a2)

    # Secondary line (factual context from the fact sheet)
    a3 = ease_out(seg(t, 0.92, 1.34)) * fade_out
    if a3 > 0:
        dy = 8 * (1 - ease_out(seg(t, 0.92, 1.34)))
        spans = [
            {"t": "full 1,581", "size": 14, "weight": 600, "color": TEXT_SOFT},
            {"t": "  ·  single 53.45% → gated ", "size": 14, "weight": 500, "color": MUTED},
            {"t": "61.23%", "size": 14, "weight": 600, "color": GREEN_LIGHT},
        ]
        w_tot = c.rich_width(spans)
        c.rich(CX - w_tot / 2.0, 338 + dy, spans, alpha=a3)

    # CTA card: [★] code · prompts · results → github.com/...
    a_cta = ease_out(seg(t, 1.06, 1.50)) * fade_out
    if a_cta > 0:
        dy = 14 * (1 - ease_out(seg(t, 1.06, 1.50)))
        cy = 400 + dy
        h = 62.0
        pad = 22.0
        icon_d = 34.0
        gap = 14.0
        t1 = "code · prompts · results"
        t2 = " → "
        t3 = "github.com/a2783187493-boop/skydive-grounder"
        w1 = c.text_width(t1, 17, 600)
        w2 = c.text_width(t2, 17, 600)
        w3 = c.text_width(t3, 16, 500, font="mono")
        w_txt = w1 + w2 + w3
        w_card = pad + icon_d + gap + w_txt + 18 + icon_d + pad
        x = CX - w_card / 2.0
        y = cy - h / 2.0
        # subtle glow + card
        beat = 0.5 + 0.5 * math.sin(2 * math.pi * (t - 1.5) / 1.7)
        c.rrect(x - 3, y - 3, w_card + 6, h + 6, r=19, fill=rgba(BLUE, 0.05 * a_cta))
        c.rrect(x, y, w_card, h, r=16, fill=rgba((15, 31, 55), 0.95 * a_cta),
                outline=rgba(BLUE, (0.42 + 0.14 * beat) * a_cta), width=1.35)
        # star badge
        scx, scy = x + pad + icon_d / 2.0, cy
        c.circle(scx, scy, icon_d / 2.0, fill=rgba(BLUE, 0.15 * a_cta),
                 outline=rgba(BLUE, 0.50 * a_cta), width=1.2)
        c.text(scx, scy + 5.8, "★", 17, BLUE_LIGHT, 600, anchor="ms", alpha=a_cta)
        # text spans, baseline aligned
        tx = x + pad + icon_d + gap
        ty = cy + 6.0
        spans = [
            {"t": t1, "size": 17, "weight": 600, "color": TEXT},
            {"t": t2, "size": 17, "weight": 600, "color": BLUE},
            {"t": t3, "size": 16, "weight": 500, "color": BLUE_LIGHT, "font": "mono"},
        ]
        end_x = c.rich(tx, ty, spans, alpha=a_cta)
        # underline grows under the URL
        ua = ease_out(seg(t, 1.32, 1.80)) * fade_out
        if ua > 0:
            c.line(tx + w1 + w2 + 1, ty + 6, tx + w1 + w2 + 1 + (w3 - 2) * ua, ty + 6,
                   fill=rgba(BLUE, 0.42 * ua), width=1.2)
        # trailing diagonal arrow badge
        acx = x + w_card - pad - icon_d / 2.0
        c.circle(acx, cy, icon_d / 2.0, fill=rgba(BLUE, 0.92 * a_cta))
        arr_col = rgba((8, 20, 36), 0.98 * a_cta)
        c.polyline([(acx - 4.5, cy + 4.5), (acx + 4.5, cy - 4.5)], fill=arr_col, width=2.1)
        c.polyline([(acx - 3.5, cy - 4.5), (acx + 4.5, cy - 4.5), (acx + 4.5, cy + 3.5)],
                   fill=arr_col, width=2.1)

    draw_chrome(c, 3, tg, label_alpha=label_a, progress_alpha=prog_a)


# --------------------------------------------------------------------------
# Frame rendering & cross-fades
# --------------------------------------------------------------------------
SCENE_FUNCS = [draw_scene1, draw_scene2, draw_scene3, draw_scene4]


def render_scene(idx, local_t, tg, out_w=960, out_h=540):
    t = clamp(local_t, 0.0, SCENE_DURS[idx])
    c = new_main_canvas(out_w, out_h)
    SCENE_FUNCS[idx](c, t, tg)
    return c.finalize()


def scene_index_at(tg):
    idx = 0
    for i, st in enumerate(SCENE_STARTS):
        if tg >= st - 1e-9:
            idx = i
    return idx


def render_backdrop(tg, out_w=960, out_h=540):
    """Clean background + persistent header/progress (no scene label or body)."""
    c = new_main_canvas(out_w, out_h)
    draw_chrome(c, 0, tg, label_alpha=0.0, progress_alpha=1.0)
    return c.finalize()


def render_frame(tg, out_w=960, out_h=540):
    """Render one global timestamp.

    Scene changes fade through the clean backdrop: the outgoing scene fades
    out over 0.16 s, one clean backdrop frame marks the chapter break, then
    the incoming scene fades in over 0.16 s. This avoids double-exposed text
    and grey mid-blends on the bright mock screenshot.
    """
    for bi, b in enumerate(BOUNDARIES):
        if b - TRANS_HALF <= tg < b:
            u = smoothstep(seg(tg, b - TRANS_HALF, b))
            old = render_scene(bi, SCENE_DURS[bi], tg, out_w, out_h)
            bg = render_backdrop(tg, out_w, out_h)
            return Image.blend(old, bg, u)
        if b <= tg < b + TRANS_HALF:
            u = smoothstep(seg(tg, b, b + TRANS_HALF))
            new = render_scene(bi + 1, clamp(tg - SCENE_STARTS[bi + 1], 0.0, SCENE_DURS[bi + 1]),
                               tg, out_w, out_h)
            bg = render_backdrop(tg, out_w, out_h)
            return Image.blend(bg, new, u)
    idx = scene_index_at(tg)
    return render_scene(idx, tg - SCENE_STARTS[idx], tg, out_w, out_h)


def render_cover(out_w=1280, out_h=720, t_local=2.90):
    c = new_main_canvas(out_w, out_h)
    draw_scene1(c, t_local, t_local)
    return c.finalize()


# --------------------------------------------------------------------------
# GIF palette + export
# --------------------------------------------------------------------------
# Brand and key mock-UI colours pinned in the shared palette so the adaptive
# quantiser cannot wash out #60a5fa / #34d399 or the light screenshot.
FIXED_PALETTE = [
    BG, (8, 15, 28), (15, 29, 52), (18, 33, 58), (28, 47, 77), (30, 49, 80),
    TEXT, TEXT_SOFT, (255, 255, 255), MUTED, MUTED_DIM,
    BLUE, BLUE_LIGHT, GREEN, GREEN_LIGHT, GREEN_PALE, DARK_INK,
    (37, 99, 235), (29, 78, 200), (15, 23, 42), (51, 65, 85), (100, 116, 139),
    (148, 163, 184), (232, 236, 244), (243, 246, 251), (246, 248, 252),
    (5, 150, 105), (255, 95, 87), (254, 188, 46), (40, 200, 64),
    (76, 120, 178), (42, 73, 117), (74, 188, 202), (16, 36, 61), (15, 41, 47),
    # ramp steps so the "ours" blue->green bar and the steel-blue bars stay smooth
    *[lerp_col(BLUE, GREEN, k / 8.0) for k in range(1, 8)],
    *[lerp_col((76, 120, 178), (42, 73, 117), k / 3.0) for k in range(1, 3)],
]


def build_palette(frames, colors=256):
    """One shared adaptive palette from a contact sheet + pinned brand colours."""
    fixed = list(dict.fromkeys(FIXED_PALETTE))
    n_adapt = max(16, colors - len(fixed))
    n = len(frames)
    picks = set(range(0, n, 8))
    picks.update([0, 24, 44, 50, 56, 74, 96, 112, 130, 149, 152, 166, 184,
                  202, 218, 232, 244, 258, 262, 268, 284, 300, 311, 312])
    picks = sorted(i for i in picks if 0 <= i < n)
    tw, th, cols = 240, 135, 8
    rows = math.ceil(len(picks) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * th), BG)
    for k, i in enumerate(picks):
        thumb = frames[i].resize((tw, th), Image.Resampling.BILINEAR)
        sheet.paste(thumb, ((k % cols) * tw, (k // cols) * th))
    pal = sheet.quantize(colors=n_adapt, method=Image.Quantize.MEDIANCUT,
                         dither=Image.Dither.NONE)
    entries = pal.getpalette()[: n_adapt * 3]
    for col in fixed:
        entries.extend(col[:3])
    if len(entries) < 768:
        entries.extend([0] * (768 - len(entries)))
    out = Image.new("P", (1, 1))
    out.putpalette(entries[:768])
    return out


def export_gif(frames, out_path, colors=256):
    pal = build_palette(frames, colors=colors)
    p_frames = [fr.quantize(palette=pal, dither=Image.Dither.NONE) for fr in frames]
    p_frames[0].save(
        out_path, format="GIF", save_all=True, append_images=p_frames[1:],
        duration=int(round(DT * 1000)), loop=0, optimize=True, disposal=1,
    )


def write_preview(directory, out_w=960, out_h=540):
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    stamps = [
        ("s1_early", 0.9), ("s1_mid", 2.9),
        ("s2_early", 5.2), ("s2_mid", 7.0), ("s2_end", 11.2),
        ("s3_instruction", 12.8), ("s3_pass1", 13.7), ("s3_crop", 14.7),
        ("s3_zoom_mid", 15.65), ("s3_zoom_done", 16.45), ("s3_pass2", 17.55),
        ("s3_outcome", 18.2), ("s3_final", 19.2),
        ("s4_mid", 22.2), ("s4_end", 23.8), ("s4_fade", 24.9),
    ]
    for name, tg in stamps:
        render_frame(tg, out_w, out_h).save(d / f"{name}_{tg:05.2f}.png")
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preview-dir", default=None, help="optionally dump key frames as PNGs")
    ap.add_argument("--colors", type=int, default=256, help="GIF palette size (default 256)")
    ap.add_argument("--skip-gif", action="store_true", help="only build the cover")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    t0 = time.time()

    if args.preview_dir:
        write_preview(args.preview_dir)
        print(f"preview frames written to {args.preview_dir} ({time.time() - t0:.1f}s)")

    # Cover first (fast feedback)
    cover = render_cover(1280, 720, 2.90)
    cover_path = here / "cover.png"
    cover.save(cover_path, format="PNG", optimize=True)
    print(f"wrote {cover_path} ({cover.size[0]}x{cover.size[1]}, {cover_path.stat().st_size / 1024:.1f} KB)")

    if args.skip_gif:
        return

    frames = []
    for i in range(N_FRAMES):
        tg = i * DT
        frames.append(render_frame(tg, 960, 540))
        if i % 25 == 0 or i == N_FRAMES - 1:
            print(f"  frame {i + 1:3d}/{N_FRAMES}  t={tg:5.2f}s  ({time.time() - t0:.1f}s)", flush=True)

    gif_path = here / "demo.gif"
    export_gif(frames, gif_path, colors=args.colors)
    size_mb = gif_path.stat().st_size / (1024 * 1024)
    print(f"wrote {gif_path} (rendered {len(frames)} frames, {TOTAL:.2f}s, "
          f"{size_mb:.2f} MB, palette={args.colors})")

    # sanity check by re-opening the GIF (Pillow merges identical trailing frames)
    with Image.open(gif_path) as im:
        n = 0
        dur = 0
        while True:
            n += 1
            dur += im.info.get("duration", 0)
            try:
                im.seek(im.tell() + 1)
            except EOFError:
                break
        encoded = getattr(im, "n_frames", n)
        print(f"verified GIF: {im.size[0]}x{im.size[1]}, {encoded} encoded frames, "
              f"{dur / 1000:.2f}s loop, {gif_path.stat().st_size / (1024 * 1024):.2f} MB")
    print(f"done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()