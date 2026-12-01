# Atlas Packing, Non-Destructive Patching & Mini-Game Packaging

Detailed reference for maintaining draw-call-batched sprite atlases without breaking existing engine references or exceeding mobile/mini-game package budgets.

---

## 1. Decision Matrix: Full Repack vs. Non-Destructive Patch

| Scenario | Recommended Strategy | Why |
| :--- | :--- | :--- |
| Brand-new game or brand-new chapter atlas (`mon_chN`) | **Full Pack** (`art_kit.py pack`) | No existing references to break; Shelf vs Skyline picks optimal power-of-two size |
| Redrawing / polishing an existing sprite, hero, sword, or monster | **In-Place Overwrite** (`art_kit.py patch-inplace`) | Fits new art into exact existing `.plist` rect; `.plist` and `.meta` stay 100% untouched |
| Adding 1–12 new VFX / icons to an already-shipped atlas | **Collision-Checked Gap Insert** (`art_kit.py find-gaps` + `patch-insert`) | Packs into unused atlas area, verifies zero overlap, keeps all old rects & UUIDs intact |
| Adding 20+ new sprites that exceed empty atlas space | **New dedicated sub-atlas / bundle** or **Full Pack + full QA** | Avoids forcing 2048×2048 texture bloat on low-end mobile GPUs |

---

## 2. How Optimal Packing & Compression Work

1. **Dual Packer Competition**: `art_kit.py pack` runs both:
   - **Shelf packer** (fast row-by-row sorted by height)
   - **Skyline Bottom-Left packer** (tighter packing for mixed-size sprites)
   across widths `1024` and `2048`, selecting the layout with the smallest power-of-two area `width * height`.
2. **Padding**: Always keep `2px` transparent padding between frames to prevent bilinear texture bleeding on GPU sampling.
3. **256-Color Indexed RGBA Compression**:
   ```python
   img.convert("RGBA").quantize(
       colors=256,
       method=Image.FASTOCTREE,
       dither=Image.FLOYDSTEINBERG,
   ).save(path, optimize=True)
   ```
   - Reduces PNG file size by **~3×** while retaining smooth alpha transparency.
   - Exception: if a single atlas holds delicate smooth multi-hue luminous gradients and banding appears on QA inspection, pass `--no-quantize` or separate VFX into its own atlas.

---

## 3. Cocos Creator 2.x `.plist` & `.plist.meta` Preservation Rules

Cocos Creator 2.x stores SpriteAtlas frame definitions in two paired files:
- **`<atlas>.plist`** (XML format=2): maps frame name → `frame: {{x,y},{w,h}}`, `offset: {0,0}`, `rotated: false`, `sourceColorRect: {{0,0},{w,h}}`, `sourceSize: {w,h}`.
- **`<atlas>.plist.meta`** (JSON): maps every frame name inside `subMetas` to a stable `uuid` plus `rawTextureUuid`, `trimX/Y`, `width/height`, `rawWidth/rawHeight`.

### Rules for Safe Patching
1. **Never regenerate existing UUIDs.** For newly inserted frames, derive deterministic UUIDs via `uuid.uuid5(uuid.NAMESPACE_DNS, f"{project_ns}.{atlas}.{frame_name}")` so re-running the patch script is 100% idempotent.
2. **Enforce overlap assertion before writing**: Check every new `(x, y, w, h)` against bounds `(0..atlas_w, 0..atlas_h)` and all existing frames (handling `rotated == true` by swapping `rw, rh`) with at least `2px` clearance.
3. **Preserve 256-color quantization** when saving back the modified atlas PNG so a small patch doesn't suddenly triple the atlas file size from 350 KB to 1.1 MB.
4. **Refresh open editor DB**: After modifying files externally while Cocos Creator 2.x is open, run:
   ```bash
   curl http://localhost:7456/update-db
   ```

---

## 4. Mini-Game Subpackage Strategy (WeChat 4 MB First-Package Cap)

Organize art output into load-on-demand bundles so the first package stays **< 3 MB** (leaving headroom for JS code hardening/obfuscation):

| Bundle / Folder | Load Timing | Contents |
| :--- | :--- | :--- |
| `resources/ui/` (First Package) | Instant boot | Only boot backdrop (JPG q=80) + loading progress bar |
| `base/` (Subpackage) | Boot progress bar | Common battle atlas (`battle.png/plist`) + regular UI single PNGs |
| `ch1/` … `chN/` (Subpackages) | Ch1 at boot; Ch2+ on stage enter | Per-chapter monster + chapter-only FX atlas (`mon_chN`), seamless `map_chN.jpg`, chapter story panels |
| `pets/` (Subpackage) | On-demand / post-boot | Animated 4-frame companion/pet atlas (falls back to frame 0 in `base` until loaded) |
| `extra/` (Subpackage) | On-demand view open | Large full-screen feature backgrounds (JPG q=80–82) |
| `story/` (Subpackage) | Opening cutscene | 16:9 story panels (`1024x576` JPG q=82) |

### Auditing First-Package Bloat
Map every `.meta` file (`uuid` + `subMetas.*.uuid`) back to its human-readable source path, then walk the built output excluding `subpackages/` to rank the top 30 largest files. Fix any accidental large texture in `resources/` before uploading.

---

## 5. Web Gemini Export Workflow (Bypassing CSP)

When generating sheets in the Gemini web app (where CSP blocks direct `fetch()` to `localhost`):
1. Start the local relay:
   ```bash
   python scripts/img_receiver.py --out art_raw --port 8765
   ```
2. Open `http://127.0.0.1:8765` from the Gemini page via user gesture (`window.open`) and `postMessage({ name, data: dataUrl }, '*')`.
3. If cross-origin canvas taint blocks `toDataURL`, click Gemini's native "Download full size image" button and resize the newest downloaded file to a consistent working width (e.g. `1024px`) while archiving the untouched original.
