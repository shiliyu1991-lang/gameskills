#!/usr/bin/env python3
"""General-purpose 2D Game AI Art Pipeline Toolkit.

Author: shiliyu (https://github.com/shiliyu1991-lang/gameskills)
License: MIT

Supports both Python import and CLI subcommands:
  - cut           : White/black background removal, slicing (components/columns/grid), alignment, post-FX, QA sheet
  - seamless      : Half-offset cross-fade seamless ground tile + desaturation/brightness tuning
  - pack          : Optimal Shelf vs Skyline sprite atlas packing (.png + Cocos format=2 .plist + 256-color quantize + preview)
  - patch-inplace : Overwrite an existing frame inside an atlas using its exact .plist rect (preserves .plist and .meta UUIDs)
  - find-gaps     : Report collision-free empty rectangles inside an existing atlas for non-destructive frame insertion
  - patch-insert  : Insert a new sprite into an atlas gap, updating .plist and optional Cocos .plist.meta with deterministic uuid5

Dependencies: Pillow, numpy (optional: scipy for faster morphological cleanup; pure-Python BFS fallback included).
"""
import argparse
import json
import os
import plistlib
import re
import uuid
from collections import deque

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter


# ---------------------------------------------------------------------------
# Background removal & cleanup
# ---------------------------------------------------------------------------
def remove_white_bg(img: Image.Image, tol: int = 28, sat_tol: int = 26, dehalo: bool = True) -> Image.Image:
    """Flood-fill white background from all 4 image edges + optional 1px anti-halo fringe darkening."""
    rgba = np.array(img.convert("RGBA"), dtype=np.uint8)
    h, w, _ = rgba.shape
    rgb = rgba[..., :3].astype(np.float32)

    min_c = rgb.min(axis=2)
    max_c = rgb.max(axis=2)
    sat = max_c - min_c
    is_bg = (min_c > 255 - tol) & (sat < sat_tol)

    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        if cy > 0 and not visited[cy - 1, cx] and is_bg[cy - 1, cx]:
            visited[cy - 1, cx] = True
            q.append((cy - 1, cx))
        if cy + 1 < h and not visited[cy + 1, cx] and is_bg[cy + 1, cx]:
            visited[cy + 1, cx] = True
            q.append((cy + 1, cx))
        if cx > 0 and not visited[cy, cx - 1] and is_bg[cy, cx - 1]:
            visited[cy, cx - 1] = True
            q.append((cy, cx - 1))
        if cx + 1 < w and not visited[cy, cx + 1] and is_bg[cy, cx + 1]:
            visited[cy, cx + 1] = True
            q.append((cy, cx + 1))

    alpha = np.where(visited, 0.0, 255.0)
    if dehalo:
        pad_v = np.pad(visited, 1, mode="constant", constant_values=True)
        adj = (~visited) & (pad_v[:-2, 1:-1] | pad_v[2:, 1:-1] | pad_v[1:-1, :-2] | pad_v[1:-1, 2:])
        lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        fringe = adj & (min_c > 165) & (sat < 45)
        t = np.clip((245.0 - lum) / 80.0, 0.0, 1.0)
        alpha = np.where(fringe, t * 255.0, alpha)
        for c in range(3):
            rgb[..., c] = np.where(fringe, rgb[..., c] * 0.68, rgb[..., c])

    out = np.dstack([np.clip(rgb, 0, 255), np.clip(alpha, 0, 255)]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def _label_bool(mask: np.ndarray):
    """Label 4-connected True components in a 2D boolean array (uses scipy if available, else pure-Python BFS)."""
    try:
        from scipy import ndimage
        lab, n = ndimage.label(mask)
        return lab, int(n)
    except ImportError:
        h, w = mask.shape
        lab = np.zeros((h, w), dtype=np.int32)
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
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and lab[ny, nx] == 0:
                            lab[ny, nx] = cur
                            q.append((ny, nx))
        return lab, cur


def clear_holes(img: Image.Image, tol: int = 40, min_area: int = 12) -> Image.Image:
    """Clear enclosed near-white interior holes that edge flood-fill could not reach.
    Use selectively per asset — never globally on white-furred or white-robed subjects.
    """
    arr = np.array(img.convert("RGBA"))
    rgb = arr[..., :3].astype(np.int32)
    white = (rgb.min(axis=2) > 255 - tol) & (rgb.max(axis=2) - rgb.min(axis=2) < 30) & (arr[..., 3] > 0)
    lab, n = _label_bool(white)
    if n > 0:
        counts = np.bincount(lab.ravel())
        kill_ids = np.where(counts[1:] >= min_area)[0] + 1
        if len(kill_ids):
            arr[..., 3] = np.where(np.isin(lab, kill_ids), 0, arr[..., 3])
    return Image.fromarray(arr, "RGBA")


def black_to_alpha(img: Image.Image, floor: float = 14.0, gamma: float = 0.80) -> Image.Image:
    """Convert luminous VFX on pure pitch-black background into un-premultiplied RGBA."""
    arr = np.array(img.convert("RGB"), dtype=np.float32)
    mx = arr.max(axis=2)
    alpha = np.clip((mx - floor) / (255.0 - floor), 0.0, 1.0)
    alpha_vis = np.power(alpha, gamma)
    denom = np.maximum(alpha, 0.14)[..., None]
    rgb = np.clip(arr / denom, 0.0, 255.0)
    rgb = np.where((alpha_vis > 0.015)[..., None], rgb, 0.0)
    out = np.dstack([rgb, alpha_vis * 255.0]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def isolate_frame(img: Image.Image, edge_ratio: float = 0.25) -> Image.Image:
    """Drop small blobs touching the left/right edges (e.g. a neighboring frame's tail reaching into the crop)."""
    a_img = img.getchannel("A").point(lambda v: 255 if v > 40 else 0).filter(ImageFilter.MaxFilter(7))
    dilated = np.array(a_img) > 0
    alpha = np.array(img.getchannel("A")) > 40
    lab, n = _label_bool(dilated)
    if n <= 1:
        return img
    sizes = [int(np.sum(alpha & (lab == k))) for k in range(1, n + 1)]
    big = max(sizes) if sizes else 0
    keep = np.zeros_like(alpha)
    w = lab.shape[1]
    for k in range(1, n + 1):
        cols = np.where((lab == k).any(axis=0))[0]
        if len(cols) == 0:
            continue
        at_edge = (cols[0] == 0) or (cols[-1] == w - 1)
        if not (at_edge and sizes[k - 1] < big * edge_ratio):
            keep |= (lab == k)
    out = np.array(img.convert("RGBA"))
    out[..., 3] = np.where(keep, out[..., 3], 0)
    return Image.fromarray(out, "RGBA")


# ---------------------------------------------------------------------------
# Slicing strategies
# ---------------------------------------------------------------------------
def trim_box(img: Image.Image, box: tuple, alpha_thresh: int = 16) -> tuple:
    sub = img.crop(box).getchannel("A").point(lambda v: 255 if v > alpha_thresh else 0)
    bb = sub.getbbox()
    return (box[0] + bb[0], box[1] + bb[1], box[0] + bb[2], box[1] + bb[3]) if bb else box


def slice_components(img: Image.Image, min_area_ratio: int = 400) -> list:
    """Detect connected opaque regions (row-major order) using dilated alpha."""
    w, h = img.size
    min_area = max(16, (w * h) // min_area_ratio)
    a = img.getchannel("A").point(lambda v: 255 if v > 40 else 0).filter(ImageFilter.MaxFilter(9))
    ap = a.load()
    seen = bytearray(w * h)
    boxes = []
    for sy in range(0, h, 2):
        for sx in range(0, w, 2):
            if seen[sy * w + sx] or ap[sx, sy] == 0:
                continue
            q = deque([(sx, sy)])
            x0 = x1 = sx
            y0 = y1 = sy
            n = 0
            while q:
                x, y = q.popleft()
                i = y * w + x
                if seen[i] or ap[x, y] == 0:
                    continue
                seen[i] = 1
                n += 1
                if x < x0: x0 = x
                if x > x1: x1 = x
                if y < y0: y0 = y
                if y > y1: y1 = y
                if x > 0: q.append((x - 1, y))
                if x < w - 1: q.append((x + 1, y))
                if y > 0: q.append((x, y - 1))
                if y < h - 1: q.append((x, y + 1))
            if n >= min_area:
                boxes.append(trim_box(img, (x0, y0, x1 + 1, y1 + 1)))

    # Group into rows by box vertical center, then left-to-right
    boxes.sort(key=lambda b: (b[1] + b[3]) / 2.0)
    rows, cur = [], []
    for b in boxes:
        if cur and (b[1] + b[3]) / 2.0 > max(c[3] for c in cur):
            rows.append(cur)
            cur = []
        cur.append(b)
    if cur:
        rows.append(cur)
    return [b for r in rows for b in sorted(r, key=lambda b: b[0])]


def slice_columns(img: Image.Image, n: int) -> list:
    """Split a 1-row strip into n frames by finding the sparsest vertical column near each k/n mark."""
    a = np.array(img.getchannel("A"))
    h, w = a.shape
    col = (a[::2, :] > 40).sum(axis=0)
    nz = np.where(col > 0)[0]
    if len(nz) == 0:
        step = w // n
        return [(i * step, 0, (i + 1) * step, h) for i in range(n)]
    x0, x1 = int(nz[0]), int(nz[-1]) + 1
    cuts = [x0]
    for k in range(1, n):
        mid = x0 + (x1 - x0) * k // n
        span = max(1, (x1 - x0) // (3 * n))
        lo, hi = max(x0 + 1, mid - span), min(x1 - 1, mid + span)
        cuts.append(int(lo + np.argmin(col[lo:hi])))
    cuts.append(x1)
    return [trim_box(img, (cuts[i], 0, cuts[i + 1], h)) for i in range(n)]


def slice_grid(img: Image.Image, cols: int, rows: int, pad: int = 4) -> list:
    """Split an evenly spaced cols x rows grid in row-major order."""
    w, h = img.size
    cw, ch = w // cols, h // rows
    boxes = []
    for r in range(rows):
        for c in range(cols):
            raw = (c * cw + pad, r * ch + pad, (c + 1) * cw - pad, (r + 1) * ch - pad)
            boxes.append(trim_box(img, raw))
    return boxes


# ---------------------------------------------------------------------------
# Alignment, post-FX & seamless maps
# ---------------------------------------------------------------------------
def trim_alpha(img: Image.Image, thresh: int = 16) -> Image.Image:
    bb = img.getchannel("A").point(lambda v: 255 if v > thresh else 0).getbbox()
    return img.crop(bb) if bb else img


def fit_longest(img: Image.Image, size: int) -> Image.Image:
    img = trim_alpha(img)
    s = size / max(1, max(img.size))
    return img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS)


def fit_box(img: Image.Image, w: int, h: int, pad: int = 2, align: str = "center") -> Image.Image:
    """Scale trimmed sprite into (w, h) preserving aspect ratio. align: center | bottom | blade."""
    if align == "blade":
        return fit_blade_axis(img, w, h, pad=pad)
    t = trim_alpha(img)
    aw, ah = max(1, w - pad * 2), max(1, h - pad * 2)
    sc = min(aw / max(1, t.width), ah / max(1, t.height))
    nw, nh = max(1, round(t.width * sc)), max(1, round(t.height * sc))
    r = t.resize((nw, nh), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = (w - nw) // 2
    py = (h - pad - nh) if align == "bottom" else (h - nh) // 2
    out.alpha_composite(r, (px, py))
    return out


def fit_blade_axis(img: Image.Image, w: int, h: int, pad: int = 2) -> Image.Image:
    """Scale horizontal (+X) weapon sprite so its blade centerline (right 50%-90% slice) aligns vertically to h/2."""
    t = trim_alpha(img)
    ta = np.array(t.getchannel("A"))
    th, tw = ta.shape
    blade_slice = ta[:, int(tw * 0.50):max(int(tw * 0.50) + 1, int(tw * 0.90))]
    bys, _ = np.where(blade_slice > 80)
    blade_cy = float(bys.mean()) if len(bys) > 0 else th / 2.0
    aw, ah = max(1, w - pad * 2), max(1, h - pad * 2)
    sc = min(aw / max(1, tw), ah / max(1, th))
    nw, nh = max(1, round(tw * sc)), max(1, round(th * sc))
    r = t.resize((nw, nh), Image.LANCZOS)
    px = (w - nw) // 2
    ideal_py = round(h / 2.0 - blade_cy * sc)
    py = max(pad, min(h - pad - nh, ideal_py))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(r, (px, py))
    return out


def align_frames(crops: list, size: int, mode: str = "bottom") -> list:
    """Scale a sequence of animation frames by one shared scale factor onto a unified canvas."""
    trimmed = [trim_alpha(c) for c in crops]
    max_dim = max(max(c.width, c.height) for c in trimmed)
    s = size / max(1, max_dim)
    scaled = [c.resize((max(1, round(c.width * s)), max(1, round(c.height * s))), Image.LANCZOS) for c in trimmed]
    W = max(c.width for c in scaled)
    H = max(c.height for c in scaled)
    out = []
    for c in scaled:
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        px = (W - c.width) // 2
        py = (H - c.height) if mode == "bottom" else (H - c.height) // 2
        canvas.paste(c, (px, py))
        out.append(canvas)
    return out


def add_outline(img: Image.Image, ink: int = 3, halo: int = 5, halo_color=(255, 250, 210)) -> Image.Image:
    """Add dark ink outline + soft warm halo so pickups and HUD icons read on any ground."""
    pad = ink + halo + 2
    big = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (0, 0, 0, 0))
    big.paste(img, (pad, pad))
    a = big.getchannel("A").point(lambda v: 255 if v > 60 else 0)
    ink_a = a.filter(ImageFilter.MaxFilter(ink * 2 + 1))
    halo_a = ink_a.filter(ImageFilter.MaxFilter(halo * 2 + 1)).filter(ImageFilter.GaussianBlur(halo / 2.0))
    out = Image.new("RGBA", big.size, tuple(halo_color) + (0,))
    out.putalpha(halo_a.point(lambda v: int(v * 0.85)))
    ink_layer = Image.new("RGBA", big.size, (35, 25, 20, 255))
    ink_layer.putalpha(ink_a)
    out.alpha_composite(ink_layer)
    out.alpha_composite(big)
    return out


def make_seamless(img: Image.Image, size: int = 1024, sat: float = 0.75, bri: float = 0.85) -> Image.Image:
    """Half-offset cross-fade tileable texture + optional desaturation and darkening for readable gameplay."""
    img = img.convert("RGB").resize((size, size), Image.LANCZOS)
    off = Image.new("RGB", (size, size))
    h = size // 2
    off.paste(img.crop((h, h, size, size)), (0, 0))
    off.paste(img.crop((0, h, h, size)), (h, 0))
    off.paste(img.crop((h, 0, size, h)), (0, h))
    off.paste(img.crop((0, 0, h, h)), (h, h))
    mask = Image.new("L", (size, size), 0)
    m = size // 6
    ImageDraw.Draw(mask).rectangle((m, m, size - m, size - m), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(m / 2.0))
    res = Image.composite(img, off, mask)
    if sat != 1.0:
        res = ImageEnhance.Color(res).enhance(sat)
    if bri != 1.0:
        res = ImageEnhance.Brightness(res).enhance(bri)
    return res


# ---------------------------------------------------------------------------
# Atlas packing, compression, plist & non-destructive patching
# ---------------------------------------------------------------------------
def save_png(img: Image.Image, path: str, quantize: bool = True) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    rgba = img.convert("RGBA")
    if quantize:
        rgba.quantize(colors=256, method=Image.FASTOCTREE, dither=Image.FLOYDSTEINBERG).save(path, optimize=True)
    else:
        rgba.save(path, optimize=True)


def _pack_shelf(sprites: dict, max_w: int, pad: int = 2):
    items = sorted(sprites.items(), key=lambda kv: (-kv[1].height, -kv[1].width))
    x = y = shelf_h = 0
    rects = {}
    for name, im in items:
        if im.width + pad > max_w:
            return None
        if x + im.width + pad > max_w:
            x, y, shelf_h = 0, y + shelf_h + pad, 0
        rects[name] = (x, y, im.width, im.height)
        x += im.width + pad
        shelf_h = max(shelf_h, im.height)
    h = 1
    while h < max(1, y + shelf_h):
        h *= 2
    atlas = Image.new("RGBA", (max_w, h), (0, 0, 0, 0))
    for name, im in items:
        atlas.paste(im, rects[name][:2])
    return atlas, rects


def _pack_skyline(sprites: dict, max_w: int, pad: int = 2):
    items = sorted(sprites.items(), key=lambda kv: (-kv[1].height, -kv[1].width))
    sky = [(0, 0, max_w)]
    rects = {}
    for name, im in items:
        w, h = im.width + pad, im.height + pad
        if w > max_w:
            return None
        best = None
        for i in range(len(sky)):
            x = sky[i][0]
            if x + w > max_w:
                break
            y, j, covered = 0, i, 0
            while covered < w:
                y = max(y, sky[j][1])
                covered = sky[j][0] + sky[j][2] - x
                j += 1
            if best is None or y + h < best[1] + best[2] or (y + h == best[1] + best[2] and x < best[0]):
                best = (x, y, h)
        if best is None:
            return None
        x, y, h = best
        rects[name] = (x, y, im.width, im.height)
        out = []
        for sx, sy, sw in sky:
            if sx + sw <= x or sx >= x + w:
                out.append((sx, sy, sw))
                continue
            if sx < x:
                out.append((sx, sy, x - sx))
            if sx + sw > x + w:
                out.append((x + w, sy, sx + sw - x - w))
        out.append((x, y + h, w))
        out.sort()
        merged = []
        for seg in out:
            if merged and merged[-1][1] == seg[1] and merged[-1][0] + merged[-1][2] == seg[0]:
                merged[-1] = (merged[-1][0], seg[1], merged[-1][2] + seg[2])
            else:
                merged.append(seg)
        sky = merged
    top = max((rects[n][1] + sprites[n].height for n in rects), default=1)
    hh = 1
    while hh < top:
        hh *= 2
    atlas = Image.new("RGBA", (max_w, hh), (0, 0, 0, 0))
    for name, im in items:
        atlas.paste(im, rects[name][:2])
    return atlas, rects


def pack_optimal(sprites: dict, widths=(1024, 2048), pad: int = 2):
    """Run Shelf and Skyline across candidate widths and pick the smallest area atlas."""
    cands = []
    for pk in (_pack_shelf, _pack_skyline):
        for w in widths:
            res = pk(sprites, w, pad=pad)
            if res is not None:
                cands.append(res)
    if not cands:
        raise ValueError("Sprites could not fit in any candidate atlas width")
    return min(cands, key=lambda r: (r[0].width * r[0].height, r[0].width))


def write_plist(path: str, tex_name: str, size: tuple, rects: dict) -> None:
    frames = []
    for name, (x, y, w, h) in sorted(rects.items()):
        frames.append(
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
        f'{chr(10).join(frames)}\n'
        '</dict>\n'
        '<key>metadata</key><dict>\n'
        '<key>format</key><integer>2</integer>\n'
        f'<key>realTextureFileName</key><string>{tex_name}</string>\n'
        f'<key>size</key><string>{{{size[0]},{size[1]}}}</string>\n'
        f'<key>textureFileName</key><string>{tex_name}</string>\n'
        '</dict></dict></plist>\n'
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)


def read_plist_rects(plist_path: str) -> dict:
    """Return {frame_name: (x, y, w, h, rotated)} from a Cocos format=2 .plist."""
    with open(plist_path, "rb") as f:
        d = plistlib.load(f)
    rects = {}
    for k, v in d.get("frames", {}).items():
        x, y, w, h = map(int, re.findall(r"-?\d+", v["frame"]))
        rot = bool(v.get("rotated", False))
        rects[k] = (x, y, h if rot else w, w if rot else h, rot)
    return rects


def verify_no_overlap(atlas_w: int, atlas_h: int, existing: dict, new_rects: dict, pad: int = 2) -> None:
    items = list(new_rects.items())
    for i, (name, (x, y, w, h)) in enumerate(items):
        if not (0 <= x and 0 <= y and x + w <= atlas_w and y + h <= atlas_h):
            raise ValueError(f"{name} {(x, y, w, h)} out of bounds ({atlas_w}x{atlas_h})")
        for k, (rx, ry, rw, rh, _) in existing.items():
            if k in new_rects:
                continue
            if not (x + w + pad <= rx or rx + rw + pad <= x or y + h + pad <= ry or ry + rh + pad <= y):
                raise ValueError(f"{name} {(x, y, w, h)} overlaps existing {k} {(rx, ry, rw, rh)}")
        for name2, (x2, y2, w2, h2) in items[i + 1:]:
            if not (x + w + pad <= x2 or x2 + w2 + pad <= x or y + h + pad <= y2 or y2 + h2 + pad <= y):
                raise ValueError(f"{name} {(x, y, w, h)} overlaps {name2} {(x2, y2, w2, h2)}")


def find_gaps(atlas_w: int, atlas_h: int, existing: dict, min_w: int = 64, min_h: int = 64, pad: int = 2, step: int = 8) -> list:
    """Grid-accelerated maximal empty rectangle search inside an atlas."""
    gw, gh = atlas_w // step, atlas_h // step
    occ = np.zeros((gh, gw), dtype=bool)
    for x, y, w, h, _ in existing.values():
        x0 = max(0, (x - pad) // step)
        y0 = max(0, (y - pad) // step)
        x1 = min(gw, (x + w + pad + step - 1) // step)
        y1 = min(gh, (y + h + pad + step - 1) // step)
        occ[y0:y1, x0:x1] = True

    heights = np.zeros(gw, dtype=np.int32)
    cands = []
    for r in range(gh):
        heights = np.where(occ[r], 0, heights + 1)
        stack = []
        for c in range(gw + 1):
            cur_h = int(heights[c]) if c < gw else 0
            start = c
            while stack and stack[-1][1] > cur_h:
                sc, sh = stack.pop()
                rw_px, rh_px = (c - sc) * step, sh * step
                if rw_px >= min_w and rh_px >= min_h:
                    cands.append((sc * step, (r + 1 - sh) * step, rw_px, rh_px))
                start = sc
            if not stack or stack[-1][1] < cur_h:
                stack.append((start, cur_h))

    # Deduplicate heavily overlapping candidates, keeping largest areas first
    cands.sort(key=lambda b: -(b[2] * b[3]))
    kept = []
    for x, y, w, h in cands:
        if any(x >= kx and y >= ky and x + w <= kx + kw and y + h <= ky + kh for kx, ky, kw, kh in kept):
            continue
        if any(
            max(0, min(x + w, kx + kw) - max(x, kx)) * max(0, min(y + h, ky + kh) - max(y, ky))
            > 0.5 * w * h
            for kx, ky, kw, kh in kept
        ):
            continue
        kept.append((x, y, w, h))
        if len(kept) >= 12:
            break
    return kept


def make_preview(atlas: Image.Image, rects: dict, bg=(45, 95, 65, 255)) -> Image.Image:
    pv = Image.new("RGBA", atlas.size, bg)
    pv.alpha_composite(atlas.convert("RGBA"))
    d = ImageDraw.Draw(pv)
    for name, r in rects.items():
        x, y, w, h = r[:4]
        d.rectangle((x, y, x + w - 1, y + h - 1), outline=(255, 60, 60, 255), width=1)
        d.text((x + 2, y + 2), name, fill=(255, 240, 80, 255))
    return pv


def make_contact_sheet(sprites: dict, bg=(45, 95, 65, 255), pad: int = 16) -> Image.Image:
    items = list(sprites.items())
    if not items:
        return Image.new("RGBA", (64, 64), bg)
    cw = max(im.width for _, im in items) + pad * 2
    ch = max(im.height for _, im in items) + pad * 2 + 18
    cols = min(4, len(items))
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGBA", (cols * cw, rows * ch), bg)
    d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(items):
        c, r = i % cols, i // cols
        ox, oy = c * cw + pad, r * ch + pad + 18
        sheet.alpha_composite(im.convert("RGBA"), (ox, oy))
        d.rectangle((ox, oy, ox + im.width - 1, oy + im.height - 1), outline=(255, 70, 70, 255))
        d.text((c * cw + pad, r * ch + 4), f"{name} ({im.width}x{im.height})", fill=(255, 245, 110, 255))
    return sheet


def _update_cocos_meta(meta_path: str, frame_name: str, x: int, y: int, w: int, h: int, uuid_ns: str) -> None:
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)
    sub = meta.setdefault("subMetas", {})
    raw_tex_uuid = meta.get("rawTextureUuid")
    if not raw_tex_uuid and sub:
        first = next(iter(sub.values()))
        raw_tex_uuid = first.get("rawTextureUuid", "")
    existing_uuid = sub.get(frame_name, {}).get("uuid")
    uid = existing_uuid or str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{uuid_ns}.{frame_name}"))
    sub[frame_name] = {
        "ver": "1.0.6",
        "uuid": uid,
        "importer": "sprite-frame",
        "rawTextureUuid": raw_tex_uuid or "",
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
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------
def cmd_cut(a):
    img = Image.open(a.src)
    if a.crop:
        box = tuple(map(int, a.crop.split(",")))
        img = img.crop(box)
    if a.bg == "white":
        img = remove_white_bg(img, tol=a.tol, dehalo=not a.no_dehalo)
        if a.holes:
            img = clear_holes(img, tol=a.tol)
    elif a.bg == "black":
        img = black_to_alpha(img, floor=a.floor, gamma=a.gamma)
    else:
        img = img.convert("RGBA")

    names = [n.strip() for n in a.names.split(",") if n.strip()]
    if a.mode == "components":
        boxes = slice_components(img)
    elif a.mode == "columns":
        boxes = slice_columns(img, len(names))
    elif a.mode == "grid":
        cols, rows = map(int, a.grid.lower().split("x"))
        boxes = slice_grid(img, cols, rows, pad=a.grid_pad)
    else:
        boxes = [trim_box(img, (0, 0, img.width, img.height))]

    if len(boxes) != len(names):
        print(f"WARN: detected {len(boxes)} boxes, expected {len(names)}")

    crops = []
    for b in boxes[:len(names)]:
        c = img.crop(b)
        if a.isolate:
            c = isolate_frame(c)
        if a.rotate:
            c = c.rotate(a.rotate, resample=Image.BICUBIC, expand=True)
        crops.append(c)

    if a.align in ("bottom", "center"):
        processed = align_frames(crops, a.size, mode=a.align)
    else:
        processed = [fit_longest(c, a.size) for c in crops]

    os.makedirs(a.out, exist_ok=True)
    saved = {}
    for name, im in zip(names, processed):
        if a.outlined:
            im = add_outline(im)
        save_png(im, os.path.join(a.out, name + ".png"), quantize=not a.no_quantize)
        saved[name] = im
        print(f"saved {name}.png ({im.width}x{im.height})")

    if a.preview:
        make_contact_sheet(saved).convert("RGB").save(a.preview, quality=85)
        print("preview:", a.preview)


def cmd_seamless(a):
    out = make_seamless(Image.open(a.src), size=a.size, sat=a.sat, bri=a.bri)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    if a.out.lower().endswith((".jpg", ".jpeg")):
        out.save(a.out, quality=a.quality, optimize=True)
    else:
        out.save(a.out, optimize=True)
    print(f"saved seamless tile {a.out} ({out.width}x{out.height})")


def cmd_pack(a):
    sprites = {}
    for fn in sorted(os.listdir(a.src_dir)):
        if fn.lower().endswith(".png"):
            sprites[os.path.splitext(fn)[0]] = Image.open(os.path.join(a.src_dir, fn)).convert("RGBA")
    if not sprites:
        raise SystemExit("No .png files found in " + a.src_dir)
    widths = tuple(map(int, a.widths.split(",")))
    atlas, rects = pack_optimal(sprites, widths=widths, pad=a.pad)
    os.makedirs(a.out_dir, exist_ok=True)
    png_path = os.path.join(a.out_dir, a.name + ".png")
    plist_path = os.path.join(a.out_dir, a.name + ".plist")
    save_png(atlas, png_path, quantize=not a.no_quantize)
    write_plist(plist_path, a.name + ".png", atlas.size, rects)
    print(f"packed {a.name}: {atlas.size[0]}x{atlas.size[1]}, {len(rects)} frames -> {png_path}")
    if a.preview:
        make_preview(atlas, rects).convert("RGB").save(a.preview, quality=85)
        print("preview:", a.preview)


def cmd_patch_inplace(a):
    rects = read_plist_rects(a.plist)
    if a.frame not in rects:
        raise SystemExit(f"Frame '{a.frame}' not found in {a.plist}")
    x, y, w, h, rot = rects[a.frame]
    if rot:
        raise SystemExit(f"Frame '{a.frame}' is rotated in plist; handle rotation explicitly.")
    atlas = Image.open(a.atlas).convert("RGBA")
    sprite = Image.open(a.sprite).convert("RGBA")
    fitted = fit_box(sprite, w, h, pad=a.pad, align=a.align)
    # Clear target rect cleanly then paste
    blank = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    atlas.paste(blank, (x, y))
    atlas.paste(fitted, (x, y), fitted)
    save_png(atlas, a.atlas, quantize=not a.no_quantize)
    print(f"patched in-place '{a.frame}' at {(x, y, w, h)} in {a.atlas}")
    if a.preview:
        make_preview(atlas, {a.frame: (x, y, w, h)}).convert("RGB").save(a.preview, quality=85)
        print("preview:", a.preview)


def cmd_find_gaps(a):
    atlas = Image.open(a.atlas)
    existing = read_plist_rects(a.plist)
    gaps = find_gaps(atlas.width, atlas.height, existing, min_w=a.min_w, min_h=a.min_h, pad=a.pad)
    print(f"Atlas {atlas.width}x{atlas.height}, {len(existing)} existing frames. Largest free gaps:")
    for gx, gy, gw, gh in gaps:
        print(f"  x={gx:4d} y={gy:4d}  w={gw:4d} h={gh:4d}  (area={gw * gh})")


def cmd_patch_insert(a):
    atlas = Image.open(a.atlas).convert("RGBA")
    existing = read_plist_rects(a.plist)
    verify_no_overlap(atlas.width, atlas.height, existing, {a.frame: (a.x, a.y, a.w, a.h)}, pad=a.pad)

    sprite = Image.open(a.sprite).convert("RGBA")
    fitted = fit_box(sprite, a.w, a.h, pad=0, align=a.align)
    blank = Image.new("RGBA", (a.w, a.h), (0, 0, 0, 0))
    atlas.paste(blank, (a.x, a.y))
    atlas.paste(fitted, (a.x, a.y), fitted)
    save_png(atlas, a.atlas, quantize=not a.no_quantize)

    with open(a.plist, "rb") as f:
        pl = plistlib.load(f)
    pl["frames"][a.frame] = {
        "frame": f"{{{{{a.x},{a.y}}},{{{a.w},{a.h}}}}}",
        "offset": "{0,0}",
        "rotated": False,
        "sourceColorRect": f"{{{{0,0}},{{{a.w},{a.h}}}}}",
        "sourceSize": f"{{{a.w},{a.h}}}",
    }
    with open(a.plist, "wb") as f:
        plistlib.dump(pl, f, fmt=plistlib.FMT_XML, sort_keys=True)

    if a.meta and os.path.exists(a.meta):
        _update_cocos_meta(a.meta, a.frame, a.x, a.y, a.w, a.h, a.uuid_ns)
        print(f"updated Cocos meta: {a.meta}")

    print(f"inserted '{a.frame}' at {(a.x, a.y, a.w, a.h)} into {a.atlas} + {a.plist}")
    if a.preview:
        all_rects = read_plist_rects(a.plist)
        make_preview(atlas, all_rects).convert("RGB").save(a.preview, quality=85)
        print("preview:", a.preview)


def build_parser():
    ap = argparse.ArgumentParser(description="2D Game AI Art Pipeline Toolkit")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("cut", help="Remove background, slice sheet, align, and export PNGs")
    p.add_argument("src")
    p.add_argument("out")
    p.add_argument("names", help="Comma-separated output frame names")
    p.add_argument("--bg", choices=["white", "black", "none"], default="white")
    p.add_argument("--mode", choices=["components", "columns", "grid", "single"], default="components")
    p.add_argument("--grid", default="2x2", help="Grid dimensions CxR for --mode grid")
    p.add_argument("--grid-pad", type=int, default=4)
    p.add_argument("--crop", help="Pre-crop raw sheet: x0,y0,x1,y1")
    p.add_argument("--size", type=int, default=128)
    p.add_argument("--tol", type=int, default=28, help="White bg tolerance (default 28)")
    p.add_argument("--floor", type=float, default=14.0, help="Black bg noise floor")
    p.add_argument("--gamma", type=float, default=0.80, help="Black bg alpha gamma")
    p.add_argument("--no-dehalo", action="store_true")
    p.add_argument("--holes", action="store_true", help="Clear enclosed interior white holes (use selectively!)")
    p.add_argument("--isolate", action="store_true", help="Drop small edge-touching blobs from neighbor frames")
    p.add_argument("--rotate", type=float, default=0.0, help="CCW degrees to rotate sprites (e.g. face +X)")
    p.add_argument("--align", choices=["none", "bottom", "center"], default="none")
    p.add_argument("--outlined", action="store_true", help="Add dark ink border + warm halo")
    p.add_argument("--no-quantize", action="store_true")
    p.add_argument("--preview", help="Optional path for labeled QA contact sheet (.jpg)")
    p.set_defaults(func=cmd_cut)

    p = sub.add_parser("seamless", help="Make a seamless tileable ground map")
    p.add_argument("src")
    p.add_argument("out")
    p.add_argument("--size", type=int, default=1024)
    p.add_argument("--sat", type=float, default=0.75)
    p.add_argument("--bri", type=float, default=0.85)
    p.add_argument("--quality", type=int, default=85)
    p.set_defaults(func=cmd_seamless)

    p = sub.add_parser("pack", help="Pack folder of PNGs into optimal Shelf/Skyline atlas + .plist")
    p.add_argument("src_dir")
    p.add_argument("out_dir")
    p.add_argument("name", help="Atlas base name (without extension)")
    p.add_argument("--widths", default="1024,2048")
    p.add_argument("--pad", type=int, default=2)
    p.add_argument("--no-quantize", action="store_true")
    p.add_argument("--preview", help="Optional path for labeled atlas preview (.jpg)")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("patch-inplace", help="Overwrite an existing atlas frame preserving .plist & .meta")
    p.add_argument("atlas")
    p.add_argument("plist")
    p.add_argument("frame")
    p.add_argument("sprite")
    p.add_argument("--align", choices=["center", "bottom", "blade"], default="center")
    p.add_argument("--pad", type=int, default=2)
    p.add_argument("--no-quantize", action="store_true")
    p.add_argument("--preview")
    p.set_defaults(func=cmd_patch_inplace)

    p = sub.add_parser("find-gaps", help="Find empty collision-free rectangles in an existing atlas")
    p.add_argument("atlas")
    p.add_argument("plist")
    p.add_argument("--min-w", type=int, default=64)
    p.add_argument("--min-h", type=int, default=64)
    p.add_argument("--pad", type=int, default=2)
    p.set_defaults(func=cmd_find_gaps)

    p = sub.add_parser("patch-insert", help="Insert a new frame into an atlas gap, updating .plist and optional .meta")
    p.add_argument("atlas")
    p.add_argument("plist")
    p.add_argument("frame")
    p.add_argument("sprite")
    p.add_argument("--x", type=int, required=True)
    p.add_argument("--y", type=int, required=True)
    p.add_argument("--w", type=int, required=True)
    p.add_argument("--h", type=int, required=True)
    p.add_argument("--align", choices=["center", "bottom", "blade"], default="center")
    p.add_argument("--pad", type=int, default=2)
    p.add_argument("--meta", help="Optional Cocos Creator 2.x .plist.meta to update with deterministic uuid5")
    p.add_argument("--uuid-ns", default="game.atlas")
    p.add_argument("--no-quantize", action="store_true")
    p.add_argument("--preview")
    p.set_defaults(func=cmd_patch_insert)

    return ap


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
