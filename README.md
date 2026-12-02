<div align="center">

# 🎮 GameSkills

**Battle-tested Agent Skills for 2D & Indie Game Development (Continuously Updated)**

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Language-English-0969da?style=for-the-badge" alt="English (Current)" /></a>
  <a href="./README_CN.md"><img src="https://img.shields.io/badge/%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-6e7781?style=for-the-badge" alt="切换至简体中文" /></a>
</p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Author: shiliyu](https://img.shields.io/badge/Author-shiliyu-orange.svg)](https://github.com/shiliyu1991-lang)
[![Release](https://img.shields.io/github/v/release/shiliyu1991-lang/gameskills?color=blue)](https://github.com/shiliyu1991-lang/gameskills/releases)
[![Agent Skills Standard](https://img.shields.io/badge/Standard-Agent%20Skills%20(SKILL.md)-informational.svg)](#repository-layout)

</div>

---

## Overview

`GameSkills` is an open-source collection of **Agent Skills (`SKILL.md` open standard)** distilled from real-world 2D and mini-game production workflows.  
Compatible with **Antigravity, Claude Code, Cursor, Gemini CLI, Codex**, and any coding agent supporting the Agent Skills specification. New game-dev skills (balance simulation, procedural audio, store promo automation, package auditing, etc.) will be added over time.

---

## 📦 Skills Catalog

| Skill | Path | Purpose | Recommended AI Models | Status |
| :--- | :--- | :--- | :--- | :--- |
| **`2d-game-art-pipeline`** | [`skills/2d-game-art-pipeline`](./skills/2d-game-art-pipeline) | End-to-end 2D game AI art pipeline: style-locked sprite sheets, white-bg anti-halo matting, black-bg luminous VFX alpha extraction, multi-strategy slicing & alignment, seamless maps, 256-color Shelf/Skyline atlas packing, and UUID-preserving non-destructive atlas patching | **Orchestration & QA**: Multimodal strong tool-use models (Gemini Pro / Claude Sonnet·Opus / GPT-5)<br>**Image Gen**: Gemini native image gen / GPT Image | ✅ Available |
| **`2d-sprite-anim-forge`** | [`skills/2d-sprite-anim-forge`](./skills/2d-sprite-anim-forge) | Multi-action 2D character & monster animation forge: master-still anchoring, weighted-YCbCr soft-matte chroma keying (magenta/green/blue anti-spill), pre-slice spill checks & gutter slicing with cross-action unified scale profiles, OKLab 5-band color locking, gait loop selection & one-shot hit retiming, true hi-bit pixelization & palette recoloring, full visual QA (GIF/onion-skin/edge/lineup), and compact Cocos `.plist` / manifest export | **Orchestration & QA**: Multimodal strong tool-use models (Gemini Pro / Claude Sonnet·Opus / GPT-5)<br>**Image Gen**: Gemini / GPT Image (optional I2V clip input) | ✅ Available |

> More game development skills are on the way — feel free to Star / Watch this repository for updates.

---

## 🔧 Skill Details

### 1. `2d-game-art-pipeline`

#### Purpose
Automates the entire journey from raw AI-generated sprite sheets to draw-call-batched, package-budget-friendly 2D game assets for **Cocos Creator, Godot, Unity 2D, Phaser**, and mini-game platforms:
- **Style-Locked Prompt Blueprints**: Ready-to-use templates for style anchors, 3-frame walk cycles (`0-1-0-2`), 4-frame pet/flight cycles, pitch-black `2x2` glowing VFX sheets, horizontal `+X` projectiles, zero-text 9-slice UI kits, seamless ground tiles, 16:9 cutscene panels, and review-compliance guardrails ([`references/prompt-templates.md`](./skills/2d-game-art-pipeline/references/prompt-templates.md)).
- **Dual-Channel Matting**:
  - White background: 4-edge BFS flood fill + 1px anti-halo fringe darkening + opt-in selective interior hole clearing (protects white fur/robes).
  - Pitch-black luminous VFX: `black_to_alpha` max-channel alpha mapping + gamma glow lift + RGB un-premultiplication for clean normal & additive blending.
- **Multi-Strategy Slicing & Game-Ready Alignment**: Dilated connected components (row-major), sparsest vertical column projection (`columns`, ideal for detached floating swords/flames), fixed grids (`grid`), neighbor-frame edge blob isolation (`isolate`), shared-scale bottom-center walk alignment, sword blade-axis centering, pickup outlines/halos, and half-offset cross-fade seamless maps with desaturation/darkening.
- **Optimal Packing & UUID-Preserving Hot-Patching**: Competes Shelf vs. Skyline Bottom-Left across 1024/2048 widths, compresses to 256-color RGBA PNG (~3× smaller), and supports **in-place rect overwrites** as well as **collision-checked gap insertion with deterministic `uuid5` Cocos `.plist.meta` updates** ([`references/atlas-patching.md`](./skills/2d-game-art-pipeline/references/atlas-patching.md)).
- **Bundled Standalone Scripts**: [`scripts/art_kit.py`](./skills/2d-game-art-pipeline/scripts/art_kit.py) (CLI + importable Python toolkit) and [`scripts/img_receiver.py`](./skills/2d-game-art-pipeline/scripts/img_receiver.py) (local CSP-bypass relay for exporting web-generated images).

#### Recommended AI Models

| Role | Recommended Models | Why |
| :--- | :--- | :--- |
| **Coding & Visual QA Agent** (executes scripts, verifies labeled QA previews) | • **Gemini 2.5 Pro / Gemini 3 / Gemini 4 series**<br>• **Claude Sonnet 4 / Opus 4 series**<br>• **GPT-5 / Codex multimodal series** | Requires both **reliable shell/Python tool calling** and **multimodal vision** to inspect generated contact sheets and atlas previews for halos, mis-slices, or clipped limbs. Avoid text-only models or tiny models with weak tool use. |
| **Image Generation Model** (produces raw sprite sheets) | • **Gemini native image generation** (long-session style anchoring / Imagen)<br>• **GPT Image** (`gpt-image-1` / 4o Image) | Strongest prompt adherence for solid white/pitch-black backgrounds, zero-text UI kits, clean `2x2` / `1x3` layouts, and reference style locking. All Python processing scripts are model-agnostic. |

#### Installation

1. **Install via CLI**:
   ```bash
   npx skills add shiliyu1991-lang/gameskills --skill 2d-game-art-pipeline
   ```
2. **Or clone and copy into your agent's skills directory**:
   ```bash
   git clone https://github.com/shiliyu1991-lang/gameskills.git
   ```
   Copy `skills/2d-game-art-pipeline` to:
   - **Antigravity**: `~/.gemini/config/skills/` (global) or `<project>/.agents/skills/` (workspace)
   - **Claude Code**: `~/.claude/skills/` (global) or `<project>/.claude/skills/` (workspace)
   - **Cursor / Codex / Gemini CLI**: `<project>/.agents/skills/`

3. **Install Python dependencies**:
   ```bash
   pip install pillow numpy
   # Optional: accelerates connected-component cleanup (pure-Python fallback is built in)
   pip install scipy
   ```

#### Usage

**Option A — Natural Language in Your AI Coding Agent**  
Simply ask your agent to perform 2D art tasks, for example:
- *"Generate a 3-frame monster walk sheet matching our style anchor, remove the white background, bottom-align the frames, and pack them into an optimized 256-color atlas with a labeled QA preview."*
- *"Extract alpha from this pitch-black 2x2 VFX sheet, find free gaps in `battle.png`, and insert the new frames without breaking existing `.plist` rects or `.meta` UUIDs."*
- *"Convert this raw ground texture into a 1024x1024 seamless tile and slightly desaturate/darken it so projectiles pop."*

**Option B — Direct CLI Usage (`art_kit.py`)**
```bash
# 1. Cut white-bg 3-frame walk strip with bottom alignment & QA contact sheet
python skills/2d-game-art-pipeline/scripts/art_kit.py cut raw_mon.png out_frames/ mon_0,mon_1,mon_2 \
  --bg white --mode components --align bottom --size 128 --preview qa_mon.jpg

# 2. Extract luminous 2x2 VFX from pitch-black background
python skills/2d-game-art-pipeline/scripts/art_kit.py cut raw_vfx.png out_vfx/ fx_1,fx_2,fx_3,fx_4 \
  --bg black --mode grid --grid 2x2 --size 160 --preview qa_vfx.jpg

# 3. Create desaturated seamless ground map tile
python skills/2d-game-art-pipeline/scripts/art_kit.py seamless raw_map.png map_ch1.jpg \
  --size 1024 --sat 0.72 --bri 0.85

# 4. Pack optimal Shelf/Skyline atlas (.png + Cocos format=2 .plist + 256-color quantize)
python skills/2d-game-art-pipeline/scripts/art_kit.py pack out_frames/ dist_atlas/ battle \
  --widths 1024,2048 --preview atlas_preview.jpg

# 5. In-place sprite replacement preserving .plist rects & .meta UUIDs
python skills/2d-game-art-pipeline/scripts/art_kit.py patch-inplace battle.png battle.plist fx_sword new_sword.png \
  --align blade

# 6. Find empty gaps & insert new frame with overlap verification + deterministic uuid5 meta update
python skills/2d-game-art-pipeline/scripts/art_kit.py find-gaps battle.png battle.plist --min-w 96 --min-h 96
python skills/2d-game-art-pipeline/scripts/art_kit.py patch-insert battle.png battle.plist fx_new out_vfx/fx_1.png \
  --x 650 --y 1748 --w 128 --h 128 --meta battle.plist.meta --preview atlas_patched.jpg

# 7. Launch local CSP-bypass image relay for web AI art exports
python skills/2d-game-art-pipeline/scripts/img_receiver.py --out art_raw --port 8765
```

---

### 2. `2d-sprite-anim-forge`

#### Purpose
Dedicated to **consistent, jitter-free multi-action 2D character & monster animations** (pairs directly with `2d-game-art-pipeline` for full atlas packing and UUID-preserving hot-patching):
- **Master Still & Single-Change Edits**: Anchors every action and cast member to one approved `master_rgba.png` ([`references/master-and-prompts.md`](./skills/2d-sprite-anim-forge/references/master-and-prompts.md)) and uses surgical `"THE ONLY CHANGE"` edits instead of blind re-rolls.
- **Weighted-YCbCr Soft-Matte Chroma Keying (`key`)**: Auto-estimates drifted AI/video backdrops from the border ring, solves smooth edge alpha via interior foreground candidates, applies luma-preserving adaptive despill without damaging purple/green outfits (`--protect-color`), and outputs a side-by-side light/dark edge check image.
- **Pre-Slice Spill Check & Cross-Action Unified Scale (`spill` / `slice`)**: Detects weapons/wings crossing nominal grid lines, shifts cuts into blank valleys, locks horizontal torso-core center (immune to outstretched weapons), and shares one `scale_profile.json` across `idle`, `walk`, `attack`, `hit`, and `die`.
- **OKLab Height-Banded Color Lock (`color-lock`)**: Eliminates frame-to-frame color shimmer across 5 overlapping vertical body bands while strictly preserving lightness `L` and alpha.
- **Loop Selection & One-Shot Hit Retiming (`loop`)**: Finds lowest-seam walk/run cycles or cuts slow-motion attack holds to snappy `6–8` frame mini-game timing with pinned hit frames (supports frame folders or optional `--from-video` when `ffmpeg` is installed).
- **True Hi-Bit Pixelization & Variant Recoloring (`hibit`)**: Converts flat cel-shaded art into crisp binary-alpha pixel sprites (K-Means++ shared palette, majority-vote downscale, temporal hysteresis, eye-safe despeckle, auto-tinted 1px outline) and generates hue-shifted elite/chapter skins.
- **Dual Numeric + Visual QA & Compact Export (`qa` / `lineup` / `export`)**: Produces labeled contact sheets, GIFs, onion-skin overlays, dual-backdrop edge checks, cast height lineups ([`references/animation-qa-guide.md`](./skills/2d-sprite-anim-forge/references/animation-qa-guide.md)), and 256-color Cocos format=2 `.plist` + UUID-preserving `.plist.meta` + universal `anim_manifest.json`.
- **Bundled Standalone Script**: [`scripts/sprite_forge.py`](./skills/2d-sprite-anim-forge/scripts/sprite_forge.py) (9 subcommands, pure Python + Pillow + NumPy; `scipy` & `ffmpeg` optional).

#### When to Use Which Skill
- **`2d-game-art-pipeline`**: Static sprites, 3-frame simple walks, pitch-black glowing VFX, 9-slice UI kits, seamless ground maps, full Shelf/Skyline atlas packing, and UUID-preserving hot-patches.
- **`2d-sprite-anim-forge`**: Multi-action character/monster animation sheets (`3x3`, `2x4`, `6–12` frames), chroma-keyed soft matting, cross-action unified scale/baseline locking, OKLab frame color-locking, loop/hit retiming, true hi-bit pixelization, and animation visual QA.

#### Installation
```bash
npx skills add shiliyu1991-lang/gameskills --skill 2d-sprite-anim-forge
pip install pillow numpy   # optional: scipy (faster labeling), ffmpeg (only for --from-video)
```

#### Usage

**Option A — Natural Language in Your AI Coding Agent**
- *"Soft-matte key this magenta 3x3 hero sheet while protecting the purple sash, run a spill check, slice with a shared torso-centered scale profile, color-lock against `master_rgba.png`, and show me the QA contact sheet and onion-skin."*
- *"Retime this slow-motion attack sequence into a snappy 7-frame 560ms one-shot with the hit pinned at 40%, then export a 256-color Cocos `.plist` and `anim_manifest.json`."*
- *"Convert these flat cel-shaded walk frames into 64px true hi-bit pixel art with a shared 16-color palette and auto-tinted outline, then generate a hue-shifted Chapter 2 elite variant."*

**Option B — Direct CLI Usage (`sprite_forge.py`)**
```bash
# 1. Soft-matte chroma key + light/dark edge QA (protecting purple outfit swatches)
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py key raw_sheet.png work/sheet_rgba.png \
  --key auto --protect-color "#8e44ad" --qa-img work/edge_check.png

# 2. Check cell-line spills, then valley-slice & save character scale_profile.json
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py spill work/sheet_rgba.png --rows 3 --cols 3 --out-img work/spill.png
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py slice work/sheet_rgba.png work/frames/ \
  --rows 3 --cols 3 --target-height 180 --canvas auto --align bottom --root-x torso \
  --write-profile work/hero_profile.json --preview work/slice_preview.png

# 3. OKLab 5-band color lock against keyed master
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py color-lock work/frames/ work/locked/ \
  --master work/master_rgba.png --loop

# 4. Select cleanest walk cycle OR retime slow-motion attack with pinned hit frame
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py loop work/raw_atk/ work/atk_retimed/ \
  --mode oneshot --target-frames 7 --duration-ms 560 --hit-frac 0.40 --hit-hold-ms 80 --gif work/atk.gif

# 5. Convert flat art to true hi-bit pixel art (+ optional hue-shifted elite variant)
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py hibit work/locked/ work/pixel_walk/ \
  --height 64 --colors 16 --outline auto --loop --save-palette work/hero_pal.json --preview work/pixel_qa.png

# 6. Run full QA bundle (contact.png, preview.gif, onion.png, edge_check.png, qa_report.json) & cast lineup
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py qa work/locked/ work/qa_walk/ --fps 10 --key magenta
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py lineup work/cast_lineup.png \
  --items "hero=work/locked/frame_00.png,mob=work/mob/frame_00.png,boss=work/boss/frame_00.png"

# 7. Export 256-color sprite sheet + Cocos .plist/.meta + anim_manifest.json
python skills/2d-sprite-anim-forge/scripts/sprite_forge.py export work/locked/ dist/hero_walk/ hero_walk \
  --fps 10 --loop cycle --anchor bottom-center --quantize --plist --meta dist/hero_walk/hero_walk.plist.meta
```

---

## 🗂️ Repository Layout

```text
gameskills/
├── README.md                        # English homepage (default)
├── README_CN.md                     # 简体中文说明页
├── CITATION.cff                     # Citation metadata (GitHub "Cite this repository")
├── LICENSE                          # MIT License (Copyright shiliyu)
└── skills/
    └── <skill-name>/
        ├── SKILL.md                 # Required: YAML frontmatter (with author/version metadata) + SOP
        ├── references/              # Optional: progressive-disclosure templates & specs
        └── scripts/                 # Optional: standalone executable helper scripts
```

---

## 👤 Author, Citation & License

- **Author**: **shiliyu** ([@shiliyu1991-lang](https://github.com/shiliyu1991-lang))
- **Citation**: Click **"Cite this repository"** in the GitHub sidebar (powered by [`CITATION.cff`](./CITATION.cff)), or credit `shiliyu — https://github.com/shiliyu1991-lang/gameskills` when reusing or adapting these skills.
- **License**: [MIT](./LICENSE) © 2026 shiliyu
