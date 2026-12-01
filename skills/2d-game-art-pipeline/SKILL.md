---
name: 2d-game-art-pipeline
description: >-
  End-to-end AI art production pipeline for 2D games and mini-games (Cocos Creator,
  Godot, Unity 2D, Phaser, etc.): style-locked AI sprite sheet generation, white-background
  anti-halo matting and black-background luminous VFX alpha extraction, multi-strategy
  slicing and frame alignment, seamless ground map processing, procedural geometric VFX,
  256-color Shelf/Skyline sprite atlas packing, and UUID-preserving non-destructive atlas
  patching. Use when the user asks to generate, redraw, cut, clean, align, pack, or
  hot-patch 2D game sprites, monster walk cycles, skill VFX, UI kits, seamless maps, or
  audit mini-game art package sizes. Do NOT use for 3D modeling, skeletal rigging (Spine/Live2D),
  or standard React/Web UI design.
license: MIT
metadata:
  author: shiliyu
  version: "1.0.0"
  repository: https://github.com/shiliyu1991-lang/gameskills
---

# 2D Game AI Art Pipeline

Turn AI-generated sprite sheets into production-ready, draw-call-batched 2D game assets without manual Photoshop slicing or broken engine references.

## Step 1: Discover Existing Project Conventions First

Before generating or writing any assets, inspect the current workspace:
1. Check if the project already has a raw art archive (e.g. `art_raw/`), build scripts (e.g. `tools/process_art.py`), or existing `.plist` / `.meta` files.
2. **Respect existing scripts and directory layouts.** If the workspace already has a project-specific master script (such as `tools/process_art.py`), adapt to its naming, sizes, and bundle structure rather than inventing parallel folders.
3. Choose the execution mode:
   - **Full Build / New Chapter**: Generate sheets → archive into `art_raw/` → slice & pack full atlas.
   - **Incremental Redraw / New VFX (Preferred for late-stage edits)**: Use **in-place overwrite** or **collision-checked gap insertion** so existing atlas rects and engine `.meta` UUIDs remain 100% intact.

## Step 2: AI Art Generation (Style Lock & Sheet Design)

Read [prompt-templates.md](./references/prompt-templates.md) before drafting prompts. Always enforce these rules:

- **Style Anchor First**: Establish one reference anchor image (`style_anchor.png`) before batch production; reference it in every follow-up prompt (or keep batch generations in one continuous Gemini conversation).
- **Strict Background Split**:
  - Characters, monsters, items, icons, 9-slice UI panels/buttons → **pure solid white background (`#FFFFFF`), zero text, no drop shadows on background**.
  - Glowing spell/hit/aura VFX → **pure pitch-black background (`#000000`)** so outer glow alpha extracts cleanly without white fringes.
- **Batch Layout Rules**:
  - Walk cycles: 3 keyframes in one horizontal row (`neutral`, `left step`, `right step`, played `0-1-0-2`).
  - Pet / flight cycles: 4 frames in one horizontal row or clean `2x2` grid.
  - VFX / icon batches: `2x2` or `2x3` evenly spaced grid with clear margins so cells never bleed across centerlines.
- **Compliance & Licensing**: Avoid gore, blood drips, or skeletons if targeting strict app-store / mini-game review (recolor questionable red drips in post-processing). Never bake text into UI textures; for promo/share images use OFL/open-source fonts only.
- **Archive Raw Originals**: Always save raw AI outputs under an unshipped folder (e.g. `art_raw/`). If exporting from the Gemini web UI where CSP blocks direct `localhost` fetch, run [img_receiver.py](./scripts/img_receiver.py) (`python img_receiver.py --out art_raw --port 8765`).

## Step 3: Background Removal & Slicing

Use [art_kit.py](./scripts/art_kit.py) (requires `Pillow` and `numpy`; optional `scipy` for neighbor cleanup) or the project's existing processor. Select the exact strategy per asset class:

| Asset Type | Background Mode | Slicing Mode | Extra Flags / Rules |
| :--- | :--- | :--- | :--- |
| Standard sprites / monsters / icons | `white` (4-edge flood fill + 1px anti-halo fringe darkening) | `components` (dilated connected components, row-major) | Never enable `--holes` globally (eats white fur/robes) |
| Enclosed-hole sprites (multi-head necks, hollow HP frames, rings) | `white` + selective `clear_holes` | `components` or `box` | Allowlist `--holes` per specific sheet only |
| Sprites with floating detached parts (flying swords, floating flames, glowing cards) | `white` | `columns` (cuts at sparsest vertical column near each `k/n`) | Prevents detached parts from splitting into separate sprites |
| Luminous skill/boss VFX | `black` (`black_to_alpha`: luminance alpha + gamma boost + RGB un-premultiply) | `grid` (`2x2` / `2x3`) | Suppresses JPEG dark floor (`<= 14`); works in normal & additive blend |
| Noisy AI sheets with stray specks or neighboring-frame tails | `white` | `components` / `columns` + `--isolate` | Drops small edge-touching blobs (`<25%` of main mass) |

## Step 4: Alignment, Normalization & Post-FX

- **Walk Cycles (`0-1-0-2`)**: Scale all frames by one shared factor and **bottom-center align** on a unified canvas (`--align bottom`) so feet stay grounded.
- **Floating / Pet Cycles**: Share one scale and **center align** (`--align center`). Reuse frame `0` as the static UI icon so in-battle and UI looks always match.
- **Projectiles & Flying Weapons**: Rotate offline so every projectile faces **`+X` (right)**; for swords with tassels, align vertical center to the **blade centerline** (right half of sprite), not the tassel bounding box.
- **Readability Post-FX**:
  - Pickups / small HUD icons: add dark ink outline + warm bright halo (`--outlined`) so they pop on any ground color.
  - Seamless ground maps: run `art_kit.py seamless` (half-offset cross-fade) and **desaturate (`0.60–0.85`) + slightly darken (`0.74–0.90`)** so gameplay entities stay prominent.
- **Prefer Procedural Code for Geometric VFX**: For symmetrical rune arrays, warning circles, charge chevrons, crisp ink slashes, and tapered energy beams, generate them procedurally with Pillow/NumPy (4× supersampled) rather than fighting AI symmetry artifacts.

## Step 5: Packing, Compression & Non-Destructive Patching

Consult [atlas-patching.md](./references/atlas-patching.md) for full details and Cocos `.plist`/`.meta` rules.

- **Full Atlas Packing (`art_kit.py pack`)**: Evaluate both **Shelf** and **Skyline Bottom-Left** packers across `1024` and `2048` widths, pick the smallest total pixel area, output `.png` + `.plist` (format=2), and **quantize to 256-color RGBA PNG** (`FASTOCTREE` + `FLOYDSTEINBERG`, ~3× smaller).
- **Non-Destructive Patching (Default for Updates)**:
  - Replacing existing art → `art_kit.py patch-inplace`: writes directly into the existing `.plist` rect; `.plist` and `.meta` stay untouched.
  - Adding new frames → `art_kit.py find-gaps` then `art_kit.py patch-insert`: verifies zero overlap (with 2px margin), pastes into unused atlas space, updates `.plist`, and writes deterministic `uuid5` entries into `.plist.meta`.
- **Mini-Game Subpackage Discipline**: Keep boot package minimal (backdrop + loading bar only); split common combat atlas (`base`), per-chapter monster/FX atlases + maps (`chN`), pet cycles (`pets`), large on-demand backgrounds (`extra`), and 16:9 story panels (`story`).

## Step 6: Mandatory Verification & Engine Sync

Never finish an art task without running these checks:

1. **Visual Inspection (Required)**: Every cut/pack/patch step produces a labeled QA preview image (on contrasting green/dark background with red bounding boxes and frame names). Inspect it via `read_file` to verify:
   - No white/black halos or eaten white fur/highlights
   - No clipped limbs, swapped frame order, or stray neighbor-frame specks
   - Consistent visual scale, silhouette, and orientation (`+X`)
2. **Atlas Integrity**: For patches, verify overlap check passed, atlas power-of-two dimensions stayed within bounds, and quantized PNG file size did not unexpectedly bloat.
3. **Editor Cache Refresh**: If an engine editor (e.g. Cocos Creator 2.x) is open while writing files externally, trigger DB refresh (`curl http://localhost:7456/update-db`) and confirm runtime preview loads cleanly.
4. **Package Size Audit**: For WeChat/mini-game builds, verify first-package size remains safely under budget (target `< 3 MB`, hard cap `4 MB`).
