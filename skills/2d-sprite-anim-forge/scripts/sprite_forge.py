#!/usr/bin/env python3
"""2D Sprite Animation Forge — Unified CLI & Python Toolkit.

Author: shiliyu (https://github.com/shiliyu1991-lang/gameskills)
License: MIT

Distilled and rewritten cleanly for Cocos Creator (2.x / 3.x), WeChat Mini-Games,
and indie 2D engines. Algorithmic ideas such as weighted-YCbCr soft-matte chroma
keying, OKLab height-banded color locking, and majority-vote hi-bit pixelization
are inspired by MIT-licensed open-source sprite pipelines (including
agent-sprite-forge), rebuilt here as a lean, zero-bloat single-file toolkit.

Subcommands:
  key         Weighted-YCbCr soft-matte chroma keyer with border-ring key estimation,
              luma-preserving local despill, protected colors, and light/dark edge QA.
  spill       Pre-slice grid crossing & edge-clip detector with visual overlay.
  slice       Valley/gutter-aware multi-row sheet slicer with cross-action unified
              scale & foot-baseline/torso-X profiles (scale_profile.json).
  color-lock  OKLab 5-band chroma color locking against a master still + still-pixel
              temporal smoothing (preserves lightness L and alpha 100%).
  loop        Seamless gait loop selector or motion-energy one-shot hit retimer
              (accepts frame directories or optional --from-video when ffmpeg exists).
  hibit       Flat-art-to-true-pixel-art converter (shared K-Means++ palette,
              majority-vote downscale, temporal hysteresis, eye-safe despeckle,
              auto-tinted 1px outline) + quick chapter/elite hue recoloring.
  qa          Numeric + visual animation QA (contact sheet, GIF, onion-skin,
              light/dark edge check, baseline drift, jitter, duplicate detection).
  lineup      Multi-character / cross-action ground-line height & area ratio sheet.
  export      Compact 256-color sprite sheet PNG + Cocos format=2 .plist +
              UUID-preserving .plist.meta update + universal anim_manifest.json.

Dependencies: Pillow, numpy (scipy and ffmpeg are strictly optional).
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

DECLARED_KEYS: dict[str, tuple[int, int, int]] = {
    "magenta": (255, 0, 255),
    "green": (0, 255, 0),
    "blue": (0, 0, 255),
}

_LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)
_YCC = np.array(
    [
        [0.299, 0.587, 0.114],
        [-0.168736, -0.331264, 0.5],
        [0.5, -0.418688, -0.081312],
    ],
    dtype=np.float32,
)
_RGB_W = np.sqrt(np.array([0.30, 0.59, 0.11], dtype=np.float32))


# ---------------------------------------------------------------------------
# Color space & image helpers
# ---------------------------------------------------------------------------
def parse_hex_color(value: str) -> tuple[int, int, int]:
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6 or any(c not in "0123456789abcdefABCDEF" for c in s):
        raise ValueError(f"Invalid hex color: {value!r}")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def hex_color(rgb: Sequence[float]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(int(np.clip(round(float(v)), 0, 255)) for v in rgb[:3]))


def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """Convert sRGB (0..255, shape ..., 3) to OKLab (Ottosson 2020), float64."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    lms = lin @ np.array(
        [
            [0.4122214708, 0.2119034982, 0.0883024619],
            [0.5363325363, 0.6806995451, 0.2817188376],
            [0.0514459929, 0.1073969566, 0.6299787005],
        ],
        dtype=np.float64,
    )
    lms = np.cbrt(np.maximum(lms, 0.0))
    return lms @ np.array(
        [
            [0.2104542553, 1.9779984951, 0.0259040371],
            [0.7936177850, -2.4285922050, 0.7827717662],
            [-0.0040720468, 0.4505937099, -0.8086757660],
        ],
        dtype=np.float64,
    )


def oklab_to_srgb(lab: np.ndarray) -> np.ndarray:
    """Convert OKLab (..., 3) to uint8 sRGB (0..255)."""
    lab = np.asarray(lab, dtype=np.float64)
    lms = lab @ np.array(
        [
            [1.0, 1.0, 1.0],
            [0.3963377774, -0.1055613458, -0.0894841775],
            [0.2158037573, -0.0638541728, -1.2914855480],
        ],
        dtype=np.float64,
    )
    lms = lms ** 3
    lin = lms @ np.array(
        [
            [4.0767416621, -1.2684380046, -0.0041960863],
            [-3.3077115913, 2.6097574011, -0.7034186147],
            [0.2309699292, -0.3413193965, 1.7076147010],
        ],
        dtype=np.float64,
    )
    lin = np.clip(lin, 0.0, 1.0)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1.0 / 2.4) - 0.055)
    return np.clip(np.round(srgb * 255.0), 0, 255).astype(np.uint8)


def save_png(img: Image.Image, path: str | Path, quantize: bool = False) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    rgba = img.convert("RGBA")
    if quantize:
        rgba.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG).save(
            p, optimize=True
        )
    else:
        rgba.save(p, optimize=True)


def premultiplied_resize(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Resize straight-alpha RGBA in float32 premultiplied space using non-negative filtering.

    Avoids both LANCZOS/BICUBIC negative-lobe color ringing and 8-bit un-premultiply quantization spikes.
    """
    w, h = max(1, int(size[0])), max(1, int(size[1]))
    rgba = np.asarray(img.convert("RGBA"), dtype=np.float32)
    alpha = rgba[..., 3] / 255.0
    # Use BOX for strong downscales (<=0.5x) and BILINEAR otherwise: both are strictly non-negative
    resampler = Image.Resampling.BOX if (w <= img.width * 0.5 and h <= img.height * 0.5) else Image.Resampling.BILINEAR
    a_out = np.asarray(Image.fromarray(alpha, mode="F").resize((w, h), resampler), dtype=np.float32)
    a_out = np.clip(a_out, 0.0, 1.0)
    rgb_out = np.zeros((h, w, 3), dtype=np.float32)
    valid = a_out > (2.0 / 255.0)
    for c in range(3):
        pm_c = rgba[..., c] * alpha
        res_c = np.asarray(Image.fromarray(pm_c, mode="F").resize((w, h), resampler), dtype=np.float32)
        rgb_out[..., c] = np.where(valid, res_c / np.maximum(a_out, 1e-6), 0.0)
    a8 = np.where(valid, np.clip(np.round(a_out * 255.0), 0, 255), 0).astype(np.uint8)
    rgb8 = np.where(valid[..., None], np.clip(np.round(rgb_out), 0, 255), 0).astype(np.uint8)
    return Image.fromarray(np.dstack([rgb8, a8]), "RGBA")


def natural_sort_key(text: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def list_frame_files(folder: str | Path, pattern: str = "*.png") -> list[Path]:
    d = Path(folder)
    if not d.is_dir():
        raise FileNotFoundError(f"Frame directory not found: {d}")
    files = [p for p in d.iterdir() if p.is_file() and fnmatch.fnmatch(p.name.lower(), pattern.lower())]
    files.sort(key=lambda p: natural_sort_key(p.name))
    if not files:
        raise ValueError(f"No frames matching {pattern!r} in {d}")
    return files


def label_components(mask: np.ndarray, connectivity: int = 8) -> tuple[np.ndarray, int]:
    """Label connected components in a 2D boolean mask (uses scipy if installed, else BFS fallback)."""
    mask = np.asarray(mask, dtype=bool)
    try:
        from scipy import ndimage

        struct = np.ones((3, 3), dtype=int) if connectivity == 8 else ndimage.generate_binary_structure(2, 1)
        lab, n = ndimage.label(mask, structure=struct)
        return lab.astype(np.int32), int(n)
    except ImportError:
        h, w = mask.shape
        lab = np.zeros((h, w), dtype=np.int32)
        offsets = (
            ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
            if connectivity == 8
            else ((-1, 0), (1, 0), (0, -1), (0, 1))
        )
        cur = 0
        for sy in range(h):
            for sx in range(w):
                if not mask[sy, sx] or lab[sy, sx] != 0:
                    continue
                cur += 1
                q = deque([(sy, sx)])
                lab[sy, sx] = cur
                while q:
                    cy, cx = q.popleft()
                    for dy, dx in offsets:
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and lab[ny, nx] == 0:
                            lab[ny, nx] = cur
                            q.append((ny, nx))
        return lab, cur


def _grow8(mask: np.ndarray) -> np.ndarray:
    g = mask.copy()
    g[:, 1:] |= mask[:, :-1]
    g[:, :-1] |= mask[:, 1:]
    r = g.copy()
    r[1:] |= g[:-1]
    r[:-1] |= g[1:]
    return r


def _distance_chebyshev(mask: np.ndarray, cap: int) -> np.ndarray:
    """Capped Chebyshev distance from True pixels in mask (uint8, values 0..cap+1)."""
    dist = np.where(mask, 0, cap + 1).astype(np.uint8)
    frontier = mask.copy()
    for step in range(1, cap + 1):
        nxt = _grow8(frontier)
        newly = nxt & (dist > step)
        if not newly.any():
            break
        dist[newly] = step
        frontier = nxt
    return dist


def _box_sum(arr: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return arr.astype(np.float32)
    h, w = arr.shape
    integ = np.zeros((h + 1, w + 1), dtype=np.float64)
    integ[1:, 1:] = arr.astype(np.float64).cumsum(0).cumsum(1)
    y0 = np.clip(np.arange(h) - radius, 0, h)
    y1 = np.clip(np.arange(h) + radius + 1, 0, h)
    x0 = np.clip(np.arange(w) - radius, 0, w)
    x1 = np.clip(np.arange(w) + radius + 1, 0, w)
    return (integ[y1][:, x1] - integ[y0][:, x1] - integ[y1][:, x0] + integ[y0][:, x0]).astype(np.float32)


def _box_max(arr: np.ndarray, radius: int) -> np.ndarray:
    res = arr.copy()
    for _ in range(radius):
        g = res.copy()
        np.maximum(g[:, 1:], res[:, :-1], out=g[:, 1:])
        np.maximum(g[:, :-1], res[:, 1:], out=g[:, :-1])
        s = g.copy()
        np.maximum(s[1:], g[:-1], out=s[1:])
        np.maximum(s[:-1], g[1:], out=s[:-1])
        res = s
    return res


# ---------------------------------------------------------------------------
# 1. Weighted-YCbCr Soft-Matte Chroma Keyer
# ---------------------------------------------------------------------------
def _key_channels(key_rgb: np.ndarray) -> tuple[tuple[int, ...], tuple[int, ...], float]:
    high = tuple(int(c) for c in np.flatnonzero(key_rgb > 127.5))
    low = tuple(int(c) for c in np.flatnonzero(key_rgb <= 127.5))
    if not high or not low:
        # Neutral key fallback (e.g. near-white): treat brightest channel as high
        hi = int(np.argmax(key_rgb))
        high = (hi,)
        low = tuple(c for c in range(3) if c != hi)
    luma_gain = float(sum(_LUMA[c] for c in high))
    return high, low, luma_gain


def _key_dominance(rgb: np.ndarray, high: tuple[int, ...], low: tuple[int, ...]) -> np.ndarray:
    lead = rgb[..., high[0]] if len(high) == 1 else np.minimum(rgb[..., high[0]], rgb[..., high[1]])
    rest = rgb[..., low[0]] if len(low) == 1 else np.maximum(rgb[..., low[0]], rgb[..., low[1]])
    return lead - rest


def estimate_key_color(rgb: np.ndarray, declared: str = "auto", ring: int = 8) -> tuple[np.ndarray, str]:
    """Estimate real backdrop RGB from border ring to absorb AI / H.264 chroma drift."""
    h, w = rgb.shape[:2]
    r = min(ring, max(1, min(h, w) // 8))
    ring_mask = np.zeros((h, w), dtype=bool)
    ring_mask[:r] = ring_mask[-r:] = True
    ring_mask[:, :r] = ring_mask[:, -r:] = True
    samples = rgb[ring_mask].astype(np.float32)

    decl = declared.strip().lower()
    if decl == "auto":
        med = np.median(samples, axis=0)
        best_name, best_dist = "custom", 1e9
        for name, krgb in DECLARED_KEYS.items():
            d = float(np.linalg.norm(med - np.array(krgb, dtype=np.float32)))
            if d < best_dist:
                best_dist = d
                best_name = name
        target = np.array(DECLARED_KEYS[best_name], dtype=np.float32) if best_dist <= 165.0 else med
        label = best_name if best_dist <= 165.0 else "custom"
    elif decl in DECLARED_KEYS:
        target = np.array(DECLARED_KEYS[decl], dtype=np.float32)
        label = decl
    else:
        target = np.array(parse_hex_color(decl), dtype=np.float32)
        label = hex_color(target)

    dists = np.linalg.norm(samples - target, axis=1)
    cands = samples[dists <= 160.0]
    if len(cands) >= max(16, int(0.12 * len(samples))):
        est = np.median(cands, axis=0)
        close = cands[np.linalg.norm(cands - est, axis=1) <= 48.0]
        if len(close) >= 16:
            est = np.median(close, axis=0)
        high, low, _ = _key_channels(target)
        if float(_key_dominance(est, high, low)) >= 50.0 or label == "custom":
            return est.astype(np.float32), label
    return target.astype(np.float32), label


def soft_matte_key(
    img: Image.Image,
    key: str = "auto",
    mode: str = "still",
    local_bg: bool = False,
    protect_colors: Sequence[tuple[int, int, int]] = (),
    protect_tol: float = 0.065,
    interior_despill: bool = False,
    despill_band: int | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Weighted-YCbCr soft-matte chroma keyer with local adaptive luma-preserving despill."""
    rgba_in = np.asarray(img.convert("RGBA"), dtype=np.uint8)
    rgb = rgba_in[..., :3]
    native_a = rgba_in[..., 3]
    has_native_alpha = bool((native_a < 250).any())

    K, key_label = estimate_key_color(rgb, key)
    high, low, luma_gain = _key_channels(K)
    h, w = rgb.shape[:2]
    C = rgb.astype(np.float32)

    # Mode presets: video down-weights chroma due to H.264 4:2:0 subsampling smear
    if mode == "video":
        w_chroma, t_bg, t_fg, r_a, r_c, radius = 0.22, 18.0, 40.0, 3, 6, 4
    else:
        w_chroma, t_bg, t_fg, r_a, r_c, radius = 1.0, 18.0, 42.0, 3, 4, 4
    if despill_band is not None:
        r_c = max(0, int(despill_band))

    keylike, tau, kappa, temp = 0.5, 6.0, 0.6, 0.4
    a_lo, a_hi, excess_slack, ref_r, speck_steps = 0.04, 0.96, 3.0, 10, 3

    # Build optional design-color protection mask in OKLab
    guard = np.zeros((h, w), dtype=bool)
    if protect_colors:
        img_lab = srgb_to_oklab(rgb)
        prot_labs = srgb_to_oklab(np.array(protect_colors, dtype=np.uint8))
        for pl in prot_labs:
            d2 = np.sum((img_lab - pl) ** 2, axis=-1)
            guard |= d2 <= (protect_tol ** 2)

    wt = np.float32(math.sqrt(w_chroma))
    M = (_YCC * np.array([[1.0], [wt], [wt]], dtype=np.float32)).astype(np.float32)
    Minv = np.linalg.inv(M).astype(np.float32)

    S = C @ M.T
    SK = K @ M.T
    D = S - SK
    dW = np.sqrt(np.sum(D * D, axis=-1))
    m_C = _key_dominance(C, high, low)
    m_K = float(_key_dominance(K, high, low))

    bg = (dW <= t_bg) | ((m_C >= keylike * max(m_K, 1.0)) & (dW < t_fg))
    if guard.any():
        bg &= ~guard

    SKmap = None
    if local_bg:
        cnt = _box_sum(bg.astype(np.float32), 12)
        loc = np.empty_like(C)
        for ch in range(3):
            tot = _box_sum(np.where(bg, C[..., ch], 0.0), 12)
            loc[..., ch] = np.where(cnt > 0, tot / np.maximum(cnt, 1.0), K[ch])
        SKmap = loc @ M.T
        D = S - SKmap
        dW = np.sqrt(np.sum(D * D, axis=-1))
        bg = (dW <= t_bg) | ((m_C >= keylike * np.maximum(_key_dominance(loc, high, low), 1.0)) & (dW < t_fg))
        if guard.any():
            bg &= ~guard

    dist = _distance_chebyshev(bg, max(r_c, r_a + radius))
    zone_a = (~bg) & ((dist <= r_a) | (dW < t_fg))
    if guard.any():
        zone_a &= ~guard
    subject_like = (dW >= t_fg) | guard

    alpha = (~bg).astype(np.float32)
    out = C.copy()

    ys, xs = np.nonzero(zone_a)
    n = len(ys)
    if n > 0:
        SKu = SK if SKmap is None else SKmap[ys, xs]
        Du = D[ys, xs]
        du = dW[ys, xs]
        dp = dist[ys, xs]
        wsum = np.zeros(n, dtype=np.float32)
        asum = np.zeros(n, dtype=np.float32)
        csum = np.zeros((n, 3), dtype=np.float32)
        allow = tau + kappa * du
        offsets = [
            (dy, dx)
            for dy in range(-radius, radius + 1)
            for dx in range(-radius, radius + 1)
            if (dy or dx) and (dy * dy + dx * dx <= radius * radius + radius)
        ]
        for dy, dx in offsets:
            yy = np.clip(ys + dy, 0, h - 1)
            xx = np.clip(xs + dx, 0, w - 1)
            ok = (dist[yy, xx] > dp) & subject_like[yy, xx]
            if not ok.any():
                continue
            V = D[yy, xx] if SKmap is None else (S[yy, xx] - SKu)
            a = np.sum(Du * V, axis=-1) / np.maximum(np.sum(V * V, axis=-1), 1e-3)
            R = Du - a[:, None] * V
            res = np.sqrt(np.sum(R * R, axis=-1))
            ok &= (a > 0.0) & (a <= 1.0) & (res <= allow)
            wgt = np.where(ok, np.exp(-np.clip(a, 0.0, 1.0) / temp), 0.0).astype(np.float32)
            wsum += wgt
            asum += wgt * a
            csum += wgt[:, None] * C[yy, xx]

        have = wsum > 0
        a_nc = np.where(du >= t_fg, 1.0, 0.0)
        a_est = np.where(have, asum / np.maximum(wsum, 1e-30), a_nc).astype(np.float32)
        a_est = np.clip((a_est - a_lo) / (a_hi - a_lo), 0.0, 1.0).astype(np.float32)
        Fh = np.where(have[:, None], csum / np.maximum(wsum, 1e-30)[:, None], C[ys, xs])
        alpha[ys, xs] = a_est

        # Inward monotonicity: alpha never drops stepping inward from background
        for k_step in range(2, r_a + 1):
            prev = np.where(dist == k_step - 1, alpha, 0.0).astype(np.float32)
            lvl = zone_a & (dist == k_step)
            alpha[lvl] = np.maximum(alpha[lvl], _box_max(prev, 1)[lvl])
        a_est = alpha[ys, xs]

        # Reconstruct edge color: candidate chroma + un-mixed luma
        SF = Fh @ M.T
        base_y = SK[0] if SKmap is None else SKu[:, 0]
        Yu = base_y + Du[:, 0] / np.maximum(a_est, 1e-3)
        Yo = np.clip(SF[:, 0] + a_est * (Yu - SF[:, 0]), 0.0, 255.0)
        out[ys, xs] = np.clip(np.stack([Yo, SF[:, 1], SF[:, 2]], axis=-1) @ Minv.T, 0.0, 255.0)

    # Adaptive luma-preserving despill over r_c edge band
    deep = (~bg) & (dist > r_c)
    num = _box_sum(np.where(deep, np.maximum(m_C, 0.0), 0.0), ref_r)
    den = _box_sum(deep.astype(np.float32), ref_r)
    limit = np.full((h, w), excess_slack, dtype=np.float32) if interior_despill else (num / np.maximum(den, 1.0) + excess_slack)
    zone_c = (alpha > 0) if interior_despill else ((alpha > 0) & (dist <= r_c))
    if guard.any():
        zone_c &= ~guard

    excess = _key_dominance(out, high, low)
    cut = np.where(zone_c, np.maximum(0.0, excess - limit), 0.0).astype(np.float32)
    for ch in high:
        out[..., ch] -= cut
    out += (luma_gain * cut)[..., None]
    out = np.clip(out, 0.0, 255.0)

    # Hysteresis speck cleanup
    keep = alpha >= 0.5
    pos = alpha > 0
    for _ in range(speck_steps):
        keep = _grow8(keep) & pos
    alpha[pos & ~keep] = 0.0

    alpha8 = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
    if has_native_alpha:
        alpha8 = np.minimum(alpha8, native_a)
    rgba_out = np.dstack([np.clip(np.round(out), 0, 255).astype(np.uint8), alpha8])
    rgba_out[alpha8 == 0, :3] = 0

    qa = compute_matte_qa(rgba_out, K, protect_mask=guard if guard.any() else None)
    qa.update(
        {
            "declared_key": key,
            "detected_key_family": key_label,
            "estimated_key_rgb": [round(float(v), 1) for v in K],
            "estimated_key_hex": hex_color(K),
            "mode": mode,
            "protected_px": int(guard.sum()),
        }
    )
    return Image.fromarray(rgba_out, "RGBA"), qa


def compute_matte_qa(
    rgba: np.ndarray, key_rgb: np.ndarray, protect_mask: np.ndarray | None = None
) -> dict[str, Any]:
    """Measure outer-ring key spill and surviving opaque key pixels (excluding protected design colors)."""
    alpha = rgba[..., 3]
    rgb = rgba[..., :3].astype(np.float32)
    high, low, _ = _key_channels(key_rgb)
    vis = alpha > 0
    solid = alpha >= 128
    bg = alpha == 0
    ring = vis & _grow8(bg)
    if protect_mask is not None:
        ring = ring & ~protect_mask
        solid_eval = solid & ~protect_mask
    else:
        solid_eval = solid
    dom = _key_dominance(rgb, high, low)
    dist_rgb = np.linalg.norm(rgb - key_rgb.astype(np.float32), axis=-1)

    ring_count = int(ring.sum())
    spill_px = int((ring & (dom > 35.0)).sum())
    spill_ratio = (spill_px / ring_count) if ring_count > 0 else 0.0
    opaque_key_px = int((solid_eval & (dist_rgb < 55.0) & (dom > 50.0)).sum())
    coverage = float(solid.mean())

    status = "pass"
    if spill_ratio > 0.04 or opaque_key_px > 20:
        status = "fail"
    elif spill_ratio > 0.01 or opaque_key_px > 0:
        status = "warn"

    return {
        "status": status,
        "key_ring_spill_ratio": round(spill_ratio, 4),
        "key_ring_spill_px": spill_px,
        "ring_px": ring_count,
        "opaque_key_px": opaque_key_px,
        "coverage_ratio": round(coverage, 4),
    }


def make_dual_backdrop_check(img: Image.Image) -> Image.Image:
    """Render sprite side-by-side on light gray and dark charcoal backdrops to expose fringes."""
    im = img.convert("RGBA")
    w, h = im.size
    pad = 12
    out = Image.new("RGB", (w * 2 + pad * 3, h + pad * 2 + 22), (60, 64, 72))
    light = Image.new("RGBA", (w, h), (235, 238, 242, 255))
    dark = Image.new("RGBA", (w, h), (26, 29, 36, 255))
    light.alpha_composite(im)
    dark.alpha_composite(im)
    out.paste(light.convert("RGB"), (pad, pad + 20))
    out.paste(dark.convert("RGB"), (w + pad * 2, pad + 20))
    d = ImageDraw.Draw(out)
    d.text((pad, 4), "LIGHT BACKDROP (check dark/color fringe)", fill=(240, 240, 240))
    d.text((w + pad * 2, 4), "DARK BACKDROP (check white/pink/green halo)", fill=(240, 240, 240))
    return out


# ---------------------------------------------------------------------------
# 2. Pre-Slice Grid Spill Check
# ---------------------------------------------------------------------------
def check_sheet_spill(img: Image.Image, rows: int, cols: int, min_area: int = 24) -> tuple[dict[str, Any], Image.Image]:
    """Detect solid connected components crossing nominal grid lines or touching outer borders."""
    rgba = np.asarray(img.convert("RGBA"))
    h, w = rgba.shape[:2]
    solid = rgba[..., 3] >= 128
    lab, n = label_components(solid, 8)

    cell_w = w / cols
    cell_h = h / rows
    ys_all, xs_all = np.nonzero(lab)
    cell_r = np.clip((ys_all / cell_h).astype(np.int32), 0, rows - 1)
    cell_c = np.clip((xs_all / cell_w).astype(np.int32), 0, cols - 1)
    cell_id = cell_r * cols + cell_c

    cell_nonempty = np.zeros(rows * cols, dtype=bool)
    if len(cell_id):
        cell_nonempty[np.unique(cell_id)] = True

    crossings = []
    border_touches = []
    max_overhang = 0

    for comp in range(1, n + 1):
        sel = lab[ys_all, xs_all] == comp
        area = int(sel.sum())
        if area < min_area:
            continue
        cy = ys_all[sel]
        cx = xs_all[sel]
        cids = cell_id[sel]
        counts = np.bincount(cids, minlength=rows * cols)
        owner = int(np.argmax(counts))
        orow, ocol = divmod(owner, cols)
        x0, x1 = int(cx.min()), int(cx.max()) + 1
        y0, y1 = int(cy.min()), int(cy.max()) + 1

        gx0, gx1 = int(round(ocol * cell_w)), int(round((ocol + 1) * cell_w))
        gy0, gy1 = int(round(orow * cell_h)), int(round((orow + 1) * cell_h))

        over = max(0, gx0 - x0, x1 - gx1, gy0 - y0, y1 - gy1)
        if over > 0:
            max_overhang = max(max_overhang, over)
            crossings.append(
                {
                    "owner_cell": [orow, ocol],
                    "area_px": area,
                    "overhang_px": int(over),
                    "bbox": [x0, y0, x1, y1],
                }
            )
        if x0 <= 0 or y0 <= 0 or x1 >= w or y1 >= h:
            border_touches.append({"owner_cell": [orow, ocol], "bbox": [x0, y0, x1, y1]})

    empty_cells = [[i // cols, i % cols] for i in range(rows * cols) if not cell_nonempty[i]]
    status = "pass"
    if max_overhang > 8 or border_touches or empty_cells:
        status = "fail" if (border_touches or empty_cells or max_overhang > 16) else "warn"
    elif max_overhang > 0:
        status = "warn"

    # Build diagnostic overlay
    vis = Image.new("RGBA", (w, h), (38, 42, 50, 255))
    vis.alpha_composite(img.convert("RGBA"))
    d = ImageDraw.Draw(vis)
    for c in range(1, cols):
        gx = int(round(c * cell_w))
        d.line([(gx, 0), (gx, h)], fill=(80, 220, 255, 220), width=2)
    for r in range(1, rows):
        gy = int(round(r * cell_h))
        d.line([(0, gy), (w, gy)], fill=(80, 220, 255, 220), width=2)
    for cr in crossings:
        x0, y0, x1, y1 = cr["bbox"]
        d.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(255, 65, 65, 255), width=2)
        d.text((x0 + 3, max(2, y0 - 12)), f"spill {cr['overhang_px']}px", fill=(255, 230, 80, 255))
    for r, c in empty_cells:
        d.rectangle(
            (int(c * cell_w) + 4, int(r * cell_h) + 4, int((c + 1) * cell_w) - 4, int((r + 1) * cell_h) - 4),
            outline=(255, 165, 0, 255),
            width=3,
        )

    report = {
        "status": status,
        "sheet_size": [w, h],
        "grid": [rows, cols],
        "max_overhang_px": int(max_overhang),
        "crossings": crossings,
        "border_touches": border_touches,
        "empty_cells": empty_cells,
    }
    return report, vis.convert("RGB")


# ---------------------------------------------------------------------------
# 3. Gutter-Aware Slicing & Cross-Action Unified Scale Profile
# ---------------------------------------------------------------------------
def _find_valley_cuts(proj: np.ndarray, n: int, search_frac: float = 0.14) -> list[int]:
    L = len(proj)
    cuts = [0]
    smooth = np.convolve(proj.astype(np.float32), np.ones(5, dtype=np.float32) / 5.0, mode="same")
    for k in range(1, n):
        nom = int(round(L * k / n))
        span = max(2, int(round(L * search_frac / max(1, n / 2.0))))
        lo = max(1, nom - span)
        hi = min(L - 1, nom + span)
        window = smooth[lo:hi]
        zeros = np.flatnonzero(proj[lo:hi] == 0)
        if len(zeros) > 0:
            # Prefer exact blank valley closest to nominal cut
            best_rel = int(zeros[np.argmin(np.abs((lo + zeros) - nom))])
        else:
            best_rel = int(np.argmin(window))
        cuts.append(lo + best_rel)
    cuts.append(L)
    return cuts


def _isolate_cell(cell: Image.Image, edge_ratio: float = 0.22) -> Image.Image:
    """Drop small blobs touching cell boundaries (neighboring frame weapons/tails)."""
    arr = np.asarray(cell.convert("RGBA")).copy()
    a_bin = arr[..., 3] > 32
    dil = np.asarray(
        Image.fromarray((a_bin * 255).astype(np.uint8), "L").filter(ImageFilter.MaxFilter(7))
    ) > 0
    lab, n = label_components(dil, 8)
    if n <= 1:
        return cell
    sizes = [int(np.sum(a_bin & (lab == k))) for k in range(1, n + 1)]
    big = max(sizes) if sizes else 0
    h, w = lab.shape
    keep = np.zeros_like(a_bin)
    for k in range(1, n + 1):
        mask_k = lab == k
        ys, xs = np.nonzero(mask_k)
        if len(xs) == 0:
            continue
        touches = (xs.min() == 0) or (xs.max() == w - 1) or (ys.min() == 0) or (ys.max() == h - 1)
        if not (touches and sizes[k - 1] < big * edge_ratio):
            keep |= mask_k
    arr[..., 3] = np.where(keep, arr[..., 3], 0)
    arr[arr[..., 3] == 0, :3] = 0
    return Image.fromarray(arr, "RGBA")


def _measure_body(cell: Image.Image) -> dict[str, Any] | None:
    a = np.asarray(cell.getchannel("A"))
    solid = a >= 24
    ys, xs = np.nonzero(solid)
    if len(xs) == 0:
        return None
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    h = y1 - y0
    # Torso core columns (vertical occupancy >= 55% within 22%-72% height band)
    # ignores thin outstretched swords, spears, tails, or arms!
    t0 = y0 + int(h * 0.22)
    t1 = y0 + max(t0 - y0 + 1, int(h * 0.72))
    band = solid[t0:t1, x0:x1]
    col_fill = band.mean(axis=0) if band.size else np.array([])
    core_cols = np.flatnonzero(col_fill >= 0.55)
    if len(core_cols) >= 3:
        torso_cx = float(x0 + core_cols.mean())
    else:
        head_sel = (ys >= y0) & (ys <= y0 + max(1, int(h * 0.35)))
        torso_cx = float(xs[head_sel].mean()) if head_sel.any() else float(xs.mean())
    return {
        "bbox": (x0, y0, x1, y1),
        "w": x1 - x0,
        "h": h,
        "feet_y": float(y1),
        "torso_cx": torso_cx,
        "bbox_cx": 0.5 * (x0 + x1),
    }


def slice_and_align_sheet(
    img: Image.Image,
    rows: int,
    cols: int,
    names: Sequence[str] | None,
    target_height: int = 200,
    canvas_spec: str = "auto",
    align: str = "bottom",
    root_x: str = "torso",
    pad: int = 6,
    gutter_search: float = 0.14,
    isolate: bool = True,
    scale_profile: dict[str, Any] | None = None,
) -> tuple[dict[str, Image.Image], dict[str, Any], list[str]]:
    """Slice sheet with blank-valley cuts and lock unified scale + foot/torso anchor across frames."""
    rgba = img.convert("RGBA")
    a = np.asarray(rgba.getchannel("A")) > 24
    row_proj = a.sum(axis=1)
    y_cuts = _find_valley_cuts(row_proj, rows, search_frac=gutter_search)

    raw_cells: list[tuple[str, Image.Image, dict[str, Any]]] = []
    warnings: list[str] = []
    idx = 0
    for r in range(rows):
        y0, y1 = y_cuts[r], y_cuts[r + 1]
        col_proj = a[y0:y1, :].sum(axis=0)
        x_cuts = _find_valley_cuts(col_proj, cols, search_frac=gutter_search)
        for c in range(cols):
            name = names[idx] if (names and idx < len(names)) else f"frame_{idx:02d}"
            idx += 1
            if names and idx > len(names):
                continue
            cell = rgba.crop((x_cuts[c], y0, x_cuts[c + 1], y1))
            if isolate:
                cell = _isolate_cell(cell)
            m = _measure_body(cell)
            if m is None:
                warnings.append(f"empty cell {name} at r={r}, c={c}")
                continue
            raw_cells.append((name, cell, m))

    if not raw_cells:
        raise ValueError("No non-empty cells detected in sheet.")

    if scale_profile is not None:
        scale = float(scale_profile["scale"])
        align = str(scale_profile.get("align", align))
        root_x = str(scale_profile.get("root_x", root_x))
        pad = int(scale_profile.get("pad", pad))
    else:
        # Use median/75th-percentile height so one raised sword doesn't shrink the whole cast
        ref_h = float(np.percentile([m["h"] for _, _, m in raw_cells], 75))
        scale = target_height / max(1.0, ref_h)

    # Determine required canvas extents after scaling
    max_left = 0.0
    max_right = 0.0
    max_h = 0.0
    for _, _, m in raw_cells:
        cx = m["torso_cx"] if root_x == "torso" else m["bbox_cx"]
        x0, y0, x1, y1 = m["bbox"]
        max_left = max(max_left, (cx - x0) * scale)
        max_right = max(max_right, (x1 - cx) * scale)
        max_h = max(max_h, m["h"] * scale)

    if canvas_spec == "auto":
        if scale_profile and scale_profile.get("canvas"):
            pw, ph = scale_profile["canvas"]
            out_w = max(int(pw), int(math.ceil(max(max_left, max_right) * 2 + pad * 2)))
            out_h = max(int(ph), int(math.ceil(max_h + pad * 2)))
        else:
            out_w = int(math.ceil(max(max_left, max_right) * 2 + pad * 2))
            out_h = int(math.ceil(max_h + pad * 2))
            # Round up to even dimensions
            out_w += out_w % 2
            out_h += out_h % 2
    else:
        parts = canvas_spec.lower().split("x")
        if len(parts) != 2:
            raise ValueError(f"--canvas must be 'auto' or 'WxH', got {canvas_spec!r}")
        out_w, out_h = int(parts[0]), int(parts[1])

    frames: dict[str, Image.Image] = {}
    for name, cell, m in raw_cells:
        x0, y0, x1, y1 = m["bbox"]
        cropped = cell.crop((x0, y0, x1, y1))
        nw = max(1, int(round(cropped.width * scale)))
        nh = max(1, int(round(cropped.height * scale)))
        resized = premultiplied_resize(cropped, (nw, nh))

        cx_rel = ((m["torso_cx"] if root_x == "torso" else m["bbox_cx"]) - x0) * scale
        px = int(round(out_w / 2.0 - cx_rel))
        py = (out_h - pad - nh) if align == "bottom" else int(round((out_h - nh) / 2.0))

        canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        canvas.alpha_composite(resized, (px, py))
        bb = canvas.getchannel("A").point(lambda v: 255 if v >= 16 else 0).getbbox()
        if bb and (bb[0] <= 0 or bb[1] <= 0 or bb[2] >= out_w or bb[3] >= out_h):
            warnings.append(f"frame {name} touches canvas edge {bb} on {out_w}x{out_h}")
        frames[name] = canvas

    profile_out = {
        "schema": "gameskills.scale_profile.v1",
        "scale": round(scale, 6),
        "target_height": int(target_height),
        "canvas": [out_w, out_h],
        "align": align,
        "root_x": root_x,
        "pad": pad,
        "baseline_y": out_h - pad if align == "bottom" else out_h // 2,
    }
    return frames, profile_out, warnings


# ---------------------------------------------------------------------------
# 4. OKLab Height-Banded Color Lock (Chroma Only, Lightness & Alpha Locked)
# ---------------------------------------------------------------------------
def _kmeans_oklab(samples_lab: np.ndarray, k: int, seed: int = 0, iters: int = 10) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = len(samples_lab)
    k = min(k, max(1, n))
    centres = [samples_lab[rng.integers(n)]]
    d2 = np.sum((samples_lab - centres[0]) ** 2, axis=1)
    for _ in range(k - 1):
        tot = float(d2.sum())
        idx = int(rng.choice(n, p=d2 / tot)) if tot > 1e-12 else int(rng.integers(n))
        centres.append(samples_lab[idx])
        d2 = np.minimum(d2, np.sum((samples_lab - samples_lab[idx]) ** 2, axis=1))
    C = np.array(centres, dtype=np.float64)
    for _ in range(iters):
        dist = np.sum((samples_lab[:, None, :] - C[None, :, :]) ** 2, axis=-1)
        labels = np.argmin(dist, axis=1)
        for j in range(k):
            mem = samples_lab[labels == j]
            if len(mem) > 0:
                C[j] = mem.mean(axis=0)
    return C


def _body_rows(alpha: np.ndarray) -> tuple[float, float] | None:
    counts = (alpha >= 128).sum(axis=1)
    rows = np.flatnonzero(counts >= 2)
    if rows.size == 0:
        rows = np.flatnonzero(counts > 0)
    if rows.size == 0:
        return None
    return float(rows[0]), float(rows[-1] + 1)


def _height_map(shape: tuple[int, int], rows: tuple[float, float]) -> np.ndarray:
    top, feet = rows
    span = max(1.0, feet - top)
    y = np.arange(shape[0], dtype=np.float64) + 0.5
    return np.broadcast_to(np.clip((feet - y) / span, -0.2, 1.2)[:, None], shape)


def learn_master_bands(master_rgba: np.ndarray, bands: int = 5, per_band: int = 10, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    alpha = master_rgba[..., 3]
    if (alpha == 255).all():
        raise ValueError("Master image has no alpha channel; run `key` on master first.")
    rows = _body_rows(alpha)
    if rows is None:
        raise ValueError("Master image is empty.")
    solid = alpha >= 245
    interior = solid.copy()
    interior[1:] &= solid[:-1]
    interior[:-1] &= solid[1:]
    interior[:, 1:] &= solid[:, :-1]
    interior[:, :-1] &= solid[:, 1:]
    if interior.sum() < 64:
        interior = alpha >= 128
    hmap = _height_map(alpha.shape, rows)
    rng = np.random.default_rng(seed)

    labs_list, bands_list = [], []
    for b in range(bands):
        lo = -1.0 if b == 0 else (b - 0.5) / bands
        hi = 2.0 if b == bands - 1 else (b + 1.5) / bands
        sel = interior & (hmap >= lo) & (hmap < hi)
        pts = master_rgba[..., :3][sel]
        if len(pts) < 8:
            continue
        if len(pts) > 15000:
            pts = pts[rng.choice(len(pts), 15000, replace=False)]
        centres = _kmeans_oklab(srgb_to_oklab(pts), per_band, seed=seed + b)
        labs_list.append(centres)
        bands_list.append(np.full(len(centres), b, dtype=np.int64))
    if not labs_list:
        raise ValueError("Not enough solid pixels in master to learn bands.")
    return np.concatenate(labs_list), np.concatenate(bands_list)


def _measure_hue_flips(frames: Sequence[np.ndarray], loop: bool = False) -> float:
    if len(frames) < 2:
        return 0.0
    labs = [srgb_to_oklab(f[..., :3]) for f in frames]
    solids = [f[..., 3] >= 128 for f in frames]
    pairs = list(zip(range(len(frames) - 1), range(1, len(frames))))
    if loop:
        pairs.append((len(frames) - 1, 0))
    flips = []
    for i, j in pairs:
        both = solids[i] & solids[j]
        if not both.any():
            flips.append(0)
            continue
        dl = np.abs(labs[i][..., 0] - labs[j][..., 0])
        dab = np.hypot(labs[i][..., 1] - labs[j][..., 1], labs[i][..., 2] - labs[j][..., 2])
        flips.append(int((both & (dl < 0.05) & (dab > 0.03)).sum()))
    return round(float(np.mean(flips)), 2)


def color_lock_sequence(
    frames: Sequence[np.ndarray],
    master_rgba: np.ndarray,
    strength: float = 1.0,
    loop: bool = False,
    temporal: bool = True,
    bands: int = 5,
) -> tuple[list[np.ndarray], dict[str, Any]]:
    """Lock frame chroma (OKLab a, b) to master bands while keeping lightness L and alpha untouched."""
    m_lab, m_band = learn_master_bands(master_rgba, bands=bands)
    flips_before = _measure_hue_flips(frames, loop=loop)

    match_r, snap_r, snap_s, chroma_gain, region_prior = 0.12, 0.06, 0.35, 0.02, 2.0
    locked_labs: list[np.ndarray] = []
    shifts: list[float] = []

    for frame in frames:
        lab = srgb_to_oklab(frame[..., :3])
        alpha = frame[..., 3]
        vis = alpha > 0
        rows = _body_rows(alpha)
        if rows is None or not vis.any() or strength <= 0:
            locked_labs.append(lab)
            continue

        hmap = _height_map(alpha.shape, rows)
        pts = lab[vis]
        b_idx = np.clip(np.floor(hmap[vis] * bands), 0, bands - 1).astype(np.int64)

        # Nearest master color within own + adjacent bands
        best_i = np.zeros(len(pts), dtype=np.int64)
        best_d2 = np.full(len(pts), np.inf)
        for st in range(0, len(m_lab), 16):
            blk = m_lab[st : st + 16]
            allow = np.abs(m_band[st : st + 16][None, :] - b_idx[:, None]) <= 1
            d2 = np.sum((pts[:, None, :] - blk[None, :, :]) ** 2, axis=-1)
            d2 = np.where(allow, d2, np.inf)
            loc_i = np.argmin(d2, axis=1)
            loc_v = d2[np.arange(len(pts)), loc_i]
            better = loc_v < best_d2
            best_i = np.where(better, loc_i + st, best_i)
            best_d2 = np.where(better, loc_v, best_d2)

        dist = np.sqrt(best_d2)
        own = np.clip((match_r - dist) / (0.4 * match_r), 0.0, 1.0)
        mem = own * (alpha[vis] >= 128)
        offset = pts[:, 1:] - m_lab[best_i, 1:]

        # Normalized local region offset removal per matched master swatch
        rad = max(1, int(round(0.03 * (rows[1] - rows[0]))))
        h, w = alpha.shape
        ys, xs = np.nonzero(vis)
        smooth_off = np.zeros((len(ys), 2), dtype=np.float64)
        for col_id in np.unique(best_i[mem > 0]):
            own_idx = np.flatnonzero(best_i == col_id)
            m_idx = own_idx[mem[own_idx] > 0]
            y0, y1 = max(0, int(ys[m_idx].min()) - rad), min(h, int(ys[m_idx].max()) + rad + 1)
            x0, x1 = max(0, int(xs[m_idx].min()) - rad), min(w, int(xs[m_idx].max()) + rad + 1)
            wt_grid = np.zeros((y1 - y0, x1 - x0), dtype=np.float64)
            f0 = np.zeros((y1 - y0, x1 - x0), dtype=np.float64)
            f1 = np.zeros((y1 - y0, x1 - x0), dtype=np.float64)
            wt_grid[ys[m_idx] - y0, xs[m_idx] - x0] = mem[m_idx]
            f0[ys[m_idx] - y0, xs[m_idx] - x0] = offset[m_idx, 0] * mem[m_idx]
            f1[ys[m_idx] - y0, xs[m_idx] - x0] = offset[m_idx, 1] * mem[m_idx]
            tot = _box_sum(wt_grid, rad)
            s0, s1 = _box_sum(f0, rad), _box_sum(f1, rad)
            inside = own_idx[(ys[own_idx] >= y0) & (ys[own_idx] < y1) & (xs[own_idx] >= x0) & (xs[own_idx] < x1)]
            ay, ax = ys[inside] - y0, xs[inside] - x0
            denom = tot[ay, ax] + region_prior
            smooth_off[inside, 0] = s0[ay, ax] / denom
            smooth_off[inside, 1] = s1[ay, ax] / denom

        shifted = pts.copy()
        shifted[:, 1:] -= strength * own[:, None] * smooth_off
        after = np.sqrt(np.sum((shifted - m_lab[best_i]) ** 2, axis=-1))
        pull = strength * snap_s * np.clip(1.0 - after / snap_r, 0.0, 1.0)
        shifted[:, 1:] += pull[:, None] * (m_lab[best_i, 1:] - shifted[:, 1:])

        # Guard neutral grays from gaining unwanted chroma
        ch0 = np.hypot(pts[:, 1], pts[:, 2])
        gain = np.hypot(shifted[:, 1], shifted[:, 2]) - ch0
        allowed = np.maximum(chroma_gain, 0.5 * ch0)
        sc = np.where(gain > allowed, allowed / np.maximum(gain, 1e-12), 1.0)
        shifted[:, 1:] = pts[:, 1:] + sc[:, None] * (shifted[:, 1:] - pts[:, 1:])
        shifts.append(float(np.hypot(shifted[:, 1] - pts[:, 1], shifted[:, 2] - pts[:, 2]).mean()))
        lab[vis] = shifted
        locked_labs.append(lab)

    # Still-pixel temporal smoothing (zero ghosting on moving limbs)
    held_px = 0
    if temporal and len(frames) > 1 and strength > 0:
        src_labs = [srgb_to_oklab(f[..., :3]) for f in frames]
        alphas = [f[..., 3].astype(np.int16) for f in frames]
        prev = (len(frames) - 1, locked_labs[-1].copy()) if loop else None
        for idx in range(len(frames)):
            if prev is not None:
                p_idx, p_lab = prev
                still = (
                    (np.sum((src_labs[idx] - src_labs[p_idx]) ** 2, axis=-1) < 0.04 ** 2)
                    & (np.abs(alphas[idx] - alphas[p_idx]) < 13)
                    & (alphas[idx] > 0)
                    & (alphas[p_idx] > 0)
                )
                if still.any():
                    k_keep = 0.5 * strength
                    locked_labs[idx][..., 1:][still] += k_keep * (p_lab[..., 1:][still] - locked_labs[idx][..., 1:][still])
                    held_px += int(still.sum())
            prev = (idx, locked_labs[idx])

    out_frames: list[np.ndarray] = []
    for frame, lab in zip(frames, locked_labs):
        res = frame.copy()
        vis = res[..., 3] > 0
        res[..., :3][vis] = oklab_to_srgb(lab[vis])
        out_frames.append(res)

    flips_after = _measure_hue_flips(out_frames, loop=loop)
    report = {
        "frames": len(frames),
        "master_swatches": int(len(m_lab)),
        "hue_flips_before": flips_before,
        "hue_flips_after": flips_after,
        "flip_reduction_pct": round((1.0 - flips_after / flips_before) * 100.0, 1) if flips_before > 0 else 0.0,
        "mean_chroma_shift": round(float(np.mean(shifts)) if shifts else 0.0, 5),
        "temporal_held_px": held_px,
    }
    return out_frames, report


# ---------------------------------------------------------------------------
# 5. Gait Loop Selector & One-Shot Motion-Energy Retimer
# ---------------------------------------------------------------------------
def _extract_video_frames(video_path: str | Path, out_dir: Path, fps: float | None = None) -> list[Path]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg is not found on PATH. Install ffmpeg (https://ffmpeg.org) to use --from-video, "
            "or pass a directory of PNG frames instead."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-y", "-i", str(video_path)]
    if fps:
        cmd += ["-vf", f"fps={fps}"]
    cmd += [str(out_dir / "frame_%04d.png")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr.strip()[-400:]}")
    return list_frame_files(out_dir, "*.png")


def _premul_features(images: Sequence[Image.Image], side: int = 64) -> np.ndarray:
    feats = []
    for im in images:
        arr = np.asarray(im.convert("RGBA").resize((side, side), Image.Resampling.BILINEAR), dtype=np.float32)
        a = arr[..., 3:4] / 255.0
        feats.append(np.concatenate([arr[..., :3] * a, arr[..., 3:4]], axis=-1))
    return np.stack(feats, axis=0)


def select_cycle_window(images: Sequence[Image.Image], target_frames: int = 8) -> dict[str, Any]:
    """Find the lowest-seam-error periodic loop window with leg-band weighting & non-static guard."""
    n = len(images)
    if n <= target_frames:
        return {"start": 0, "end": n, "indices": list(range(n)), "seam_ratio": 0.0, "note": "kept all frames"}

    feats = _premul_features(images, side=64)
    # Emphasize bottom 45% (legs/stride) while tracking full silhouette
    h_w = np.ones((64, 1, 1), dtype=np.float32)
    h_w[int(64 * 0.55) :, :, :] = 1.6
    wfeats = feats * h_w

    steps = np.array([float(np.mean(np.abs(wfeats[i + 1] - wfeats[i]))) for i in range(n - 1)])
    med_step = max(0.5, float(np.median(steps)))

    min_len = max(4, min(target_frames, n // 2))
    max_len = min(n, max(target_frames * 3, min_len + 1))

    best = None
    for length in range(min_len, max_len + 1):
        for s in range(0, n - length):
            e = s + length  # exclusive; frame e wraps back to s
            amp = float(np.mean(np.abs(wfeats[s:e] - wfeats[s : s + 1])))
            if amp < 1.2 * med_step:
                continue  # skip frozen spans
            seam = float(np.mean(np.abs(wfeats[e] - wfeats[s])))
            # Context continuity (e-1 -> s vs s-1 -> s)
            seam_score = seam / med_step
            # Slight preference for lengths near target_frames or clean multiples
            cand = (seam_score, abs(length - target_frames), s, e)
            if best is None or cand < best:
                best = cand

    if best is None:
        s, e = 0, n
        seam_ratio = float(np.mean(np.abs(wfeats[-1] - wfeats[0])) / med_step)
    else:
        seam_ratio, _, s, e = best

    span = e - s
    if span > target_frames:
        indices = [s + int(round(k * (span - 1) / max(1, target_frames - 1))) for k in range(target_frames)]
    else:
        indices = list(range(s, e))

    return {
        "start": int(s),
        "end": int(e),
        "source_span": int(span),
        "indices": indices,
        "seam_ratio": round(float(seam_ratio), 3),
        "median_step": round(float(med_step), 3),
    }


def retime_oneshot(
    images: Sequence[Image.Image],
    target_frames: int = 7,
    duration_ms: int = 560,
    hit_frac: float = 0.40,
    hit_hold_ms: int = 60,
    hit_src: int | None = None,
) -> dict[str, Any]:
    """Trim dead holds by motion energy, pin peak hit frame to hit_frac, and compute integer ms durations."""
    n = len(images)
    feats = _premul_features(images, side=64)
    if n <= 2:
        durs = [max(40, duration_ms // max(1, n))] * n
        return {"indices": list(range(n)), "durations_ms": durs, "hit_output_frame": min(1, n - 1), "active_range": [0, n]}

    energy = np.array([float(np.mean(np.abs(feats[i + 1] - feats[i]))) for i in range(n - 1)])
    p90 = float(np.percentile(energy, 90)) if len(energy) else 1.0
    thresh = max(0.15, 0.18 * p90)
    active = np.flatnonzero(energy >= thresh)
    if len(active) == 0:
        s, e = 0, n
    else:
        s = max(0, int(active[0]))
        e = min(n, int(active[-1]) + 2)

    if hit_src is None:
        # Peak excursion from neutral first frame inside active range
        excursion = np.array([float(np.mean(np.abs(feats[i] - feats[s]))) for i in range(s, e)])
        hit_src = s + int(np.argmax(excursion))
    hit_src = max(s, min(e - 1, int(hit_src)))

    k = max(2, min(int(target_frames), e - s))
    hit_out = max(1, min(k - 1, int(round(hit_frac * (k - 1)))))

    indices: list[int] = []
    for i in range(k):
        if i <= hit_out:
            pos = s + (hit_src - s) * (i / max(1, hit_out))
        else:
            pos = hit_src + ((e - 1) - hit_src) * ((i - hit_out) / max(1, (k - 1) - hit_out))
        indices.append(max(0, min(n - 1, int(round(pos)))))

    # Distribute duration_ms cleanly with optional hit-stop hold on hit_out
    base_total = max(k * 20, int(duration_ms) - max(0, int(hit_hold_ms)))
    base_dur = [base_total // k] * k
    for i in range(base_total - sum(base_dur)):
        base_dur[i] += 1
    if hit_hold_ms > 0:
        base_dur[hit_out] += int(hit_hold_ms)

    return {
        "active_range": [int(s), int(e)],
        "hit_source_frame": int(hit_src),
        "hit_output_frame": int(hit_out),
        "hit_time_ms": int(sum(base_dur[:hit_out])),
        "indices": indices,
        "durations_ms": base_dur,
        "total_duration_ms": int(sum(base_dur)),
    }


# ---------------------------------------------------------------------------
# 6. True Hi-Bit Pixelization & Palette Recoloring
# ---------------------------------------------------------------------------
def learn_hibit_palette(frames_rgba: Sequence[np.ndarray], k: int = 16, seed: int = 0) -> np.ndarray:
    """Learn luminance-weighted K-Means++ palette sorted dark -> light."""
    chunks = [f[..., :3][f[..., 3] >= 128] for f in frames_rgba]
    pts = np.concatenate([c for c in chunks if len(c) > 0], axis=0).astype(np.float32)
    if len(pts) == 0:
        raise ValueError("No opaque pixels available to build palette.")
    rng = np.random.default_rng(seed)
    wpts = pts * _RGB_W
    if len(wpts) > 60000:
        wpts = wpts[rng.choice(len(wpts), 60000, replace=False)]
    k = min(int(k), max(1, len(np.unique(np.round(wpts, 1), axis=0))))

    centres = [wpts[rng.integers(len(wpts))]]
    d2 = np.sum((wpts - centres[0]) ** 2, axis=1)
    for _ in range(k - 1):
        tot = float(d2.sum())
        pick = int(rng.choice(len(wpts), p=d2 / tot)) if tot > 0 else int(rng.integers(len(wpts)))
        centres.append(wpts[pick])
        d2 = np.minimum(d2, np.sum((wpts - wpts[pick]) ** 2, axis=1))
    C = np.array(centres, dtype=np.float32)

    for _ in range(12):
        labels = np.argmin(np.sum((wpts[:, None, :] - C[None, :, :]) ** 2, axis=-1), axis=1)
        for j in range(k):
            mem = wpts[labels == j]
            if len(mem):
                C[j] = mem.mean(axis=0)

    pal = np.clip(np.round(C / _RGB_W), 0, 255).astype(np.uint8)
    pal = np.unique(pal, axis=0)
    luma_order = np.argsort(pal.astype(np.float32) @ _LUMA, kind="stable")
    return pal[luma_order]


def _auto_outline_color(palette: np.ndarray, counts: np.ndarray) -> tuple[int, int, int]:
    """Derive a dark, harmonious outline hue from the sprite's dominant saturated hue."""
    lab = srgb_to_oklab(palette)
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.arctan2(lab[:, 2], lab[:, 1])
    usable = (chroma > 0.035) & (lab[:, 0] > 0.25) & (lab[:, 0] < 0.95)
    wt = np.where(usable, counts[: len(palette)].astype(np.float64) * chroma, 0.0)
    if wt.sum() <= 0:
        hue_c, ch_c = math.radians(265.0), 0.04
    else:
        sector = (np.floor((hue + math.pi) / (2.0 * math.pi) * 12).astype(int)) % 12
        best = int(np.argmax(np.bincount(sector, weights=wt, minlength=12)))
        mem = (sector == best) & (wt > 0)
        w = wt[mem]
        hue_c = math.atan2(float((np.sin(hue[mem]) * w).sum()), float((np.cos(hue[mem]) * w).sum()))
        ch_c = float((chroma[mem] * w).sum() / w.sum())
    c = float(np.clip(0.55 * ch_c, 0.035, 0.085))
    rgb = oklab_to_srgb(np.array([0.22, c * math.cos(hue_c), c * math.sin(hue_c)]))
    return int(rgb[0]), int(rgb[1]), int(rgb[2])


def _clean_isolated_pixels(idx: np.ndarray, palette: np.ndarray, passes: int = 2, keep_contrast: float = 90.0) -> np.ndarray:
    data = idx.copy()
    wpal = palette.astype(np.float32) * _RGB_W
    for _ in range(passes):
        pad = np.pad(data, 1, mode="edge")
        nb = np.stack([pad[1:-1, 2:], pad[1:-1, :-2], pad[2:, 1:-1], pad[:-2, 1:-1]])
        agree = np.stack([(nb == nb[j]).sum(0) for j in range(4)])
        best = np.take_along_axis(nb, agree.argmax(0)[None], 0)[0]
        solid = data >= 0
        # 4-interior erosion
        inner = solid.copy()
        inner[1:] &= solid[:-1]
        inner[:-1] &= solid[1:]
        inner[:, 1:] &= solid[:, :-1]
        inner[:, :-1] &= solid[:, 1:]
        lone = solid & inner & ~np.any(nb == data, axis=0) & (agree.max(0) >= 2) & (best >= 0)
        gap = np.sqrt(np.sum((wpal[np.clip(data, 0, None)] - wpal[np.clip(best, 0, None)]) ** 2, axis=-1))
        lone &= gap < keep_contrast
        data = np.where(lone, best, data)

    # Drop 1px detached islands
    solid = data >= 0
    has_nb = np.zeros_like(solid)
    has_nb[1:] |= solid[:-1]
    has_nb[:-1] |= solid[1:]
    has_nb[:, 1:] |= solid[:, :-1]
    has_nb[:, :-1] |= solid[:, 1:]
    data[solid & ~has_nb] = -1
    return data


def hibit_pixelize_frames(
    images: Sequence[Image.Image],
    target_height: int = 64,
    colors: int = 16,
    palette: np.ndarray | None = None,
    outline: str = "auto",
    coverage: float = 0.45,
    loop: bool = False,
) -> tuple[list[Image.Image], dict[str, Any]]:
    """Convert flat cel-shaded frames into crisp, flicker-suppressed hi-bit pixel art."""
    arrays = [np.asarray(im.convert("RGBA"), dtype=np.uint8) for im in images]
    pal = learn_hibit_palette(arrays, k=colors) if palette is None else np.asarray(palette, dtype=np.uint8)
    n_col = len(pal)
    wcentres = pal.astype(np.float32) * _RGB_W

    src_h, src_w = arrays[0].shape[:2]
    out_h = max(8, int(target_height))
    out_w = max(8, int(round(src_w * (out_h / src_h))))
    sub_factor = 4
    sub_w, sub_h = out_w * sub_factor, out_h * sub_factor

    idx_maps: list[np.ndarray] = []
    total_counts = np.zeros(n_col, dtype=np.int64)
    prev_map: np.ndarray | None = None

    def _frame_to_idx(im: Image.Image, prev: np.ndarray | None) -> np.ndarray:
        sub_im = np.asarray(im.convert("RGBA").resize((sub_w, sub_h), Image.Resampling.BILINEAR), dtype=np.uint8)
        sub_idx = np.full((sub_h, sub_w), -1, dtype=np.int32)
        solid = sub_im[..., 3] >= 128
        if solid.any():
            flat = sub_im[..., :3][solid].astype(np.float32) * _RGB_W
            assigned = np.empty(len(flat), dtype=np.int32)
            for st in range(0, len(flat), 65536):
                blk = flat[st : st + 65536]
                assigned[st : st + 65536] = np.argmin(np.sum((blk[:, None, :] - wcentres[None, :, :]) ** 2, axis=-1), axis=1)
            sub_idx[solid] = assigned

        blocks = sub_idx.reshape(out_h, sub_factor, out_w, sub_factor).transpose(0, 2, 1, 3).reshape(-1, sub_factor * sub_factor)
        bsolid = blocks >= 0
        cov = bsolid.mean(axis=1)
        cell_ids = np.repeat(np.arange(out_h * out_w, dtype=np.int64), sub_factor * sub_factor).reshape(-1, sub_factor * sub_factor)
        counts = np.bincount((cell_ids[bsolid] * n_col + blocks[bsolid]).ravel(), minlength=out_h * out_w * n_col).reshape(
            out_h * out_w, n_col
        )
        best = counts.argmax(axis=1)
        best_n = counts.max(axis=1)
        alive = cov >= coverage

        if prev is not None:
            pflat = prev.reshape(-1)
            was = pflat >= 0
            prev_n = np.where(was, counts[np.arange(out_h * out_w), np.clip(pflat, 0, n_col - 1)], 0)
            keep = was & (prev_n > 0) & (prev_n >= 0.80 * best_n)
            best = np.where(keep, pflat, best)
            alive = alive | (was & (cov >= coverage - 0.12) & (best_n > 0))

        raw_map = np.where(alive, best, -1).reshape(out_h, out_w).astype(np.int32)
        return _clean_isolated_pixels(raw_map, pal)

    if loop and len(images) > 1:
        prev_map = _frame_to_idx(images[-1], None)

    for im in images:
        m = _frame_to_idx(im, prev_map)
        idx_maps.append(m)
        prev_map = m
        used = m[m >= 0]
        if len(used):
            total_counts += np.bincount(used, minlength=n_col)[:n_col]

    # Resolve outline color
    ol_mode = outline.strip().lower()
    ol_rgb: tuple[int, int, int] | None = None
    if ol_mode == "auto":
        ol_rgb = _auto_outline_color(pal, total_counts)
    elif ol_mode == "dark":
        ol_rgb = (24, 20, 28)
    elif ol_mode != "none":
        ol_rgb = parse_hex_color(ol_mode)

    out_imgs: list[Image.Image] = []
    for m in idx_maps:
        canvas = np.zeros((out_h, out_w, 4), dtype=np.uint8)
        solid = m >= 0
        if ol_rgb is not None:
            # 4-adjacent 1px outline ring
            dil = solid.copy()
            dil[1:] |= solid[:-1]
            dil[:-1] |= solid[1:]
            dil[:, 1:] |= solid[:, :-1]
            dil[:, :-1] |= solid[:, 1:]
            ring = dil & ~solid
            canvas[ring, :3] = ol_rgb
            canvas[ring, 3] = 255
        canvas[solid, :3] = pal[m[solid]]
        canvas[solid, 3] = 255
        out_imgs.append(Image.fromarray(canvas, "RGBA"))

    meta = {
        "schema": "gameskills.hibit_palette.v1",
        "size": [out_w, out_h],
        "colors": [hex_color(c) for c in pal],
        "palette_rgb": pal.tolist(),
        "outline_hex": hex_color(ol_rgb) if ol_rgb else None,
        "binary_alpha": True,
    }
    return out_imgs, meta


def recolor_hsv(img: Image.Image, hue_shift_deg: float = 0.0, sat_scale: float = 1.0, val_scale: float = 1.0) -> Image.Image:
    """Shift hue/saturation/value cleanly for elite or chapter enemy recolors while preserving alpha."""
    rgba = np.asarray(img.convert("RGBA"), dtype=np.float32)
    rgb = rgba[..., :3] / 255.0
    a = rgba[..., 3:4]
    cmax = rgb.max(axis=-1)
    cmin = rgb.min(axis=-1)
    delta = cmax - cmin

    h = np.zeros_like(cmax)
    mask = delta > 1e-6
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    rm = mask & (cmax == r)
    gm = mask & (cmax == g) & ~rm
    bm = mask & ~rm & ~gm
    h[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6.0
    h[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2.0
    h[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4.0
    h = ((h / 6.0) + (hue_shift_deg / 360.0)) % 1.0
    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    s = np.clip(s * sat_scale, 0.0, 1.0)
    v = np.clip(cmax * val_scale, 0.0, 1.0)

    hi = np.floor(h * 6.0).astype(np.int32) % 6
    f = h * 6.0 - np.floor(h * 6.0)
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    out_r = np.choose(hi, [v, q, p, p, t, v])
    out_g = np.choose(hi, [t, v, v, q, p, p])
    out_b = np.choose(hi, [p, p, t, v, v, q])

    out = np.concatenate([np.clip(np.round(np.stack([out_r, out_g, out_b], axis=-1) * 255.0), 0, 255), a], axis=-1)
    out[out[..., 3] == 0, :3] = 0
    return Image.fromarray(out.astype(np.uint8), "RGBA")


# ---------------------------------------------------------------------------
# 7. Animation QA, Contact Sheet, Onion Skin, GIF & Cast Lineup
# ---------------------------------------------------------------------------
def save_gif(images: Sequence[Image.Image], path: str | Path, durations_ms: Sequence[int] | int = 100, scale: int = 1) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    frames_p = []
    for im in images:
        im_use = im.convert("RGBA")
        if scale > 1:
            im_use = im_use.resize((im_use.width * scale, im_use.height * scale), Image.Resampling.NEAREST)
        bg = Image.new("RGBA", im_use.size, (32, 36, 44, 255))
        bg.alpha_composite(im_use)
        frames_p.append(bg.convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE))
    dur = list(durations_ms) if isinstance(durations_ms, Sequence) else int(durations_ms)
    frames_p[0].save(p, save_all=True, append_images=frames_p[1:], duration=dur, loop=0, disposal=2)


def make_onion_skin(images: Sequence[Image.Image]) -> Image.Image:
    w, h = images[0].size
    canvas = Image.new("RGBA", (w, h), (28, 31, 38, 255))
    n = max(1, len(images))
    for i, im in enumerate(images):
        arr = np.asarray(im.convert("RGBA"), dtype=np.float32)
        t = i / max(1, n - 1)
        # Tint progression: cyan -> magenta across frames for instant motion-arc reading
        tint = np.array([70 + 185 * t, 220 * (1.0 - t) + 70 * t, 255 - 120 * t], dtype=np.float32)
        layer = np.zeros_like(arr)
        layer[..., :3] = arr[..., :3] * 0.45 + tint * 0.55
        layer[..., 3] = arr[..., 3] * (0.28 if n > 3 else 0.42)
        canvas.alpha_composite(Image.fromarray(np.clip(layer, 0, 255).astype(np.uint8), "RGBA"))
    return canvas.convert("RGB")


def run_animation_qa(
    files: Sequence[Path],
    out_dir: Path,
    fps: float = 10.0,
    expected_baseline: int | None = None,
    key_check: str | None = None,
    protect_colors: Sequence[tuple[int, int, int]] = (),
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    imgs = [Image.open(p).convert("RGBA") for p in files]
    w, h = imgs[0].size

    empty_frames, edge_touches = [], []
    baselines, torso_xs = [], []
    near_dupes = []
    masks = []
    worst_spill = 0.0

    key_rgb = np.array(DECLARED_KEYS[key_check], dtype=np.float32) if (key_check in DECLARED_KEYS) else None
    prot_labs = srgb_to_oklab(np.array(protect_colors, dtype=np.uint8)) if protect_colors else None

    for i, (p, im) in enumerate(zip(files, imgs)):
        arr = np.asarray(im)
        m = _measure_body(im)
        solid = arr[..., 3] >= 128
        masks.append(solid)
        if m is None:
            empty_frames.append(p.name)
            continue
        x0, y0, x1, y1 = m["bbox"]
        if x0 <= 0 or y0 <= 0 or x1 >= im.width or y1 >= im.height:
            edge_touches.append({"frame": p.name, "bbox": [x0, y0, x1, y1]})
        baselines.append(y1)
        torso_xs.append(m["torso_cx"])
        if key_rgb is not None:
            pmask = None
            if prot_labs is not None:
                flab = srgb_to_oklab(arr[..., :3])
                pmask = np.zeros(arr.shape[:2], dtype=bool)
                for pl in prot_labs:
                    pmask |= np.sum((flab - pl) ** 2, axis=-1) <= (0.11 ** 2)
            mqa = compute_matte_qa(arr, key_rgb, protect_mask=pmask)
            worst_spill = max(worst_spill, mqa["key_ring_spill_ratio"])

    # Consecutive and half-cycle silhouette IoU check
    n = len(masks)
    for i in range(n - 1):
        inter = int((masks[i] & masks[i + 1]).sum())
        union = int((masks[i] | masks[i + 1]).sum())
        iou = inter / union if union > 0 else 1.0
        if iou >= 0.96:
            near_dupes.append({"pair": [files[i].name, files[i + 1].name], "iou": round(iou, 4), "kind": "adjacent"})
    if n >= 4 and n % 2 == 0:
        half = n // 2
        half_ious = []
        for i in range(half):
            inter = int((masks[i] & masks[i + half]).sum())
            union = int((masks[i] | masks[i + half]).sum())
            half_ious.append(inter / union if union > 0 else 1.0)
        if min(half_ious) >= 0.95:
            near_dupes.append({"pair": ["first_half", "second_half"], "iou": round(float(np.mean(half_ious)), 4), "kind": "half_cycle"})

    base_drift = float(max(baselines) - min(baselines)) if len(baselines) >= 2 else 0.0
    jitter_x = float(max(torso_xs) - min(torso_xs)) if len(torso_xs) >= 2 else 0.0
    jitter_ratio = jitter_x / max(1.0, w)
    base_err = (
        max(abs(b - expected_baseline) for b in baselines)
        if (expected_baseline is not None and baselines)
        else 0.0
    )

    checks = [
        {"id": "empty_frames", "status": "fail" if empty_frames else "pass", "value": len(empty_frames), "threshold": 0},
        {"id": "edge_touch_frames", "status": "fail" if edge_touches else "pass", "value": len(edge_touches), "threshold": 0},
        {
            "id": "near_duplicate_pairs",
            "status": "fail" if len(near_dupes) >= 2 else ("warn" if len(near_dupes) == 1 else "pass"),
            "value": len(near_dupes),
            "threshold": 0,
        },
        {
            "id": "baseline_drift_px",
            "status": "fail" if base_drift > 5.0 else ("warn" if base_drift > 2.0 else "pass"),
            "value": round(base_drift, 2),
            "threshold": 2.0,
        },
        {
            "id": "centroid_jitter_px",
            "status": "fail" if jitter_ratio > 0.12 else ("warn" if jitter_ratio > 0.06 else "pass"),
            "value": round(jitter_x, 2),
            "threshold": round(0.06 * w, 2),
        },
    ]
    if expected_baseline is not None:
        checks.append(
            {
                "id": "expected_baseline_err_px",
                "status": "fail" if base_err > 4.0 else ("warn" if base_err > 1.0 else "pass"),
                "value": round(base_err, 2),
                "threshold": 1.0,
            }
        )
    if key_rgb is not None:
        checks.append(
            {
                "id": "key_ring_spill_ratio",
                "status": "fail" if worst_spill > 0.04 else ("warn" if worst_spill > 0.01 else "pass"),
                "value": round(worst_spill, 4),
                "threshold": 0.01,
            }
        )

    sev = {"pass": 0, "warn": 1, "fail": 2}
    overall = max((c["status"] for c in checks), key=lambda s: sev[s])

    # Render contact sheet with baseline guide
    cols = min(4, len(imgs))
    rows = (len(imgs) + cols - 1) // cols
    pad = 12
    cw, ch = w + pad * 2, h + pad * 2 + 20
    contact = Image.new("RGBA", (cols * cw, rows * ch), (34, 42, 52, 255))
    d = ImageDraw.Draw(contact)
    med_base = int(round(float(np.median(baselines)))) if baselines else (h - 4)
    for i, (p, im) in enumerate(zip(files, imgs)):
        r, c = divmod(i, cols)
        ox, oy = c * cw + pad, r * ch + pad + 18
        contact.alpha_composite(im, (ox, oy))
        d.rectangle((ox, oy, ox + w - 1, oy + h - 1), outline=(90, 110, 130, 255), width=1)
        by = oy + min(h - 1, expected_baseline if expected_baseline is not None else med_base)
        d.line([(ox, by), (ox + w - 1, by)], fill=(255, 70, 70, 200), width=1)
        d.text((ox + 2, r * ch + 4), f"#{i:02d} {p.stem}", fill=(255, 240, 120, 255))
    contact.convert("RGB").save(out_dir / "contact.png", optimize=True)

    # Render GIF, onion skin, and dual-backdrop edge check on middle frame
    save_gif(imgs, out_dir / "preview.gif", durations_ms=max(20, int(round(1000.0 / fps))))
    make_onion_skin(imgs).save(out_dir / "onion.png", optimize=True)
    make_dual_backdrop_check(imgs[len(imgs) // 2]).save(out_dir / "edge_check.png", optimize=True)

    report = {
        "status": overall,
        "visual_review_required": True,
        "frames": len(imgs),
        "canvas": [w, h],
        "fps": fps,
        "checks": checks,
        "edge_touches": edge_touches,
        "near_duplicates": near_dupes,
        "artifacts": {
            "contact": str(out_dir / "contact.png"),
            "gif": str(out_dir / "preview.gif"),
            "onion": str(out_dir / "onion.png"),
            "edge_check": str(out_dir / "edge_check.png"),
        },
    }
    (out_dir / "qa_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def build_cast_lineup(items: Sequence[tuple[str, Path]], out_path: Path) -> dict[str, Any]:
    """Place multiple sprites on one shared ground line to visually & numerically check relative scale."""
    loaded = []
    for label, p in items:
        im = Image.open(p).convert("RGBA")
        m = _measure_body(im)
        if m is None:
            raise ValueError(f"Empty sprite in lineup: {label}={p}")
        x0, y0, x1, y1 = m["bbox"]
        crop = im.crop((x0, y0, x1, y1))
        area = int((np.asarray(crop)[..., 3] >= 128).sum())
        loaded.append({"label": label, "path": str(p), "img": crop, "w": crop.width, "h": crop.height, "area": area})

    pad = 24
    ruler_w = 48
    max_h = max(it["h"] for it in loaded)
    total_w = ruler_w + sum(it["w"] + pad for it in loaded) + pad
    sheet_h = max_h + pad * 2 + 34
    canvas = Image.new("RGBA", (total_w, sheet_h), (36, 44, 52, 255))
    d = ImageDraw.Draw(canvas)
    ground_y = sheet_h - pad - 16

    # Horizontal height guide ticks every 32px above ground line
    for step in range(32, max_h + 32, 32):
        gy = ground_y - step
        if gy > 12:
            d.line([(0, gy), (total_w, gy)], fill=(65, 78, 92, 255), width=1)
            d.text((4, gy - 11), f"{step}px", fill=(150, 175, 195, 255))
    d.line([(0, ground_y), (total_w, ground_y)], fill=(255, 85, 85, 255), width=2)

    ref_h = loaded[0]["h"]
    ref_area = max(1, loaded[0]["area"])
    x_cur = ruler_w
    entries = []
    for it in loaded:
        y_top = ground_y - it["h"]
        canvas.alpha_composite(it["img"], (x_cur, y_top))
        d.text((x_cur, ground_y + 5), f"{it['label']} ({it['w']}x{it['h']})", fill=(255, 240, 120, 255))
        entries.append(
            {
                "label": it["label"],
                "size": [it["w"], it["h"]],
                "height_ratio": round(it["h"] / max(1, ref_h), 3),
                "area_ratio": round(it["area"] / ref_area, 3),
            }
        )
        x_cur += it["w"] + pad

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, optimize=True)
    return {"reference": loaded[0]["label"], "output": str(out_path), "cast": entries}


# ---------------------------------------------------------------------------
# 8. Compact Cocos / Universal Engine Export
# ---------------------------------------------------------------------------
def write_cocos_plist(path: Path, tex_name: str, size: tuple[int, int], rects: dict[str, tuple[int, int, int, int]]) -> None:
    frames_xml = []
    for name, (x, y, w, h) in rects.items():
        frames_xml.append(
            f"<key>{name}</key><dict>\n"
            f"<key>frame</key><string>{{{{{x},{y}}},{{{w},{h}}}}}</string>\n"
            f"<key>offset</key><string>{{0,0}}</string>\n"
            f"<key>rotated</key><false/>\n"
            f"<key>sourceColorRect</key><string>{{{{0,0}},{{{w},{h}}}}}</string>\n"
            f"<key>sourceSize</key><string>{{{w},{h}}}</string>\n"
            f"</dict>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>\n'
        '<key>frames</key><dict>\n'
        f"{chr(10).join(frames_xml)}\n"
        "</dict>\n"
        "<key>metadata</key><dict>\n"
        "<key>format</key><integer>2</integer>\n"
        f"<key>realTextureFileName</key><string>{tex_name}</string>\n"
        f"<key>size</key><string>{{{size[0]},{size[1]}}}</string>\n"
        f"<key>textureFileName</key><string>{tex_name}</string>\n"
        "</dict></dict></plist>\n"
    )
    path.write_text(xml, encoding="utf-8")


def update_cocos_plist_meta(
    meta_path: Path, rects: dict[str, tuple[int, int, int, int]], uuid_ns: str = "gameskills.anim"
) -> None:
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    else:
        meta = {"ver": "1.2.4", "uuid": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{uuid_ns}.plist")), "rawTextureUuid": "", "subMetas": {}}
    sub = meta.setdefault("subMetas", {})
    raw_tex = meta.get("rawTextureUuid", "")
    if not raw_tex and sub:
        raw_tex = next(iter(sub.values())).get("rawTextureUuid", "")
    for name, (x, y, w, h) in rects.items():
        uid = sub.get(name, {}).get("uuid") or str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{uuid_ns}.{name}"))
        sub[name] = {
            "ver": "1.0.6",
            "uuid": uid,
            "importer": "sprite-frame",
            "rawTextureUuid": raw_tex,
            "trimType": "auto",
            "trimThreshold": 1,
            "rotated": False,
            "offsetX": 0,
            "offsetY": 0,
            "trimX": x,
            "trimY": y,
            "width": w,
            "height": h,
            "rawWidth": w,
            "rawHeight": h,
            "borderTop": 0,
            "borderBottom": 0,
            "borderLeft": 0,
            "borderRight": 0,
            "subMetas": {},
        }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------
# CLI Command Handlers
# ---------------------------------------------------------------------------
def cmd_key(args: argparse.Namespace) -> None:
    protect = [parse_hex_color(c) for c in args.protect_color.split(",") if c.strip()] if args.protect_color else []
    img = Image.open(args.src)
    keyed, qa = soft_matte_key(
        img,
        key=args.key,
        mode=args.mode,
        local_bg=args.local_bg,
        protect_colors=protect,
        interior_despill=args.interior_despill,
        despill_band=args.despill_band,
    )
    save_png(keyed, args.out, quantize=args.quantize)
    if args.qa_img:
        Path(args.qa_img).parent.mkdir(parents=True, exist_ok=True)
        make_dual_backdrop_check(keyed).save(args.qa_img, optimize=True)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(qa, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"cmd": "key", "out": args.out, **qa}, ensure_ascii=False))


def cmd_spill(args: argparse.Namespace) -> None:
    img = Image.open(args.src)
    if args.key != "none":
        img, _ = soft_matte_key(img, key=args.key, mode="still")
    rep, vis = check_sheet_spill(img, rows=args.rows, cols=args.cols, min_area=args.min_area)
    if args.out_img:
        Path(args.out_img).parent.mkdir(parents=True, exist_ok=True)
        vis.save(args.out_img, optimize=True)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"cmd": "spill", **rep}, ensure_ascii=False))


def cmd_slice(args: argparse.Namespace) -> None:
    img = Image.open(args.src)
    if args.key != "none":
        img, _ = soft_matte_key(img, key=args.key, mode="still")
    names = [n.strip() for n in args.names.split(",") if n.strip()] if args.names else None
    profile_in = json.loads(Path(args.scale_profile).read_text(encoding="utf-8")) if args.scale_profile else None

    frames, profile_out, warns = slice_and_align_sheet(
        img,
        rows=args.rows,
        cols=args.cols,
        names=names,
        target_height=args.target_height,
        canvas_spec=args.canvas,
        align=args.align,
        root_x=args.root_x,
        pad=args.pad,
        gutter_search=args.gutter_search,
        isolate=not args.no_isolate,
        scale_profile=profile_in,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, im in frames.items():
        save_png(im, out_dir / f"{name}.png", quantize=args.quantize)
    if args.write_profile:
        Path(args.write_profile).parent.mkdir(parents=True, exist_ok=True)
        Path(args.write_profile).write_text(json.dumps(profile_out, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.preview:
        cols = min(4, len(frames))
        rows = (len(frames) + cols - 1) // cols
        w, h = profile_out["canvas"]
        sheet = Image.new("RGBA", (cols * (w + 16), rows * (h + 32)), (36, 46, 54, 255))
        d = ImageDraw.Draw(sheet)
        for i, (name, im) in enumerate(frames.items()):
            r, c = divmod(i, cols)
            ox, oy = c * (w + 16) + 8, r * (h + 32) + 22
            sheet.alpha_composite(im, (ox, oy))
            d.rectangle((ox, oy, ox + w - 1, oy + h - 1), outline=(255, 75, 75, 255), width=1)
            d.text((ox, r * (h + 32) + 4), name, fill=(255, 240, 110, 255))
        Path(args.preview).parent.mkdir(parents=True, exist_ok=True)
        sheet.convert("RGB").save(args.preview, optimize=True)
    print(json.dumps({"cmd": "slice", "count": len(frames), "profile": profile_out, "warnings": warns}, ensure_ascii=False))


def cmd_color_lock(args: argparse.Namespace) -> None:
    files = list_frame_files(args.src_dir, args.pattern)
    frames = [np.asarray(Image.open(p).convert("RGBA"), dtype=np.uint8) for p in files]
    master = np.asarray(Image.open(args.master).convert("RGBA"), dtype=np.uint8)
    locked, rep = color_lock_sequence(frames, master, strength=args.strength, loop=args.loop, temporal=not args.no_temporal)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for p, arr in zip(files, locked):
        save_png(Image.fromarray(arr, "RGBA"), out_dir / p.name, quantize=args.quantize)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"cmd": "color-lock", "out_dir": str(out_dir), **rep}, ensure_ascii=False))


def cmd_loop(args: argparse.Namespace) -> None:
    tmp_dir: tempfile.TemporaryDirectory | None = None
    try:
        if args.from_video:
            tmp_dir = tempfile.TemporaryDirectory(prefix="sprite_forge_vid_")
            files = _extract_video_frames(args.from_video, Path(tmp_dir.name), fps=args.extract_fps)
        else:
            files = list_frame_files(args.src, args.pattern)
        imgs = [Image.open(p).convert("RGBA") for p in files]
        if args.key != "none":
            imgs = [soft_matte_key(im, key=args.key, mode="video" if args.from_video else "still")[0] for im in imgs]

        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        prefix = args.prefix or "frame"

        if args.mode == "cycle":
            res = select_cycle_window(imgs, target_frames=args.target_frames)
            picked = [imgs[i] for i in res["indices"]]
            durs = [max(20, int(round(1000.0 / args.fps)))] * len(picked)
            res["durations_ms"] = durs
            if args.seam_img and len(picked) >= 2:
                w, h = picked[0].size
                seam_vis = Image.new("RGBA", (w * 2 + 24, h + 32), (34, 38, 46, 255))
                seam_vis.alpha_composite(picked[-1], (8, 24))
                seam_vis.alpha_composite(picked[0], (w + 16, 24))
                d = ImageDraw.Draw(seam_vis)
                d.text((8, 4), f"LAST (src #{res['indices'][-1]})", fill=(255, 220, 100, 255))
                d.text((w + 16, 4), f"FIRST (src #{res['indices'][0]})", fill=(120, 240, 180, 255))
                Path(args.seam_img).parent.mkdir(parents=True, exist_ok=True)
                seam_vis.convert("RGB").save(args.seam_img, optimize=True)
        else:
            res = retime_oneshot(
                imgs,
                target_frames=args.target_frames,
                duration_ms=args.duration_ms,
                hit_frac=args.hit_frac,
                hit_hold_ms=args.hit_hold_ms,
                hit_src=args.hit_src,
            )
            picked = [imgs[i] for i in res["indices"]]
            durs = res["durations_ms"]

        for k, im in enumerate(picked):
            save_png(im, out_dir / f"{prefix}_{k:02d}.png", quantize=args.quantize)
        (out_dir / "timing.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        if args.gif:
            save_gif(picked * (3 if args.mode == "cycle" else 1), args.gif, durations_ms=durs * (3 if args.mode == "cycle" else 1))
        print(json.dumps({"cmd": "loop", "mode": args.mode, "exported": len(picked), **res}, ensure_ascii=False))
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()


def cmd_hibit(args: argparse.Namespace) -> None:
    src_path = Path(args.src)
    files = [src_path] if src_path.is_file() else list_frame_files(src_path, args.pattern)
    imgs = [Image.open(p).convert("RGBA") for p in files]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.recolor_hue is not None:
        out_imgs = [recolor_hsv(im, hue_shift_deg=args.recolor_hue, sat_scale=args.recolor_sat, val_scale=args.recolor_val) for im in imgs]
        for p, im in zip(files, out_imgs):
            save_png(im, out_dir / p.name, quantize=False)
        print(json.dumps({"cmd": "hibit-recolor", "count": len(out_imgs), "hue_shift": args.recolor_hue}, ensure_ascii=False))
        return

    pal = None
    if args.palette:
        pdata = json.loads(Path(args.palette).read_text(encoding="utf-8"))
        pal = np.array(pdata["palette_rgb"], dtype=np.uint8)

    out_imgs, meta = hibit_pixelize_frames(
        imgs,
        target_height=args.height,
        colors=args.colors,
        palette=pal,
        outline=args.outline,
        coverage=args.coverage,
        loop=args.loop,
    )
    for p, im in zip(files, out_imgs):
        save_png(im, out_dir / p.name, quantize=False)
    if args.save_palette:
        Path(args.save_palette).parent.mkdir(parents=True, exist_ok=True)
        Path(args.save_palette).write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.preview:
        scale = max(2, 256 // max(1, out_imgs[0].height))
        cols = min(4, len(out_imgs))
        rows = (len(out_imgs) + cols - 1) // cols
        w, h = out_imgs[0].width * scale, out_imgs[0].height * scale
        pv = Image.new("RGBA", (cols * (w + 12) + 12, rows * (h + 12) + 12), (34, 42, 50, 255))
        for i, im in enumerate(out_imgs):
            r, c = divmod(i, cols)
            up = im.resize((w, h), Image.Resampling.NEAREST)
            pv.alpha_composite(up, (c * (w + 12) + 12, r * (h + 12) + 12))
        Path(args.preview).parent.mkdir(parents=True, exist_ok=True)
        pv.convert("RGB").save(args.preview, optimize=True)
    print(json.dumps({"cmd": "hibit", "count": len(out_imgs), "size": meta["size"], "colors": len(meta["colors"]), "outline": meta["outline_hex"]}, ensure_ascii=False))


def cmd_qa(args: argparse.Namespace) -> None:
    files = list_frame_files(args.src_dir, args.pattern)
    protect = [parse_hex_color(c) for c in args.protect_color.split(",") if c.strip()] if args.protect_color else []
    rep = run_animation_qa(
        files,
        out_dir=Path(args.out_dir),
        fps=args.fps,
        expected_baseline=args.baseline_y,
        key_check=args.key,
        protect_colors=protect,
    )
    print(json.dumps({"cmd": "qa", **rep}, ensure_ascii=False))


def cmd_lineup(args: argparse.Namespace) -> None:
    parsed = []
    for tok in args.items.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "=" in tok:
            lbl, p = tok.split("=", 1)
        else:
            p = tok
            lbl = Path(p).stem
        parsed.append((lbl.strip(), Path(p.strip())))
    if not parsed:
        raise ValueError("Provide --items as 'role1=path1.png,role2=path2.png'")
    rep = build_cast_lineup(parsed, Path(args.out_img))
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"cmd": "lineup", **rep}, ensure_ascii=False))


def cmd_export(args: argparse.Namespace) -> None:
    files = list_frame_files(args.src_dir, args.pattern)
    imgs = [Image.open(p).convert("RGBA") for p in files]
    w, h = imgs[0].size
    pad = args.pad
    n = len(imgs)
    cols = args.cols if args.cols else min(n, max(1, int(math.ceil(math.sqrt(n)))))
    rows = (n + cols - 1) // cols

    sheet_w = cols * (w + pad) + pad
    sheet_h = rows * (h + pad) + pad
    if args.pot:
        pw, ph = 1, 1
        while pw < sheet_w:
            pw *= 2
        while ph < sheet_h:
            ph *= 2
        sheet_w, sheet_h = pw, ph

    sheet = Image.new("RGBA", (sheet_w, sheet_h), (0, 0, 0, 0))
    rects: dict[str, tuple[int, int, int, int]] = {}
    for i, (p, im) in enumerate(zip(files, imgs)):
        r, c = divmod(i, cols)
        x = pad + c * (w + pad)
        y = pad + r * (h + pad)
        sheet.paste(im, (x, y))
        rects[p.stem] = (x, y, im.width, im.height)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    png_path = out_dir / f"{args.name}.png"
    save_png(sheet, png_path, quantize=args.quantize)

    if args.plist:
        plist_path = out_dir / f"{args.name}.plist"
        write_cocos_plist(plist_path, png_path.name, (sheet_w, sheet_h), rects)
    if args.meta:
        update_cocos_plist_meta(Path(args.meta), rects, uuid_ns=args.uuid_ns)

    # Load optional timing.json or use uniform fps
    timing_path = Path(args.src_dir) / "timing.json"
    if args.timing:
        tdata = json.loads(Path(args.timing).read_text(encoding="utf-8"))
        durs = tdata.get("durations_ms", [int(round(1000.0 / args.fps))] * n)
    elif timing_path.exists():
        tdata = json.loads(timing_path.read_text(encoding="utf-8"))
        durs = tdata.get("durations_ms", [int(round(1000.0 / args.fps))] * n)
    else:
        durs = [int(round(1000.0 / args.fps))] * n
    if len(durs) != n:
        durs = [int(round(1000.0 / args.fps))] * n

    anchor_map = {"bottom-center": [0.5, 0.0], "center": [0.5, 0.5], "top-left": [0.0, 1.0]}
    anchor = anchor_map[args.anchor]
    events = []
    if args.hit_frame is not None and 0 <= args.hit_frame < n:
        events.append({"name": "hit", "frame": args.hit_frame, "timeMs": int(sum(durs[: args.hit_frame]))})

    manifest = {
        "schema": "gameskills.anim_manifest.v1",
        "name": args.name,
        "sheet": png_path.name,
        "sheetSize": [sheet_w, sheet_h],
        "frameSize": [w, h],
        "fps": args.fps,
        "loop": args.loop,
        "anchor": anchor,
        "totalDurationMs": int(sum(durs)),
        "frames": [{"name": p.stem, "rect": list(rects[p.stem]), "durationMs": int(d)} for p, d in zip(files, durs)],
        "events": events,
    }
    manifest_path = out_dir / f"{args.name}_anim.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                "cmd": "export",
                "png": str(png_path),
                "bytes": png_path.stat().st_size,
                "sheet_size": [sheet_w, sheet_h],
                "frames": n,
                "manifest": str(manifest_path),
            },
            ensure_ascii=False,
        )
    )


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="2D Sprite Animation Forge Toolkit (gameskills)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("key", help="Weighted-YCbCr soft-matte chroma keyer + edge QA")
    p.add_argument("src")
    p.add_argument("out")
    p.add_argument("--key", default="auto", help="auto | magenta | green | blue | #RRGGBB")
    p.add_argument("--mode", choices=["still", "video"], default="still")
    p.add_argument("--local-bg", action="store_true", help="Adapt to uneven/vignetted backdrop")
    p.add_argument("--protect-color", default="", help="Comma-separated #RRGGBB swatches to protect")
    p.add_argument("--interior-despill", action="store_true")
    p.add_argument("--despill-band", type=int, default=None)
    p.add_argument("--quantize", action="store_true")
    p.add_argument("--qa-img", default="")
    p.add_argument("--report", default="")
    p.set_defaults(func=cmd_key)

    p = sub.add_parser("spill", help="Check grid cell-line crossings before slicing")
    p.add_argument("src")
    p.add_argument("--rows", type=int, required=True)
    p.add_argument("--cols", type=int, required=True)
    p.add_argument("--key", default="none", help="none | auto | magenta | green | blue")
    p.add_argument("--min-area", type=int, default=24)
    p.add_argument("--out-img", default="")
    p.add_argument("--report", default="")
    p.set_defaults(func=cmd_spill)

    p = sub.add_parser("slice", help="Valley-aware multi-row slice + unified scale/anchor alignment")
    p.add_argument("src")
    p.add_argument("out_dir")
    p.add_argument("--rows", type=int, required=True)
    p.add_argument("--cols", type=int, required=True)
    p.add_argument("--names", default="", help="Comma-separated frame names")
    p.add_argument("--key", default="none", help="Optional pre-key: none | auto | magenta | green | blue")
    p.add_argument("--target-height", type=int, default=200)
    p.add_argument("--canvas", default="auto", help="auto or WxH (e.g. 256x256)")
    p.add_argument("--align", choices=["bottom", "center"], default="bottom")
    p.add_argument("--root-x", choices=["torso", "center"], default="torso")
    p.add_argument("--pad", type=int, default=6)
    p.add_argument("--gutter-search", type=float, default=0.14)
    p.add_argument("--no-isolate", action="store_true")
    p.add_argument("--write-profile", default="")
    p.add_argument("--scale-profile", default="")
    p.add_argument("--quantize", action="store_true")
    p.add_argument("--preview", default="")
    p.set_defaults(func=cmd_slice)

    p = sub.add_parser("color-lock", help="OKLab 5-band chroma color lock against master still")
    p.add_argument("src_dir")
    p.add_argument("out_dir")
    p.add_argument("--master", required=True)
    p.add_argument("--pattern", default="*.png")
    p.add_argument("--strength", type=float, default=1.0)
    p.add_argument("--loop", action="store_true")
    p.add_argument("--no-temporal", action="store_true")
    p.add_argument("--quantize", action="store_true")
    p.add_argument("--report", default="")
    p.set_defaults(func=cmd_color_lock)

    p = sub.add_parser("loop", help="Gait loop selection or motion-energy one-shot hit retiming")
    p.add_argument("src", help="Source frame directory (ignored when --from-video is used)")
    p.add_argument("out_dir")
    p.add_argument("--from-video", default="", help="Optional MP4/MOV clip (requires ffmpeg)")
    p.add_argument("--extract-fps", type=float, default=None)
    p.add_argument("--pattern", default="*.png")
    p.add_argument("--key", default="none")
    p.add_argument("--mode", choices=["cycle", "oneshot"], default="cycle")
    p.add_argument("--target-frames", type=int, default=8)
    p.add_argument("--fps", type=float, default=10.0)
    p.add_argument("--duration-ms", type=int, default=560)
    p.add_argument("--hit-frac", type=float, default=0.40)
    p.add_argument("--hit-hold-ms", type=int, default=60)
    p.add_argument("--hit-src", type=int, default=None)
    p.add_argument("--prefix", default="frame")
    p.add_argument("--quantize", action="store_true")
    p.add_argument("--gif", default="")
    p.add_argument("--seam-img", default="")
    p.set_defaults(func=cmd_loop)

    p = sub.add_parser("hibit", help="Flat art to true hi-bit pixel art + quick hue recolor")
    p.add_argument("src", help="Single PNG or frame directory")
    p.add_argument("out_dir")
    p.add_argument("--pattern", default="*.png")
    p.add_argument("--height", type=int, default=64)
    p.add_argument("--colors", type=int, default=16)
    p.add_argument("--palette", default="", help="Existing palette JSON to reuse across actions")
    p.add_argument("--save-palette", default="")
    p.add_argument("--outline", default="auto", help="auto | dark | none | #RRGGBB")
    p.add_argument("--coverage", type=float, default=0.45)
    p.add_argument("--loop", action="store_true")
    p.add_argument("--recolor-hue", type=float, default=None, help="Shift hue in degrees for variant skins")
    p.add_argument("--recolor-sat", type=float, default=1.0)
    p.add_argument("--recolor-val", type=float, default=1.0)
    p.add_argument("--preview", default="")
    p.set_defaults(func=cmd_hibit)

    p = sub.add_parser("qa", help="Numeric + visual animation QA bundle")
    p.add_argument("src_dir")
    p.add_argument("out_dir")
    p.add_argument("--pattern", default="*.png")
    p.add_argument("--fps", type=float, default=10.0)
    p.add_argument("--baseline-y", type=int, default=None)
    p.add_argument("--key", default=None, help="Optional key family to audit residual spill (magenta|green|blue)")
    p.add_argument("--protect-color", default="", help="Comma-separated #RRGGBB swatches to exclude from key spill QA")
    p.set_defaults(func=cmd_qa)

    p = sub.add_parser("lineup", help="Multi-character / cross-action ground-line scale lineup")
    p.add_argument("out_img")
    p.add_argument("--items", required=True, help="Comma list: hero=a.png,mob=b.png,boss=c.png")
    p.add_argument("--report", default="")
    p.set_defaults(func=cmd_lineup)

    p = sub.add_parser("export", help="Compact 256-color sheet + Cocos .plist/.meta + anim_manifest.json")
    p.add_argument("src_dir")
    p.add_argument("out_dir")
    p.add_argument("name")
    p.add_argument("--pattern", default="*.png")
    p.add_argument("--fps", type=float, default=10.0)
    p.add_argument("--loop", choices=["cycle", "oneshot"], default="cycle")
    p.add_argument("--anchor", choices=["bottom-center", "center", "top-left"], default="bottom-center")
    p.add_argument("--hit-frame", type=int, default=None)
    p.add_argument("--timing", default="")
    p.add_argument("--cols", type=int, default=0)
    p.add_argument("--pad", type=int, default=2)
    p.add_argument("--pot", action="store_true", help="Pad sheet dimensions to power-of-two")
    p.add_argument("--quantize", action="store_true")
    p.add_argument("--plist", action="store_true")
    p.add_argument("--meta", default="")
    p.add_argument("--uuid-ns", default="gameskills.anim")
    p.set_defaults(func=cmd_export)

    return ap


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
