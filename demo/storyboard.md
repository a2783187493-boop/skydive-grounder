# Demo storyboard — `skydive-grounder` in 25 seconds

`demo/demo.gif` is the first visual a visitor sees in the README. It has one job: in
under half a minute, show a 2B open-weight model beating the small open baselines on
ScreenSpot-Pro, land the exact numbers, and make the recipe look simple enough to try.

The loop is cut as a four-chapter short film — **title → leaderboard → recipe → results**
— with one persistent header, one progress bar, and clean fades through the backdrop at
chapter breaks. Everything is generated from code; there are no stock images, screen
recordings, or external assets.

## Deliverables at a glance

| Asset | Spec |
|---|---|
| `demo/demo.gif` | 960×540 · 80 ms frame step (12.5 fps) · 313 frames rendered, **312 encoded** (`311 × 80 ms + 1 × 160 ms`) · **25.04 s** · infinite loop (`loop=0`) · shared 256-colour palette · **2.19 MiB / 2.30 MB** (budget ≤ 8 MB) |
| `demo/cover.png` | 1280×720 · static frame of Scene 1 at `t = 2.90 s` · 2× supersampled · 229,019 bytes (~224 KiB) |
| `demo/make_demo_gif.py` | Deterministic generator, Pillow only (tested with Pillow 11.3 on `/usr/bin/python3`) |
| `demo/storyboard.md` | This document |

## Creative direction

**“A 2B model, shown like it belongs in the room.”**

- **Dark blueprint stage.** `#0b1220` base, soft navy and green glows, a faint 28 px dot
  grid, and a low-contrast grounding/target motif (concentric rings, crop brackets,
  crosshair ticks). White type, blue `#60a5fa` for model/measurement accents, green
  `#34d399` for “ours” and accepted decisions.
- **Editorial typography.** SF Pro (variable `SFNS.ttf`) at weights 500–800; oversized
  hero numbers (`67.68%`, `61.23%`), compact tracked eyebrows, and Menlo for formulas and
  the repository URL. Everything is left- or centre-aligned to a 60 px content margin
  inside a 44 px header frame.
- **One bright object.** Scenes 1, 2 and 4 live on the dark stage. Scene 3 drops in a
  light-mode mock app screenshot, so the zoom crop and click points read instantly against
  the dark UI.
- **A film, not a slide deck.** Shared chrome (logo tile, `skydive-grounder` wordmark,
  scene marker `01 / 04 · TITLE`, hairline, full-bleed bottom progress bar) runs across
  all four scenes. The progress bar tracks the 25.04 s loop and shifts from blue to green.
- **No colour-only meaning.** Bars carry names and values; steps carry numbers, labels and
  check marks; the recipe uses position, text and shape as well as colour.

### Design tokens

| Token | Value | Use |
|---|---|---|
| Backdrop | `#0b1220` + glows + dot grid | All scenes; shared across transitions |
| Text / soft / muted | `#f1f6fc` / `#cfdcee` / `#92a5c0` | Headlines, secondary copy, labels |
| Accent — model / pass | `#60a5fa` (light `#93c5fd`) | Pass-1, zoom, formula highlights, CTA arrow |
| Accent — ours / accept | `#34d399` (light `#6ee7b7`, pale `#a7f3d0`) | Ours highlight, “✓ use zoom”, final click, Solfan |
| Panels / borders | `#0f1b30`–`#12213a` · borders ~`#1e3350` | Step cards, instruction bar, CTA card |
| Type | SF Pro (`SFNS.ttf`, variable axes) · Menlo | Display/body · code and formulas |
| Mock UI | `#2563eb` Save button, `#f6f8fc` page | One light-mode screenshot in Scene 3 |

Fonts are macOS system fonts; the generator falls back to Arial/Helvetica-style faces if
they are missing, but exact reproduction assumes macOS.

## Timeline at a glance

| # | Scene | Window (global) | Duration | Job | Signature motion |
|---|---|---|---:|---|---|
| 1 | Title card | 0.00 – 4.00 s | 4.00 s | Land the headline result | Number count-up, staggered slides, recipe chips, live target |
| 2 | Leaderboard | 4.00 – 12.00 s | 8.00 s | Show where 2B lands vs. five board rows | Bars grow one by one; ours highlighted and pulsing |
| 3 | Recipe | 12.00 – 21.04 s | 9.04 s | Explain two looks + two decision rules | Typewriter prompt → pass-1 → 0.40× crop → FLIP zoom → pass-2 → green click |
| 4 | Closing card | 21.04 – 25.04 s | 4.00 s | Solfan 0.8B + repository CTA | Second count-up, CTA card slide-in, fade to clean backdrop |

**Transitions.** Boundaries sit on the 80 ms frame grid at **4.00, 12.00 and 21.04 s**.
Each boundary is a 0.32 s fade through the clean backdrop: the outgoing scene fades to
background over 0.16 s, one clean backdrop frame marks the cut, and the incoming scene
fades in over 0.16 s. The header, hairline and progress bar stay continuous. This avoids
double-exposed text and grey mid-blends of the bright screenshot.

**Loop seam.** Scene 4 fades its body, scene label and progress fill out between local
3.48 s and 3.88 s, leaving the clean backdrop + wordmark. Scene 1 starts from that exact
backdrop, so the last and first frames meet without a visible jump. (Pillow merges the
two identical clean frames, hence 312 encoded frames for 313 rendered frames.)

---

## Scene 1 — Title card (0.00 – 4.00 s)

**On-screen copy**

- Eyebrow pill: `OPEN RECIPE · APACHE-2.0 BASE`
- Headline (two lines, same sentence): `2B GUI grounder ·` then `67.68% ScreenSpot-Pro`
  - `67.68%` counts up from `0.00%` in a fixed-width, right-aligned slot so `ScreenSpot-Pro`
    never shifts. The final lockup reads exactly **`2B GUI grounder · 67.68% ScreenSpot-Pro`**.
- Subtitle: **`full 1,581 · ScreenSpot-v2 full 1,272 → 93.95% · open recipe (Apache-2.0 base)`**
  — `full 1,581` is white, `→ 93.95%` is green, the rest is muted.
- Supporting strip (extra context, all from the recipe): `01 pass-1 point` ·
  `02 0.40× zoom` · `03 winner-stays` · `04 refusal-retry`

**Beats**

| Local time | What moves |
|---|---|
| 0.05 – 0.90 s | Target motif fades in; dashed orbit rotates slowly; crop brackets slide inward (`84 → 62` half-size) |
| 0.05 – 0.48 s | Eyebrow pill fades and slides up 10 px |
| 0.12 – 0.58 s | Line 1 (`2B GUI grounder ·`) slides up 16 px and fades in |
| 0.32 – 1.12 s | `67.68%` counts up with cubic ease-out; soft blue glow sits behind it |
| 0.42 – 0.90 s | `ScreenSpot-Pro` fades/slides into place beside the number |
| 0.74 – 1.20 s | Subtitle fades and slides up 10 px |
| 1.02 – 1.71 s | Four recipe chips enter in sequence (stagger 0.11 s, each 0.36 s) |
| 1.71 – 3.84 s | Hold; green target point breathes on a 2.2 s cycle; progress bar advances |
| 3.84 – 4.00 s | Scene fades to clean backdrop at the chapter break |

The target motif sits top-right (centre ≈ 834, 198 logical px), clear of the headline:
rings at 132/92/46 px, a dashed orbit at 144 px with one green satellite, a crop-bracket
frame around the centre point, and small plus marks. On the cover it balances the
left-aligned type without competing with it.

**Cover.** `demo/cover.png` is this scene rendered at `t = 2.90 s` (all elements at rest,
chips in, count complete) at 1280×720, using the same logical layout and 2× supersampling.

---

## Scene 2 — ScreenSpot-Pro leaderboard (4.00 – 12.00 s)

**On-screen copy**

- Eyebrow: `SCENESPOT-PRO · FULL 1,581`
- Title: `Where a 2B recipe lands`
- Right meta: `selected rows · accuracy (%)`
- Footnote: **`official leaderboard snapshot 2026-12-21 · self-reported`**
- Bars (displayed top-to-bottom, highest first):

| Display row | Label (line 1 / line 2 or badge) | Value | Bar growth window (local) | Style |
|---:|---|---:|---|---|
| 1 | `GAMA-27B-LoRA` / `single` | **71.73** | 5.25 – 6.15 s | Steel-blue vertical gradient |
| 2 | `HuzzleWorld-2B` / `Zoom (closed)` | **70.84** | 4.25 – 5.15 s | Steel-blue vertical gradient |
| 3 | `★ ours` badge + `UI-Venus-1.5-2B + recipe` | **67.68** | 2.85 – 4.03 s (1.18 s) | **Blue → green gradient**, glow, highlight plate, green value |
| 4 | `HuzzleWorld-1B` / `Zoom (closed)` | **63.50** | 1.85 – 2.75 s | Steel-blue vertical gradient |
| 5 | `MAI-UI-2B` / `Zoom` | **62.81** | 0.85 – 1.75 s | Steel-blue vertical gradient |

Rows are sorted like a leaderboard (best on top), while the bars **grow in the brief's
listed order from the bottom up** — MAI-UI-2B → HuzzleWorld-1B → **ours** → HuzzleWorld-2B
→ GAMA-27B-LoRA — so ours lands mid-climb and the two larger systems fill in above it.

**Chart geometry**

- Horizontal bars start at **0%** (no truncated axis), linear to 80%; ticks at 0, 20, 40,
  60, 80. Bar origin `x = 352`, `x = 852` at 80% → 6.25 px per point.
- Row centres `y = 192, 248, 304, 360, 416`; row pitch 56 px; guard rail of 0–80% keeps
  every value label inside the 900 px right margin.
- Value labels ride the bar end and count up as the bar grows (`f"{value * progress:.2f}"`
  + small `%`); the final frame shows the exact two-decimal figures above.
- The “ours” plate spans `x = 48…898`, 54 px tall, green tint with a breathing border
  after 4.05 s. A small bright bead rides the leading edge during growth and disappears
  at rest.

**Beats**

| Local time | What happens |
|---|---|
| 0.04 – 0.48 s | Eyebrow, title and right meta fade/slide up |
| 0.14 – 0.66 s | Gridlines, zero-baseline and tick labels fade in |
| 0.55 – 1.02 s | Footnote fades in and stays for the rest of the scene |
| 0.43 – 0.75 s | Row 5 label (`MAI-UI-2B / Zoom`) enters 0.42 s before its bar |
| 0.85 – 1.75 s | MAI-UI-2B bar grows, value counts to **62.81** |
| 1.43 – 1.75 s | HuzzleWorld-1B label enters; bar grows 1.85 – 2.75 s → **63.50** |
| 2.52 – 3.02 s | “Ours” highlight plate fades in; `★ ours` badge + name enter |
| 2.85 – 4.03 s | **Ours** bar grows on a blue→green ramp, value counts to **67.68** |
| 3.83 – 4.15 s | HuzzleWorld-2B label enters; bar grows 4.25 – 5.15 s → **70.84** |
| 4.83 – 5.15 s | GAMA-27B-LoRA label enters; bar grows 5.25 – 6.15 s → **71.73** |
| 6.15 – 7.84 s | Full chart holds; ours plate border pulses on a 1.6 s cycle |
| 7.84 – 8.00 s | Fade to clean backdrop |

---

## Scene 3 — How the recipe works (12.00 – 21.04 s)

**On-screen copy**

- Eyebrow: `THE RECIPE · SKYDIVE-GROUNDER` · Title: `Two looks, one click.`
- Top-right meta: `UI-Venus-1.5-2B · official prompt · greedy`
- Instruction bar: tag `INSTRUCTION` + typed prompt **`Click the Save button`**
- Step rail (right):

| # | Title | Detail shown |
|---:|---|---|
| 1 | `Pass-1 · full image` | `point xy1 + mean token logprob lp1` |
| 2 | `Zoom crop · 0.40×` | `0.40×W × 0.40×H centered at xy1 → upscale (W, H)` |
| 3 | `Pass-2 · winner-stays` | **`lp2 − lp1 > −0.10 ? use zoom : keep pass-1`** + `✓ use zoom` outcome pill |
| 4 | `Final click · refusal-retry` | **`+ refusal-retry if [-1,-1]`** |

- Bottom decision strip (left label / main text / right note):

| Step | Label | Main text | Right note |
|---:|---|---|---|
| 1 | `STEP 1 · PASS-1` | `Full image → point xy1 + mean token logprob lp1` | `greedy · 0–1000 coords` |
| 2 | `STEP 2 · ZOOM` | `0.40×W × 0.40×H crop centered at xy1 → upscale to (W, H)` | `LANCZOS upscale · same prompt` |
| 3 | `STEP 3 · DECIDE` | `lp2 − lp1 > −0.10 ? use zoom : keep pass-1` | `✓ use zoom` pill |
| 4 | `STEP 4 · CLICK` | `+ refusal-retry if [-1,-1]` | `infeasible answer → re-ask with force prompt` |

- Screenshot annotations: `pass-1` (blue hollow ring) → `pass-2` (blue hollow ring) →
  `✓ click` (filled green disc with dark check mark); status, zoom and crop chips:
  `full image`, `0.40× crop`, `zoomed crop · 0.40×`.

### Mock screenshot

A light-mode “Acme Docs” editor, drawn from scratch at **4× resolution** (444×260 logical,
1776×1040 px) so the magnified crop stays crisp:

- **Window:** title bar with traffic lights and `Q4 Launch Brief — Acme Docs`; toolbar
  with app icon, `Acme Docs`, `File / Edit / View`, green-dot `All changes saved`, `Share`.
- **Sidebar:** `WORKSPACE`; selected `Q4 Launch Brief`; `Design review`, `Pricing notes`,
  `Launch checklist`; a divider and `SHARED`; the lower area is left clear for the
  `full image` status pill.
- **Page:** `PRODUCT · Q4 PLANNING`; `Q4 Launch Brief`; `Draft · edited 2 min ago`;
  left column `Launch goals` with three short lines plus `Owner / Ava Chen · Product`;
  right column `Launch checklist` — `Beta sign-off` (Done), `Docs reviewed` (Done),
  `Rollout email` (Draft) — then inline `Discard` and blue `Save` buttons, and a page
  footer `Draft · saved locally` with a green dot.
- **One Save button only.** The crop and both predictions are laid out around it.

**Geometry (screenshot-local logical px):**

- Viewport: `x = 60, y = 182, w = 444, h = 260`; rounded 14 px; subtle blue-grey border.
- `pass-1 = (348, 208)` — the gap between `Discard` (ends 336) and `Save` (starts 360).
- `Save` button: `x = 360…416, y = 196…220`; icon + label group inside; icon centre
  `pass-2 = (374.2, 208)`. Landing on the icon still clicks the button and leaves the word
  **Save** readable in the zoom.
- Crop: `0.40 × 444 = 177.6` wide, `0.40 × 260 = 104` high → `(259.2, 156)` to
  `(436.8, 260)`. It is **exactly centred on pass-1** (`(259.2 + 88.8, 156 + 52) = (348, 208)`)
  and stays inside the viewport, so the illustration shows the centred crop cleanly
  (the real recipe clamps the box when a point sits near an edge; this mock avoids a
  clamped case on purpose).
- Uploaded to the viewport, the crop is magnified back to 444×260 — 2.5× linear
  (1 / 0.40), 6.25× area. In the zoomed view, `pass-1` lands at `(222, 130)` and `pass-2`
  at `(287.5, 130)`, 65.5 px apart; the Save button spans `x = 252…392, y = 100…160`.

### Beats

| Local time | Phase | What moves |
|---|---|---|
| 0.03 – 0.58 s | Setup | Title, instruction bar, viewport, step rail and decision strip fade/slide in |
| 0.30 – 1.06 s | Prompt | `Click the Save button` types on at 0.038 s/char with a blinking blue caret until step 2 |
| 0.84 – 1.22 s | Scan | A faint blue sweep crosses the screenshot once |
| 0.95 s | **①** | Row 1 activates (badge turns blue, pulse ring, left accent bar); strip switches to step 1 |
| 1.10 – 1.68 s | **①** | `pass-1` pops in at `(348, 208)` with a back-ease; blue pulse rings loop; `pass-1` chip appears above with a connector |
| 2.10 s | **②** | Row 2 activates; row 1 gets a done tick; strip switches to step 2 |
| 2.10 – 2.74 s | **②** | Crop rectangle grows symmetrically from pass-1 to 177.6×104; outside dims to 44%; corner brackets snap in over 2.46–2.82 s; `0.40× crop` tag fades in above and connects to the box |
| 3.06 – 4.18 s | **②** | **FLIP zoom:** the crop rect interpolates to the full viewport (ease-in-out) while the 4× crop source is resized into the moving rect every frame. Outside stays dimmed and disappears as the rect fills. pass-1 rides the exact mapping (`lerp` from `(348, 208)` to `(222, 130)`). Crop border/brackets/tag fade out; `full image` pill gives way to `zoomed crop · 0.40×` |
| 4.40 s | **③** | Row 3 activates; formula chip reveals; strip switches to step 3 |
| 4.62 – 5.06 s | **③** | `pass-2` pops in on the Save icon with pulse rings and chip |
| 5.22 – 5.56 s | **③** | `✓ use zoom` pill appears on row 3 and in the strip |
| 6.15 s | **④** | Row 4 activates; strip switches to step 4; `+ refusal-retry if [-1,-1]` reveals in row 4 |
| 6.15 – 6.62 s | **④** | pass-2 marker morphs: blue ring + dot → filled green disc + dark vector check; green pulse rings; chip swaps sequentially `pass-2` → `✓ click` |
| 6.62 – 8.88 s | Hold | Final zoomed frame holds; pass-1 ring and final green check pulse gently |
| 8.88 – 9.04 s | Out | Fade to clean backdrop |

**Rail states.** Upcoming rows are dimmed with a hollow badge; the active row gets a
tinted plate, accent border, 3 px left bar, filled accent badge with dark numeral and a
0.60 s pulse ring; done rows settle into a soft accent border, outline badge with accent
numeral, and a check mark (steps 1–2) or the `✓ use zoom` pill (step 3). Badge states snap
crisply while containers/text cross-fade 0.20 s, so no low-contrast in-between colour ever
appears on the tiny numerals.

**Strip updates.** Each strip change is a crisp swap with a 0.18 s slide/fade-in; old text
is never overlaid on new text. All formulas stay readable during the final hold.

**What is illustrative vs. literal.** The prompt, screenshot, click coordinates, crop
centring and zoom are illustrative; the 0.40× crop, upscale to `(W, H)`, `lp2 − lp1 > −0.10`
rule and `[-1,-1]` refusal-retry are the actual recipe. No logprob values are invented —
the win is shown symbolically as `✓ use zoom`. The force-prompt line is summarised as
`re-ask with force prompt`.

---

## Scene 4 — Closing card (21.04 – 25.04 s)

**On-screen copy**

- Eyebrow pill: `ALSO IN THE REPO · SECOND RECIPE`
- Headline (two lines): `Solfan 0.8B + sys prompt` then `→ 61.23% SS-Pro`
  — the full sentence reads **`Solfan 0.8B + sys prompt → 61.23% SS-Pro`**.
- Secondary line: `full 1,581 · single 53.45% → gated 61.23%`
- CTA card: `★` badge + **`code · prompts · results → github.com/a2783187493-boop/skydive-grounder`**
  + diagonal-arrow button; URL is Menlo 16 px with an underline that grows left-to-right.

**Beats**

| Local time | What moves |
|---|---|
| 0.04 – 0.36 s | Content fades in from the clean backdrop |
| 0.06 – 0.44 s | Eyebrow pill fades/slides up 10 px |
| 0.14 – 0.56 s | `Solfan 0.8B + sys prompt` slides up 14 px and fades in |
| 0.36 – 1.12 s | `61.23%` counts up in a fixed slot (right-aligned); blue arrow and `SS-Pro` settle beside it |
| 0.92 – 1.34 s | Secondary `full 1,581 · single 53.45% → gated 61.23%` line fades in |
| 1.06 – 1.50 s | CTA card slides up 14 px and fades in |
| 1.32 – 1.80 s | URL underline draws in under the repository link |
| 1.50 – 3.48 s | Hold; faint halo rings, green orbit dashes and CTA border breathe (1.7 s cycle) |
| 3.48 – 3.88 s | Body, scene label and progress fill fade out to clean backdrop for the loop |

The backdrop motif changes colour temperature here: a green halo sits behind `61.23%`,
with blue and green orbit dashes around it and small plus marks at the four corners —
a quieter bookend to Scene 1's target.

---

## Loop, export and palette

- **Supersampling.** Scenes render at 2× device scale (1920×1080 for the GIF, 2560×1440
  for the cover) and are downsampled with LANCZOS. The mock screenshot is painted at 4×
  logical scale (1776×1040) so the animated crop resize stays sharp.
- **One shared palette.** A 55-frame contact sheet across all scenes is quantised with
  Pillow's `MEDIANCUT` to **213 adaptive colours**. **43 colours are pinned** in the
  palette: brand blues/greens, text/muted greys, panel/border tones, light-mode mock UI
  colours (Save blue, traffic lights, checklist green, page whites), and ramp steps for
  the “ours” blue→green bar and the steel-blue bars. Pinning stops the quantiser from
  washing out `#60a5fa` / `#34d399` or turning the Save button grey.
- **Quantise & save.** Each frame is mapped to the shared palette with
  `dither=NONE` (clean flat areas, no shimmering noise), then saved with
  `save_all=True, duration=80, loop=0, optimize=True, disposal=1`. Pillow delta-crops
  frames and marks unchanged pixels transparent; identical trailing clean frames merge
  into one 160 ms frame.
- **Budget.** Result: **2,300,238 bytes = 2.19 MiB** (2.30 MB decimal), well under the
  8 MB ceiling. Frame step is 80 ms (within the 70–120 ms brief), total 25.04 s (within
  22–30 s).

### Rebuild

```bash
# from the repository root
/usr/bin/python3 demo/make_demo_gif.py

# optional: dump key frames as PNGs to inspect, or rebuild only the cover
/usr/bin/python3 demo/make_demo_gif.py --preview-dir /tmp/skydive_demo_preview
/usr/bin/python3 demo/make_demo_gif.py --skip-gif
```

Options: `--preview-dir DIR`, `--skip-gif`, `--colors N` (default 256). Default run writes
only `demo/demo.gif` and `demo/cover.png`; full rebuild takes about 22 s on an M1 Max.
Rendering is deterministic.

### Verification (Pillow re-open + `ls -l`)

```text
Image.open('demo/demo.gif'):
  960x540, 312 encoded frames (313 rendered, final clean frame merged)
  loop = 0 (infinite), duration = 311 x 80 ms + 1 x 160 ms = 25.04 s
  size = 2,300,238 bytes (2.19 MiB)

ls -l demo/:
  -rw-r--r--  1 ...  229019  cover.png
  -rw-r--r--  1 ... 2300238  demo.gif
  -rw-r--r--  1 ...   72334  make_demo_gif.py
  -rw-r--r--  1 ...  storyboard.md
```

(Exact byte sizes can drift by a few bytes across Pillow/zlib versions; frame count,
durations and pixel dimensions are stable.)

---

## Fact-check: every on-screen number and claim

All figures come from the repository fact sheet; no new metrics were invented.

| On screen | Where it comes from |
|---|---|
| `67.68%` · ScreenSpot-Pro full `1,581` | UI-Venus-1.5-2B + skydive recipe, full split, self-evaluated |
| `93.95%` · ScreenSpot-v2 full `1,272` | Same model + recipe; SSv2 uses single pass + refusal-retry only (no zoom) |
| `Apache-2.0 base` / `open recipe` | UI-Venus-1.5-2B by inclusionAI is Apache-2.0 |
| `MAI-UI-2B (Zoom)` — `62.81` | Official leaderboard snapshot 2026-12-21 (best open ≤ 3B official row before ours) |
| `HuzzleWorld-1B Zoom (closed)` — `63.50` | Same snapshot |
| `UI-Venus-1.5-2B + recipe` — `67.68` | Our self-reported row |
| `HuzzleWorld-2B Zoom (closed)` — `70.84` | Same snapshot |
| `GAMA-27B-LoRA (single)` — `71.73` | Same snapshot |
| `official leaderboard snapshot 2026-12-21 · self-reported` | Footnote required by the fact sheet; S2 shows five selected rows, not the full board |
| `0.40×` crop, `(W, H)` LANCZOS upscale, `lp2 − lp1 > −0.10`, `[-1,-1]` refusal-retry | Recipe definition (facts) |
| `Solfan 0.8B + sys prompt → 61.23% SS-Pro` | Solfan v1 (Holo-3.1-0.8B-v1 + Holo deploy sys prompt, gated zoom), SS-Pro full 1,581 |
| `single 53.45% → gated 61.23%` | Solfan v1 ablation on SS-Pro full 1,581 |
| `github.com/a2783187493-boop/skydive-grounder` | Repository URL (facts) |

**Caveats deliberately kept visible or reflected in the design:**

- Scene 2's footnote says **self-reported** and dates the snapshot. The right meta says
  **selected rows** so the five-bar chart is not mistaken for the full leaderboard (the
  snapshot also contains higher rows such as DVB-Fovea v2 at 80.52 and GAMA-27B-LoRA
  Zoom50 at 78.05).
- The chart starts at 0% — bar lengths are proportional to accuracy, not truncated.
- Thresholds (`−0.10`, refusal-retry) were chosen on the same full splits (in-sample);
  zoom costs two forward passes. Those details live in the README's limitations; the GIF
  keeps the on-screen claims literal and leaves the nuance to the footnote.
- The `2.5×` linear zoom and `6.25×` area figures appear in this storyboard only as
  geometry explanations; they are not new benchmark claims and are not shown as metrics
  in the GIF.

---

## File map

| File | Role |
|---|---|
| `demo/demo.gif` | 960×540 looping explainer (25.04 s, 2.19 MiB) |
| `demo/cover.png` | 1280×720 static cover from Scene 1 at `t = 2.90 s` |
| `demo/make_demo_gif.py` | Deterministic Pillow generator for both assets |
| `demo/storyboard.md` | Timing, copy, design rationale and fact-check |