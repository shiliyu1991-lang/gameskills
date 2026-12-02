---
name: 2d-sprite-anim-forge
description: >-
  Production workflow and toolkit for consistent multi-action 2D character & monster
  animations (Cocos Creator 2.x/3.x, WeChat Mini-Games, Godot, Unity 2D, Phaser):
  master-still anchoring with single-change edits, weighted-YCbCr soft-matte chroma
  keying (magenta/green/blue anti-spill with protected design colors), pre-slice
  cell-spill detection and gutter-aware multi-row slicing with cross-action unified
  scale/foot-baseline profiles, OKLab height-banded frame color-locking to eliminate
  shimmer, gait loop selection and one-shot hit-frame retiming (optional video import),
  true hi-bit pixelization and palette recoloring, visual QA (contact sheets, GIFs,
  onion-skin, dual-backdrop edge checks, cast height lineups), and compact 256-color
  Cocos .plist / manifest export. Use when creating, keying, slicing, color-locking,
  retiming, pixelizing, or QA-checking multi-frame 2D character/monster animations.
  Do NOT use for 3D modeling, Spine/Live2D skeletal rigging, or static seamless map/UI
  atlas hot-patching (pair with 2d-game-art-pipeline for full atlas packing & UUID
  hot-patches).
license: MIT
metadata:
  author: shiliyu
  version: "1.0.0"
  repository: https://github.com/shiliyu1991-lang/gameskills
---

# 2D Sprite Animation Forge

Build jitter-free, color-consistent, budget-friendly multi-action 2D character and monster animations from a single approved master still. Designed for **Cocos Creator (2.x / 3.x), WeChat Mini-Games, and indie 2D engines**, and pairs directly with [`2d-game-art-pipeline`](../2d-game-art-pipeline/SKILL.md) for full atlas packing and UUID-preserving hot-patches.

> **Core Philosophy**: Keep animation budgets lean (typically `4–10` crisp frames per action, 256-color RGBA PNGs), anchor every action to one master still and one scale/baseline profile, run deterministic numeric QA + mandatory multimodal visual inspection, and treat image-to-video (I2V) as an optional enhancement for hero/boss showcases rather than a heavy mandatory transport.

---

## Step 1: Audit Workspace & Animation Budget First

Before generating or processing frames:
1. **Inspect existing project conventions**: Check engine version (Cocos 2.4 `.plist.meta` vs Cocos 3.8 vs Godot/Phaser), existing art scripts (e.g., `tools/slice_anim_grid.py`, `tools/key_anim.py`, `tools/qa-monster-animation.py`), target canvas sizes (e.g., `128x128`, `256x256`), and subpackage size caps.
2. **Choose the right art source**:
   - **Standard mini-game / indie route (Default)**: Approved Master Still → multi-pose sprite sheet (`1x4`, `2x3`, `3x3`, etc.) on a flat chroma backdrop → `sprite_forge.py` soft-matte key, spill check, gutter slice, color-lock, QA, export.
   - **High-fluidity hero/boss route (Optional)**: Approved Master Still → short I2V video clip (only when user supplies a clip or explicitly requests I2V and `ffmpeg` is available) → `sprite_forge.py loop` selects a clean `6–10` frame cycle or retimes a slow-motion attack to game speed → color-lock → export as standard sprite frames (avoid shipping raw WebM/MP4 sprite streams to mini-games).
   - **Hi-Bit / Pixel-art route (On request)**: Never prompt an AI model for "pixel art" (it paints fake uneven pixels with 50,000+ colors). Generate **flat lineless cel-shaded art** → run `sprite_forge.py hibit` for majority-vote grid downsampling, shared character palette, temporal hysteresis, and auto-tinted 1px outlines.
3. **Pick a conflict-free chroma key** (see [master-and-prompts.md](./references/master-and-prompts.md)):
   - Default: **Magenta (`#FF00FF`)** for most warriors, animals, wood/gold/green/blue palettes.
   - Switch to **Green (`#00FF00`)** if the character wears purple, pink, or magenta.
   - Switch to **Blue (`#0000FF`)** only if the character combines green and purple/magenta.
   - For glowing/transparent VFX, use pitch-black `#000000` via `2d-game-art-pipeline` (`art_kit.py cut --bg black`), not chroma keying.

---

## Step 2: Anchor One Master Still & Lock Cast Proportions

Read [master-and-prompts.md](./references/master-and-prompts.md) before drafting prompts.

1. **Approve one `master.png` per character** first: neutral idle pose, clear silhouette, exact target facing (`right` / `left` / `3/4 front`), flat chroma key background, zero floor shadows, zero text.
2. **Fix near-misses with single-change edits — never blind re-rolls**: When a take is 90% right (wrong weapon angle, extra finger, slight color shift), edit that exact image using a strict `"THE ONLY CHANGE: ... Keep everything else identical"` prompt.
3. **Lock cast scale at generation time**: When generating additional characters in the same game (e.g., mob or boss alongside hero), draw them **standing side by side with the approved hero master on one ground line** or enforce explicit relative height rules, then verify with `sprite_forge.py lineup`.
4. **Key the master cleanly** to produce `master_rgba.png` — this becomes the ground-truth color and scale anchor for all actions:
   ```bash
   python "<skill-dir>/scripts/sprite_forge.py" key raw_master.png out/master_rgba.png \
     --key auto --mode still --qa-img out/master_edge_check.png --report out/master_key.json
   ```

---

## Step 3: Soft-Matte Chroma Keying (Zero Purple/Green Fringes)

Run `sprite_forge.py key` (requires only `Pillow` and `numpy`; optional `scipy` speeds up labeling). It replaces brittle Euclidean RGB thresholds with:
- **Border-ring median key estimation**: Handles AI and video codec backdrop drift (e.g. `(235, 21, 175)` instead of pure `(255, 0, 255)`).
- **Weighted-YCbCr soft matting**: Solves continuous edge alpha via line-consistent interior foreground candidates with inward monotonicity.
- **Luma-preserving adaptive despill**: Clamps key-channel dominance in the edge band against the subject's own deep-interior color baseline, removing pink/green halos without washing out purple armor or green cloaks.
- **Enclosed key-hole cleanup & hysteresis speck removal**: Clears trapped backdrop gaps (between legs/arms) while protecting specified design colors via `--protect-color #RRGGBB`.

```bash
# Key a sprite sheet (use --mode video for H.264/MP4 decoded frames with 4:2:0 chroma smear)
python "<skill-dir>/scripts/sprite_forge.py" key raw_sheet.png work/sheet_rgba.png \
  --key magenta --mode still --qa-img work/key_qa.png --report work/key_qa.json

# If the character wears light purple near magenta, protect that swatch explicitly:
python "<skill-dir>/scripts/sprite_forge.py" key raw_sheet.png work/sheet_rgba.png \
  --key magenta --protect-color "#9b5de5,#c77dff" --qa-img work/key_qa.png
```

---

## Step 4: Pre-Slice Spill Check, Gutter Slicing & Unified Scale Profile

Never blindly divide a sheet into fixed squares and never normalize each frame to its own alpha bounding box (per-frame bbox scaling shrinks characters when they swing wide weapons and pins airborne jumps to the floor).

1. **Check for cell-line crossings before slicing**:
   ```bash
   python "<skill-dir>/scripts/sprite_forge.py" spill work/sheet_rgba.png \
     --rows 3 --cols 3 --out-img work/spill_check.png --report work/spill.json
   ```
   If weapons, wings, or tails cross nominal grid lines, `slice` with `--gutter-search 0.12` (default) automatically shifts cuts into blank valleys near grid boundaries. If parts physically touch adjacent frames, regenerate with wider spacing.

2. **Slice & anchor the first/baseline action while saving a character `scale_profile.json`**:
   ```bash
   # Slice a 3x3 hero sheet (e.g. idle/walk/attack) with unified scale, foot baseline & torso-X lock
   python "<skill-dir>/scripts/sprite_forge.py" slice work/sheet_rgba.png work/frames/ \
     --rows 3 --cols 3 --names hero_idle_0,hero_idle_1,hero_walk_0,hero_walk_1,hero_walk_2,hero_walk_3,hero_atk_0,hero_atk_1,hero_atk_2 \
     --target-height 200 --canvas 256x256 --align bottom --root-x torso \
     --write-profile work/hero_scale_profile.json --preview work/slice_preview.png
   ```

3. **Apply the exact same `--scale-profile` to all subsequent action sheets of that character** (e.g., `hit`, `die`, `cast`, `jump`) so body scale and ground line stay 100% locked across every state:
   ```bash
   python "<skill-dir>/scripts/sprite_forge.py" slice work/sheet_atk_rgba.png work/frames_atk/ \
     --rows 2 --cols 4 --names hero_cast_0,hero_cast_1,hero_cast_2,hero_cast_3,hero_hit_0,hero_hit_1,hero_die_0,hero_die_1 \
     --scale-profile work/hero_scale_profile.json --canvas auto --align bottom
   ```

---

## Step 5: Consistency Enhancement (Color Lock, Retiming, Hi-Bit)

Apply whichever post-processing stages the asset needs:

### A. OKLab Height-Banded Color Lock (Eliminate Frame-to-Frame Shimmer)
Locks every frame's chroma (`OKLab a, b`) to `master_rgba.png` across 5 overlapping vertical height bands (feet → legs → torso → shoulders → head) while **strictly preserving lightness `L` and Alpha**, plus optional still-pixel temporal smoothing:
```bash
python "<skill-dir>/scripts/sprite_forge.py" color-lock work/frames/ work/frames_locked/ \
  --master out/master_rgba.png --pattern "hero_walk_*.png" --loop --report work/color_lock.json
```

### B. Loop Selection & One-Shot Hit Retiming (For Dense Sheets or Optional Video Clips)
- **Find the cleanest seamless cycle** from a long run/walk/idle frame sequence (or an optional `--from-video clip.mp4` when `ffmpeg` is installed):
  ```bash
  python "<skill-dir>/scripts/sprite_forge.py" loop work/raw_run_frames/ work/run_cycle/ \
    --mode cycle --target-frames 8 --fps 12 --gif work/run_3x.gif --seam-img work/run_seam.png
  ```
- **Retime a slow-motion attack / cast / hurt sequence** into snappy game timing (cuts frozen holds, compresses to `6–8` frames, pins peak motion / hit frame to `--hit-frac` with optional hit-stop hold):
  ```bash
  python "<skill-dir>/scripts/sprite_forge.py" loop work/raw_atk_frames/ work/atk_retimed/ \
    --mode oneshot --target-frames 7 --duration-ms 560 --hit-frac 0.42 --hit-hold-ms 80 --gif work/atk.gif
  ```

### C. True Hi-Bit Pixelization & Palette Recoloring (On Request)
Turn flat cel-shaded frames into authentic crisp pixel art (binary alpha, 12–20 shared colors, temporal hysteresis, eye/glint preservation, auto-tinted 1px outline) — or remap an existing palette for chapter/elite variants:
```bash
# First action learns and saves the shared character palette
python "<skill-dir>/scripts/sprite_forge.py" hibit work/frames/ work/pixel_walk/ \
  --height 64 --colors 16 --outline auto --loop --save-palette work/hero_pal.json

# Subsequent actions reuse the exact same palette & outline color
python "<skill-dir>/scripts/sprite_forge.py" hibit work/frames_atk/ work/pixel_atk/ \
  --height 64 --palette work/hero_pal.json --outline auto

# Recolor an enemy set into a Chapter 2 / Elite variant using a target hue-shift or custom palette JSON
python "<skill-dir>/scripts/sprite_forge.py" hibit work/pixel_walk/ work/pixel_walk_elite/ \
  --recolor-hue 140 --recolor-sat 1.15 --outline auto
```

---

## Step 6: Mandatory Dual QA (Numeric + Visual Inspection)

Read [animation-qa-guide.md](./references/animation-qa-guide.md) for threshold interpretation. **Numeric QA detects symptoms; it NEVER certifies anatomy, weapon identity, or appeal by itself.**

1. **Run per-action animation QA** to generate JSON metrics + 4 visual inspection artifacts (`contact.png`, `preview.gif`, `onion.png`, `edge_check.png`):
   ```bash
   python "<skill-dir>/scripts/sprite_forge.py" qa work/frames_locked/ work/qa_walk/ \
     --pattern "hero_walk_*.png" --fps 10 --baseline-y 240 --key magenta
   ```
2. **Run cast / cross-action height lineup**:
   ```bash
   python "<skill-dir>/scripts/sprite_forge.py" lineup work/cast_lineup.png \
     --items "hero=work/frames_locked/hero_idle_0.png,mob=work/mob/mob_idle_0.png,boss=work/boss/boss_idle_0.png" \
     --report work/lineup.json
   ```
3. **Inspect the generated QA images with `read_file`** before accepting:
   - Check `edge_check.png` (light & dark backdrops side by side) for zero pink/green/white fringe.
   - Check `onion.png` and `contact.png` for steady ground baseline, zero clipped swords/limbs, and smooth pose spacing (no near-duplicate half-cycles).
   - Check `cast_lineup.png` so mobs never tower unintentionally over heroes and actions of the same character share one head/body scale.
   - Report every `WARN` or `FAIL` check verbatim from `qa_report.json`. Never claim "all checks passed" if any warning remains.

---

## Step 7: Compact Export & Engine Integration

Export lean, mini-game-ready assets (256-color quantized sprite sheet PNG + Cocos format=2 `.plist` + optional UUID-preserving `.plist.meta` + universal `anim_manifest.json` with frame timings, loop mode, foot anchor, and hit event frames):

```bash
python "<skill-dir>/scripts/sprite_forge.py" export work/frames_locked/ dist/hero_walk/ hero_walk \
  --pattern "hero_walk_*.png" --fps 10 --loop cycle --anchor bottom-center \
  --hit-frame 3 --quantize --plist --meta dist/hero_walk/hero_walk.plist.meta
```

- **Packing multiple characters/VFX into one shared atlas or hot-patching an existing Cocos atlas without breaking UUIDs**: Hand off the clean PNG frames directly to [`2d-game-art-pipeline`](../2d-game-art-pipeline/SKILL.md) (`art_kit.py pack`, `find-gaps`, `patch-inplace`, `patch-insert`).
- **Cocos Creator 2.x live editor sync**: After writing files externally, trigger DB refresh (`curl http://localhost:7456/update-db`) and verify mini-game first-package budget stays safely under `3 MB` (hard cap `4 MB`).
