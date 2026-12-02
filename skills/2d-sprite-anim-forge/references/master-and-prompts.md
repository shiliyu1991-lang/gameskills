# Master Still, Chroma Keying & Animation Prompt Blueprints

Reusable prompt specifications engineered to prevent identity drift, color flicker, clipped weapons, and broken limbs across multi-action 2D sprite production.

---

## 1. Choosing the Right Chroma Key Color

Never use a key color that overlaps the character's main outfit or skin:

| Subject Palette | Recommended Key | Notes |
| :--- | :--- | :--- |
| Most warriors, wood/gold/iron, red/orange/green/blue characters | **Magenta (`#FF00FF`)** | Highest separation from natural tones and foliage |
| Purple/pink mages, cherry-blossom/demon/poison enemies | **Green (`#00FF00`)** | Prevents purple armor/capes from losing chroma during despill |
| Mixed purple + green subjects (e.g., jungle witch) | **Blue (`#0000FF`)** | Avoid if character has cyan/cobalt armor |
| White-furred / paper-style / standard static sheets | **White (`#FFFFFF`)** via `2d-game-art-pipeline` | Use `art_kit.py --bg white` if no chroma backdrop is needed |
| Luminous spells, flames, lightning, aura rings | **Pitch Black (`#000000`)** via `2d-game-art-pipeline` | Use `art_kit.py --bg black` (`black_to_alpha`), never chroma key |

> **Rule**: Always state `"pure flat unlit solid [KEY COLOR] background (#HEX), ZERO ground shadow, ZERO floor line, ZERO gradient, ZERO text, ZERO borders"`.

---

## 2. Master Still Specification (`master.json`)

Approve **one** master still per character before generating any actions. Save a compact `master.json` alongside `master_rgba.png` so every downstream prompt reuses identical identity wording and scale rules:

```json
{
  "name": "hero_swordsman",
  "role": "hero",
  "facing": "right",
  "key_color": "#FF00FF",
  "target_height": 200,
  "identity_recap": "chibi 2.5-head-tall Chinese ink-wash swordsman with dark topknot, cyan-white robe with dark ink trim, crimson waist sash, wooden gourd on belt, holding a bronze-hilted steel sword in right hand",
  "forbidden_drift": [
    "never change weapon hand or sword hilt design",
    "never drop the crimson waist sash",
    "never turn around or flip facing direction"
  ]
}
```

### Master Still Prompt Template

```text
2D game character master still matching the exact art style, line weight, shading, and proportions of the reference style anchor.
Subject: [IDENTITY_RECAP].
Pose: neutral standing idle stance, side/three-quarter view facing strictly RIGHT, full body head-to-toe clearly visible, comfortable breathing room around head, feet, and weapon tip (do not touch image edges).
Rendering: crisp clean silhouette, clear value contrast between near limb and far limb (far leg and far arm slightly darker so gait cycles read clearly).
Background: pure flat solid unlit magenta (#FF00FF), zero ground shadow, zero vignette, zero text, zero UI, zero frame.
```

---

## 3. Single-Change Edit Prompt ("THE ONLY CHANGE")

When a generated master still or sheet is 90% right, **never re-roll from scratch** (which alters face, palette, and proportions). Attach the near-miss image and issue a surgical single-change edit:

```text
Edit the attached image.
THE ONLY CHANGE: [DESCRIBE ONE EXACT FIX, e.g., "shorten the sword blade by 20% so the tip stays well inside the frame" OR "recolor the belt sash from blue to crimson red #C82828"].
Keep the exact character face, pose, proportions, lighting, line style, scale, position, and pure flat magenta (#FF00FF) background 100% identical everywhere else.
```

---

## 4. Cast Consistency Prompt (Side-by-Side Lineup)

When adding a new monster, NPC, or boss to the same game, generate it **next to the approved hero master** so the image model locks relative pixel density, line thickness, and height automatically:

```text
Attach: [hero_master.png] as the LEFT character reference.
Draw TWO full-body characters standing side by side on the same flat horizontal ground line over a pure solid magenta (#FF00FF) background:
- LEFT: reproduce the attached hero character identically as a height and style reference.
- RIGHT (with generous empty magenta gap between them): [NEW CHARACTER IDENTITY_RECAP], facing LEFT or matching game camera, standing at [TARGET RELATIVE HEIGHT, e.g., "0.85x the hero's height" for a normal mob, or "1.6x the hero's height" for a boss].
Strict rules: identical line weight, shading style, and brush texture between both characters; zero ground shadows, zero text, zero dividing lines.
```

Crop the right half after generation and run `sprite_forge.py key` + `sprite_forge.py lineup` to confirm proportions.

---

## 5. Multi-Action Sprite Sheet Templates

### A. 3×3 Compact Action Sheet (Ideal for Tower Defense / Roguelike Mini-Games)

Produces 9 consistent frames in one generation (e.g., `idle`, `walk ×4`, `attack ×3`, `hit`/`die`) with low cost and strong identity coherence:

```text
2D game character animation sprite sheet of the EXACT character in the attached master reference: [IDENTITY_RECAP].
Layout: clean 3 rows × 3 columns grid (9 evenly spaced cells, generous empty magenta gap around every cell so weapons and limbs NEVER cross cell centerlines):
- Row 1 (left to right): [1] neutral idle stance, [2] idle breath down/ready, [3] walk contact (near leg forward, far leg back)
- Row 2 (left to right): [4] walk passing, [5] walk opposite contact (far leg forward, near leg back), [6] walk opposite passing
- Row 3 (left to right): [7] attack wind-up (weapon raised), [8] attack peak strike (wide clear swing), [9] attack recovery / hurt recoil
Strict rules: EVERY cell keeps the exact same character head size, body scale, facing direction (RIGHT), and consistent invisible ground baseline along each row; far leg is noticeably darker than near leg; pure flat solid magenta (#FF00FF) background; NO grid lines, NO borders, NO labels, NO shadows, NO motion blur trails bleeding outside the cell.
```

### B. Dedicated Single-Action Sheet (6–8 Frames for Hero / Boss)

Use `2 rows × 3 cols` (6 frames) or `2 rows × 4 cols` (8 frames) when an action needs smoother motion (e.g., boss charge, multi-hit slash, death dissolve):

- **Walk / Run (`2×4` = 8 frames, strict two-step cycle)**:
  - Row 1: `(1) near-foot contact`, `(2) near-foot down`, `(3) passing`, `(4) push-off`
  - Row 2: `(5) far-foot contact`, `(6) far-foot down`, `(7) opposite passing`, `(8) opposite push-off`
  - *Tip*: Explicitly specify `"near leg brighter, far leg one shade darker"` so the two half-cycles never look identical (`near-duplicate` failure).
- **Attack / Cast (`2×3` = 6 frames, one-shot)**:
  - `(1) anticipation start`, `(2) max wind-up hold`, `(3) fast forward strike (impact)`, `(4) full follow-through`, `(5) settle`, `(6) return near neutral`.
  - Keep oversized elemental waves/slash arcs **out** of the character body sheet — spawn separate VFX sprites in engine so hitboxes and draw order stay clean.

---

## 6. Flat Cel-Shaded Prompt for Hi-Bit Pixel Art (`sprite_forge.py hibit`)

**Never prompt for "pixel art" or "16-bit sprite" here.** Let the AI do what it excels at — clean flat shapes — and let `sprite_forge.py hibit` construct exact pixels deterministically:

```text
Clean flat lineless 2D cel-shaded game character illustration (Vector / flat-color anime style, ZERO outlines, ZERO pixelation, ZERO painterly gradients, ZERO soft airbrush).
Subject: [IDENTITY_RECAP], facing RIGHT.
Color discipline: at most 2–3 flat solid tones per material (base tone, crisp hard-edged shadow, small hard highlight), high silhouette clarity, expressive readable eyes.
Background: pure flat solid magenta (#FF00FF), zero ground shadow, zero text, zero borders.
```

---

## 7. Optional Image-to-Video (I2V) Motion Prompt & Retake Fix Clauses

Only use I2V for showcase heroes/bosses when `ffmpeg` and a video route are available. Always start from the padded opaque `master.png` on the chroma key and compress back to `6–10` frames with `sprite_forge.py loop`:

```text
The exact same [IDENTITY_RECAP] from the first frame, side view facing strictly RIGHT, performing a steady in-place [ACTION: e.g., brisk run cycle / single crisp sword slash and return to stance].
Camera: completely locked static orthographic 2D camera, zero zoom, zero pan, zero rotation.
Background: pure flat unlit solid magenta (#FF00FF) behind the character throughout the entire clip, zero floor shadow, zero particles, zero lens flare, zero text.
```

### Targeted Retake Fix Clauses (Append Only When a Take Fails QA)

| Failure Mode | Append This Clause |
| :--- | :--- |
| Character turns around or faces camera (`never-turn`) | `Maintain strict side profile facing RIGHT for the entire duration; never rotate torso toward camera.` |
| Camera zooms in/out (`no-zoom`) | `Keep character pixel height 100% constant; locked tripod camera with zero push-in or pull-out.` |
| Weapon morphs or disappears (`weapon-shape`) | `Keep the exact same sword shape, size, and grip in the right hand on every frame.` |
| Outfit colors drift/shimmer (`keep-colors`) | `Lock all clothing, hair, and armor colors strictly to the first frame with flat constant lighting.` |
| Feet float or clip bottom edge (`feet-grounded`) | `Keep feet planting along the same horizontal ground line well above the bottom frame border.` |
| Stray flashes/glows pollute backdrop (`no-flares`) | `No magic glows, no speed lines, no dust clouds, no sparks against the magenta backdrop.` |
