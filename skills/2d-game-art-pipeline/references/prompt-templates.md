# AI Image Generation Prompt Templates & Art Specs

Reusable prompt blueprints and formatting conventions tuned for automated matting, slicing, and atlas packing.

---

## 1. Universal Rules (Apply to Every Generation)

1. **Style Anchor First**: Generate one definitive `style_anchor.png` (or provide a reference image) establishing line weight, color palette, proportions (e.g. chibi head-to-body ratio), and shading style. Every subsequent prompt MUST reference it explicitly.
2. **Zero Text Policy**: Always include `"no text, no labels, no numbers, no watermark, no frame borders"`. Render all labels in code.
3. **Background Separation**:
   - Opaque subjects (characters, monsters, icons, UI parts): `"pure solid flat white background (#FFFFFF), no floor shadow, no ground, no gradient"`.
   - Luminous VFX (flames, lightning, slashes, aura rings, magic arrays): `"pure solid pitch-black background (#000000), isolated glowing energy VFX, no floor, no smoke touching edges"`.
4. **Spacing for Clean Slicing**: Request generous blank separation between sprites (`"clearly separated with generous empty spacing, sprites must not touch or overlap"`) so automated component or column slicing succeeds on the first pass.
5. **Compliance Guardrails** (for China mini-game / strict store review):
   - Avoid blood splatters, exposed skeletons/corpses, realistic skulls, or dark crimson drips that look like blood.
   - Replace red liquid drips with ink/gold/jade energy; style undead/mythical enemies as stylized spirits, statues, or armored warriors.

---

## 2. Prompt Templates by Asset Category

### A. 3-Frame Character / Monster Walk Cycle (`0-1-0-2`)
Used with `art_kit.py cut --bg white --mode components --align bottom` (or `--mode columns` if floating swords/particles surround the body).

```text
2D game sprite sheet matching the exact art style, brush linework, proportions, and palette of the reference image.
Subject: [DESCRIBE CHARACTER/MONSTER, silhouette, key accessories, facing direction].
Layout: 3 keyframes arranged cleanly in ONE single horizontal row, evenly spaced, same character scale and consistent ground baseline:
- Left frame: neutral idle stance
- Middle frame: left foot stepping forward
- Right frame: right foot stepping forward
Strict requirements: pure flat white background (#FFFFFF), no ground shadow, no text, no labels, no dividing lines, generous white gap between the 3 poses so limbs and tails do not touch.
```

### B. 4-Frame Flying / Pet Animation Sheet (`2x2` or `1x4`)
Used with `art_kit.py cut --bg white --mode grid --grid 2x2 --align center`.

```text
2D game sprite sheet matching the exact art style and chibi proportions of the reference image.
Subject: [DESCRIBE PET/FLYING CHARACTER, wings/ribbons/mount].
Layout: 4 smooth animation frames arranged in a clean 2x2 grid (top-left frame 1, top-right frame 2, bottom-left frame 3, bottom-right frame 4), identical scale and centered inside each quadrant.
Strict requirements: pure flat white background (#FFFFFF), NO grid lines, NO borders, NO text, NO numbers, generous empty white margin around every quadrant so nothing crosses the center lines.
```

### C. Luminous Skill / Boss / Evolved VFX Sheet (`2x2`, Pitch-Black BG)
Used with `art_kit.py cut --bg black --mode grid --grid 2x2` and `patch-insert` / `pack`.

```text
2D game visual effects (VFX) sprite sheet on a PURE PITCH-BLACK background (#000000), top-down 2D action game perspective, matching [STYLE, e.g., Chinese ink-wash xianxia with radiant gold/jade/crimson glow].
Layout: 4 distinct isolated VFX elements arranged in a clean 2x2 grid with wide pure-black empty margins around each quadrant (zero glow touching image borders or crossing the centerlines):
- Top-left: [VFX 1, specify direction e.g. flying horizontally toward the RIGHT (+X)]
- Top-right: [VFX 2]
- Bottom-left: [VFX 3]
- Bottom-right: [VFX 4]
Strict requirements: pure pitch-black background (#000000), no grid lines, no boxes, no text, no ground plane, high-contrast luminous core with soft fading outer glow.
```

### D. Projectiles / Weapons Sheet (Horizontal `+X` Alignment)
Used with `art_kit.py cut --bg white --mode columns` (or `--mode grid`).

```text
2D game weapon/projectile sprite sheet matching the exact ink-wash art style of the reference image.
Layout: [N] distinct [SWORDS/ARROWS/TALISMANS] arranged cleanly in one horizontal row / vertical stack, each pointing strictly horizontally toward the RIGHT (+X direction) with tip on the right and hilt/tail on the left.
Strict requirements: pure flat white background (#FFFFFF), crisp silhouette that reads clearly at small gameplay size, no shadows, no text, generous white padding between items.
```

### E. 9-Slice UI Panels, Buttons & Icon Kits
Used with `art_kit.py cut --bg white --mode components` (or `--mode columns` for glowing cards).

```text
2D mobile game UI kit matching [STYLE, e.g., warm xuan-paper scroll, cinnabar seal red, dark ink wood, muted antique gold].
Layout: [LIST ITEMS in exact row-major order, e.g., Row 1: primary button, secondary button, gold ad button, disabled gray button; Row 2: close button, active tab, inactive tab, video icon].
Strict requirements: pure flat white background (#FFFFFF), COMPLETELY BLANK centers with NO TEXT, NO LETTERS, NO NUMBERS, symmetrical stretchable middle sections suitable for 9-slice scaling, clean separation between components.
```

### F. Top-Down Seamless Ground Map Tile
Used with `art_kit.py seamless --size 1024 --sat 0.75 --bri 0.85`.

```text
Top-down 2D game ground texture tile, orthographic overhead view (straight down, zero perspective distortion), [THEME, e.g., misty bamboo forest stone & moss ground].
Design for seamless tiling: uniform texture density and even lighting across all four edges, no single big landmark in the center, low-contrast muted palette so foreground characters and glowing projectiles stand out clearly, no characters, no UI, no borders.
```

### G. 16:9 Cutscene / Story Panel
Resize/crop to `1024x576` JPG (`quality=82`) for subpackage distribution.

```text
16:9 widescreen 2D narrative illustration matching the exact art style and character designs of the reference anchor.
Scene: [DESCRIBE COMPOSITION, lighting, character positions, mood].
Leave clean lower-third composition breathing room for code-rendered dialogue subtitles; NO speech bubbles, NO text, NO borders.
```

---

## 3. Common AI Sheet Failure Modes & Fixes

| Symptom | Root Cause | Pipeline Fix |
| :--- | :--- | :--- |
| White fur / light paper UI eaten away | Global hole-clearing or overly high `tol` | Keep `clear_holes` OFF by default; lower `--tol` (e.g. `28-35`) or restore inner rectangle from raw image |
| One sprite split into 2-3 boxes | Floating swords, flames, or detached halo | Switch from `--mode components` to `--mode columns` or `--mode grid` |
| Neighboring frame's tail leaks into crop | Tight spacing between horizontal walk frames | Enable `--isolate` (drops small edge-touching blobs `<25%` of main frame mass) |
| White fuzzy halo on dark maps | JPEG compression blending around edges | Use refined anti-halo fringe darkening (default in `art_kit.py` `white` mode) |
| Dark gray box around glowing VFX | Black background had JPEG noise `RGB(8,8,8)` | `black_to_alpha` dark floor (`floor=14`) clamps noise cleanly to `alpha=0` |
| Captions or frame numbers generated at bottom | Model ignored "no text" | Pre-crop bottom strip via `--crop x0,y0,x1,y1` instead of regenerating a good sheet |
