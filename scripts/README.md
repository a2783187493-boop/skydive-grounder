# scripts/ — reproduce the skydive-grounder recipe

Everything here is **inference-time only** — no training, no fine-tuning, no redistributed
weights. The recipe for the 2B model is three cheap pieces on top of a single vLLM server:

1. **pass-1** — full image, official UI-Venus prompt, greedy, 0–1000 coordinates → point `xy1`
   and `lp1` = mean token log-probability of the answer.
2. **pass-2 (zoom)** — crop centred on `xy1` of size `0.40·W × 0.40·H` (clamped), upscale back to
   `(W, H)` with LANCZOS, same prompt → `xy2` (mapped local → global) and `lp2`.
   **Winner-stays:** accept the zoom point iff `lp2 − lp1 > −0.10`.
3. **refusal retry** — if pass-1 returns `[-1,-1]` (or no valid point), re-ask with the *force*
   prompt (`prompts.PROMPT_FORCE`).

ScreenSpot-v2 uses step 1 + step 3 only (no zoom). The full-screen numbers are in the
[root README](../README.md) and in [`../results/`](../results/).

## Base models and licenses

| Recipe | Base model | Params | License | Prompt |
|---|---|---:|---|---|
| Main recipe (2B) | [`inclusionAI/UI-Venus-1.5-2B`](https://huggingface.co/inclusionAI/UI-Venus-1.5-2B) | 2B | Apache-2.0 | official UI-Venus grounding prompt, `prompts.UIVENUS_PROMPT` |
| Companion (0.8B, gated zoom) | [`Solfanbtc/Holo-3.1-0.8B-v1`](https://huggingface.co/Solfanbtc/Holo-3.1-0.8B-v1) | 0.8B | Apache-2.0 | Holo deploy prompt, `prompts.SOLFAN_SYSTEM_PROMPT` + `prompts.SOLFAN_USER_TEMPLATE` |

Weights are **not** redistributed here. Our scripts are MIT (see [../LICENSE](../LICENSE));
the prompts are reproduced verbatim from the upstream/official eval code for reproducibility.

## Requirements

- Python 3.9+.
- `pillow` for the inference scripts (`eval_zoom_recipe.py`, `refusal_retry.py`, `run_recipe.py`).
- `analyze_zoom_full.py` and `analyze_combo.py` are pure Python stdlib (no GPU, no network).
- A vLLM server (or any OpenAI-compatible `/v1/chat/completions` endpoint that honours greedy
  decoding and returns token **logprobs**).
- A local vLLM server needs no API key. `--api-key` (default `$OPENAI_API_KEY`) is only for
  hosted endpoints.

```bash
pip install pillow
pip install vllm   # server side, CUDA GPU
```

## Start the vLLM server

```bash
vllm serve inclusionAI/UI-Venus-1.5-2B --served-model-name ui-venus --port 8000 --max-model-len 8192
curl -s http://127.0.0.1:8000/v1/models
```

All scripts default to `--base-url http://127.0.0.1:8000/v1` and `--model ui-venus`, matching
`--served-model-name ui-venus` above. `--base-url` also accepts a full `.../chat/completions` URL.
For the 0.8B companion serve `Solfanbtc/Holo-3.1-0.8B-v1` with `--served-model-name solfan`
(see [Reproduce the main table](#reproduce-the-main-table), step 3).

## Data layout

Relative defaults (run from the repository root; `runs/` is created automatically):

```
data/sspro/annotations/*.json      # list of {"img_filename", "instruction", "bbox": [x1,y1,x2,y2],
                                   #          "ui_type", "group", "platform", "application", ...}
data/sspro/images/                 # screenshots referenced by img_filename
data/ssv2/screenspot_full_v2.json  # list of {"img_filename", "instruction", "bbox": [x,y,w,h],
                                   #          "split": desktop|mobile|web, "data_source", "data_type", ...}
data/ssv2/images/screenspotv2_image/
```

Any other dataset can use the generic JSON template (`--dataset json --data FILE`):

```json
[
  {"image": "shots/login.png", "instruction": "Click the Sign in button", "bbox": [120, 480, 260, 520]},
  {"image": "shots/settings.png", "instruction": "Open the Display tab", "bbox": [40, 90, 180, 130]}
]
```

- `bbox` is `[x1, y1, x2, y2]` in pixels on the original image; add `--bbox-xywh` if your boxes are
  `[x, y, w, h]`.
- `image` paths are resolved relative to the JSON file (or as given if absolute / cwd-relative).
- Optional per-item fields: `id`, `ui_type`, `group`, `platform`, `split`, `data_source`.

## Scripts at a glance

| Script | Purpose | Needs vLLM server |
|---|---|---|
| `prompts.py` | Verbatim prompt constants: `UIVENUS_PROMPT`, `PROMPT_NOINF`, `PROMPT_FORCE`, `SOLFAN_SYSTEM_PROMPT`, `SOLFAN_USER_TEMPLATE` | no |
| `eval_zoom_recipe.py` | Two-pass eval (pass-1 + zoom pass-2); saves per-item points, logprobs and hit labels for offline replay | yes |
| `refusal_retry.py` | Re-asks refused `[-1,-1]` items with the `noinf` and `force` prompts; scores retried points | yes |
| `run_recipe.py` | Single-image end-to-end CLI (and Python API): pass-1 → zoom (winner-stays) → refusal retry | yes |
| `analyze_zoom_full.py` | Offline full-set analysis: delta grid + McNemar, lp1 calibration, quantile gating, breakdowns, optional pilot remainder | no |
| `analyze_combo.py` | Offline deployment combo: winner-stays + refusal retry grid and best row; SSv2 single + retry section | no |

---

### `prompts.py`

Pure constants; no side effects. Import from the other scripts or directly:

```python
from prompts import (UIVENUS_PROMPT, PROMPT_NOINF, PROMPT_FORCE,
                     SOLFAN_SYSTEM_PROMPT, SOLFAN_USER_TEMPLATE, PROMPTS)

UIVENUS_PROMPT.format("Click the Save button")   # pass the instruction with a trailing "." stripped
PROMPTS["force"].format("Click the Save button") # refusal-retry variant used by the recipe
```

- `UIVENUS_PROMPT` — official UI-Venus grounding prompt (also used verbatim for zoom pass-2).
- `PROMPT_NOINF` — same prompt without the `[-1,-1]` escape hatch (ablation variant).
- `PROMPT_FORCE` — same + `"The target is visible in the image."` (the variant used by the recipe).
- `SOLFAN_SYSTEM_PROMPT` / `SOLFAN_USER_TEMPLATE` — Holo/Solfan deploy prompt. The model returns
  a JSON object `{"x": int, "y": int}` in 0–1000, not `[x,y]`.

### `eval_zoom_recipe.py`

Runs pass-1 and pass-2 for every item and saves everything needed to replay thresholds offline:
`xy1, lp1, n_lp1, ok1, raw1, zoomed, crop, xy2_local, xy2_global, lp2, ok2, raw2` plus metadata
(`bbox`, `bbox_xywh`, `img_wh`, `zoom_ratio`, `ui_type`, `group`, `platform`, `split`,
`data_source`). Pass-2 is run for every valid pass-1 point (unconditional), even if you later
choose a gate or winner-stays rule offline.

```bash
# ScreenSpot-Pro full (1,581), zoom 0.40
python3 scripts/eval_zoom_recipe.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --dataset sspro --zoom-ratio 0.40 --out runs/uivenus_sspro_zoom.json

# ScreenSpot-v2 full (1,272): pass-1 only (single pass; the recipe does not zoom SSv2)
python3 scripts/eval_zoom_recipe.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --dataset ssv2full --no-zoom --out runs/uivenus_ssv2_zoom.json

# ScreenSpot-v2 per split: --dataset ssv2desktop | ssv2mobile | ssv2web
# Generic JSON dataset + quick smoke test
python3 scripts/eval_zoom_recipe.py --dataset json --data my_items.json --limit 50 --out runs/smoke.json
```

Key flags: `--base-url`, `--model`, `--dataset` (`sspro`, `ssv2desktop`, `ssv2mobile`, `ssv2web`,
`ssv2full`, `json`), `--zoom-ratio` (default `0.4`), `--no-zoom`, `--out`, `--limit`
(`0` = all; `sspro` samples with `--seed`, other datasets take the first N), `--annotations`,
`--images`, `--ssv2-data`, `--ssv2-images`, `--data`, `--bbox-xywh`, `--max-tokens`, `--timeout`,
`--api-key`. The summary line (`EVAL_SUMMARY {...}`) reports `acc_single` (pass-1 accuracy),
`acc_pass2_only` (zoom accuracy over zoomed items) and `zoomed_frac`.

### `refusal_retry.py`

Scans eval JSON(s) for refused items and re-asks them on the full image with each variant from
`prompts.PROMPTS` (`noinf`, `force`). An item counts as refused when the saved answer has negative
coordinates / `[-1,-1]`, or is unparseable when a point field is present. `force` is the variant
used by the headline recipe (it recovers 7/18 refused ScreenSpot-Pro items and 7/8 refused
ScreenSpot-v2 items; `noinf` is kept for ablation).

```bash
# ScreenSpot-Pro refused items
python3 scripts/refusal_retry.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --zoom-json runs/uivenus_sspro_zoom.json --out runs/uivenus_sspro_refusal_retry.json

# ScreenSpot-v2 refused items (pass-1-only eval JSON; records carry bbox_xywh=true)
python3 scripts/refusal_retry.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --zoom-json runs/uivenus_ssv2_zoom.json --ssv2-json "" --out runs/uivenus_ssv2_refusal_retry.json
```

- `--zoom-json` (alias `--sspro-json`, default `runs/uivenus_sspro_zoom.json`) and `--ssv2-json`
  (default `runs/uivenus_ssv2_zoom.json`) are both scanned if present; pass `''` to disable one.
  Dataset (`sspro` / `ssv2`) is inferred from the file's `summary.dataset` (or per record from
  `bbox_xywh` for legacy files without a summary), so any `eval_zoom_recipe.py` output works
  under `--zoom-json`. Legacy single-pass records with `raw`/`pred_raw` and `xy`/`pred` fields,
  or a plain list of records, are also accepted.
- `--variants noinf,force` controls which prompts are tried; `--sspro-images` / `--ssv2-images`
  point at the screenshots (with `--dataset json`, pass the directory holding your images as
  `--sspro-images` if they are not under `data/sspro/images`).
- Output: `{"items": [{"ds", "fn", "instruction", "bbox", "bbox_xywh", "ui_type", "group", "wh",
  "noinf": {"xy", "ok", "lp", "raw", "dt"}, "force": {...}}, ...]}`.

### `analyze_zoom_full.py`

Offline replay over an `eval_zoom_recipe.py` JSON. Reports single / pass2-only / winner-stays
accuracy over a `delta` grid with rescue/harm counts and exact two-sided McNemar p-values, plus
`lp1` error-calibration (AUC of `−lp1`), quantile-gated zoom, delta buckets, and breakdowns by
platform / ui_type / group / split / data_source. Writes a summary JSON and a markdown report.

```bash
python3 scripts/analyze_zoom_full.py --sspro runs/uivenus_sspro_zoom.json \
    --out runs/uivenus_zoom_full_summary.json --md runs/uivenus_zoom_full_report.md
# optionally also --ssv2 runs/uivenus_ssv2_zoom.json (or a full zoom run) for the SSv2 analysis
```

`--pilot-sspro PILOT.json` adds a clean-remainder check: items that appear in the pilot JSON are
excluded and the delta grid is replayed on the rest (useful to see how in-sample the `delta`
threshold is).

### `analyze_combo.py`

Deployment-candidate combo: replays winner-stays (`accept pass-2 iff lp2 − lp1 > dt`) together
with refusal force-retry over the SS-Pro grid and prints the best row, then adds the ScreenSpot-v2
single + refusal-retry line. Positional inputs are auto-classified by JSON content (`"results"` =
eval file, `"items"` = refusal-retry file):

```bash
# ScreenSpot-Pro only (same call as the root README)
python3 scripts/analyze_combo.py runs/uivenus_sspro_zoom.json runs/uivenus_sspro_refusal_retry.json

# Both benchmarks
python3 scripts/analyze_combo.py \
    runs/uivenus_sspro_zoom.json runs/uivenus_sspro_refusal_retry.json \
    runs/uivenus_ssv2_zoom.json runs/uivenus_ssv2_refusal_retry.json \
    --out runs/uivenus_combo_report.md
```

With no arguments it picks up existing default files:
`runs/uivenus_sspro_zoom.json`, `runs/uivenus_refusal_retry.json`,
`runs/uivenus_sspro_refusal_retry.json`, `runs/uivenus_ssv2_zoom.json`,
`runs/uivenus_ssv2_refusal_retry.json`. The report is printed and written to `--out`
(default `runs/uivenus_combo_report.md`). The "best combo" row is the argmax over the grid on
the same split — see [Caveats](#caveats).

### `run_recipe.py`

Single-image end-to-end helper (stdlib `urllib` + Pillow). Runs
**pass-1 → zoom pass-2 (winner-stays `lp2 − lp1 > −0.10`) → refusal retry (force)** and prints
one JSON object with 0–1000 coordinates:

```bash
python3 scripts/run_recipe.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --image screenshot.png --instruction "Click the Save button"
# {"x": 812, "y": 44, "pass1": [806, 47], "pass2": [812, 44], "used": "zoom", "retry": false}
```

| key | meaning |
|---|---|
| `x`, `y` | final point, 0–1000 normalised to the full image (`null` if every attempt refused) |
| `pass1` | pass-1 point `[x, y]` (0–1000), `null` if pass-1 refused |
| `pass2` | zoom pass-2 point mapped to global 0–1000 coordinates, `null` if not run / refused |
| `used` | `"pass1"`, `"zoom"`, `"retry"`, or `"none"` (pass-1 and force-retry both refused) |
| `retry` | `true` iff the force refusal-retry prompt was used |

Behaviour notes:

- If pass-1 is a refusal (`[-1,-1]` / no valid point), zoom is skipped and the full image is
  re-asked with `PROMPT_FORCE`; the retried point is returned with `"used": "retry"`.
- Zoom is accepted only if pass-2 returned a valid point **and** `lp2 − lp1 > delta`
  (`--delta`, default `-0.10`); otherwise pass-1 is kept (`"used": "pass1"`).
- For ScreenSpot-v2 (no zoom in the recipe) pass `--no-zoom`, or simply read `pass1`/`retry`.
- Other flags: `--zoom-ratio` (default `0.4`), `--max-tokens` (default `128`), `--timeout`,
  `--api-key`.
- Python API: `point, meta = run_recipe(base_url, model, image, instruction, zoom_ratio=0.4,
  delta=-0.10, no_zoom=False)` where `image` is a path or `PIL.Image`, `point = {"x", "y"}` and
  `meta = {"pass1", "pass2", "used", "retry"}`.

## Reproduce the main table

Assumes the vLLM server is running and the datasets are laid out as above. Run from the repo root.

**1. ScreenSpot-Pro full (1,581)**

```bash
python3 scripts/eval_zoom_recipe.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --dataset sspro --zoom-ratio 0.40 --out runs/uivenus_sspro_zoom.json
python3 scripts/refusal_retry.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --zoom-json runs/uivenus_sspro_zoom.json --out runs/uivenus_sspro_refusal_retry.json
python3 scripts/analyze_combo.py runs/uivenus_sspro_zoom.json runs/uivenus_sspro_refusal_retry.json \
    --out runs/uivenus_combo_report.md
# optional, full grid / McNemar / breakdowns:
python3 scripts/analyze_zoom_full.py --sspro runs/uivenus_sspro_zoom.json \
    --out runs/uivenus_zoom_full_summary.json --md runs/uivenus_zoom_full_report.md
```

Expected (reference numbers, [`../results/uivenus_1.5_2b_recipe.json`](../results/uivenus_1.5_2b_recipe.json)):

- single pass **58.76%**; + refusal retry 59.20%; pass-2 only 66.0%
- winner-stays `delta > −0.10` **67.24%**; **winner-stays + refusal retry 67.68%**
  (refusal retry recovers 7/18 refused items; the best grid row is `delta > −0.10`)

**2. ScreenSpot-v2 full (1,272)**

```bash
python3 scripts/eval_zoom_recipe.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --dataset ssv2full --no-zoom --out runs/uivenus_ssv2_zoom.json
python3 scripts/refusal_retry.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \
    --zoom-json runs/uivenus_ssv2_zoom.json --ssv2-json "" --out runs/uivenus_ssv2_refusal_retry.json
python3 scripts/analyze_combo.py \
    runs/uivenus_sspro_zoom.json runs/uivenus_sspro_refusal_retry.json \
    runs/uivenus_ssv2_zoom.json runs/uivenus_ssv2_refusal_retry.json
```

Expected: single **93.40%** → + refusal retry **93.95%** (7/8 refused items recovered).
(Without `--no-zoom`, `eval_zoom_recipe.py` also runs pass-2, which is not used by the SSv2
recipe; `analyze_zoom_full.py` can replay it for the zoom ablations.)

**3. Solfan v1 (0.8B) gated zoom — companion recipe**

The repo ships the UI-Venus eval scripts; the 0.8B numbers in the root README
([`../results/solfan_0.8b_deploy.json`](../results/solfan_0.8b_deploy.json)) were produced with
the same harness and crop/local→global math, swapping the model + prompt and the decision rule:

- Serve `Solfanbtc/Holo-3.1-0.8B-v1` (`--served-model-name solfan`). System turn =
  `prompts.SOLFAN_SYSTEM_PROMPT`, user turn = `prompts.SOLFAN_USER_TEMPLATE.format(instruction=...)`,
  image attached as in any chat template; the answer is JSON `{"x": int, "y": int}` in 0–1000.
- Pass-1 on the full image → point + `lp1` (mean token logprob, same definition as above).
- **Gated zoom:** if `lp1 <= lp_thresh`, crop centred on pass-1 of size `zoom_ratio·W × zoom_ratio·H`
  (clamped), upscale to `(W, H)` LANCZOS, re-ask with the same prompt, map the zoom point back to
  global coordinates and use it; otherwise keep pass-1. No winner-stays step.
- Configurations: ScreenSpot-Pro full `lp_thresh −0.20`, `zoom_ratio 0.40` → single 53.45% →
  gated **61.23%** (icon 28.64 → 37.91, text 68.78 → 75.64; zoom fires on 90.3% of items);
  ScreenSpot-v2 full `lp_thresh −0.35`, `zoom_ratio 0.50` → single 91.51% / gated 91.43%
  (desktop 95.51 → **96.11%**; split-aware gating desktop/web −0.30, mobile −0.50 → 92.45%);
  PointerBench Pro (500) `lp_thresh −0.35`, `zoom_ratio 0.50` → .570 single / **.618** gated.

## Caveats

- **Thresholds are in-sample.** `delta = −0.10`, `zoom_ratio = 0.40`, the Solfan
  `lp_thresh`/`zoom_ratio` values and the "no zoom on ScreenSpot-v2" choice were selected on the
  same full splits that are reported. `analyze_combo.py`'s best row is literally the argmax over
  the grid on that split. Treat every number as a **best-config self-report**, not an unbiased
  held-out estimate; expect it to be slightly optimistic out-of-sample. Use `--pilot-sspro` or a
  held-out split for a cleaner estimate.
- **Self-reported, not leaderboard-verified.** These runs were not submitted to the official
  ScreenSpot leaderboards; official rows quoted in the root README are snapshots of published
  board entries.
- **Zoom costs a second pass.** Winner-stays accepts the zoom answer on a majority of
  ScreenSpot-Pro items, so the recipe roughly doubles test-time compute there. ScreenSpot-v2
  needs only pass-1 + refusal retry.
- **Small run-to-run noise.** Greedy decoding is requested, but vLLM batching / kernel numerics
  can flip a handful of items between runs or versions; expect small differences from the
  reference numbers.
- **Replay vs `run_recipe.py`.** The offline analysis replays winner-stays exactly as measured
  (accept pass-2 iff `delta > dt`, regardless of whether pass-2 was a refusal). `run_recipe.py`
  additionally requires pass-2 to be a valid point before accepting it, and treats an
  unparseable or negative pass-1 answer as a refusal.
- **Naming.** "Solfan v1" = `Solfanbtc/Holo-3.1-0.8B-v1` served with the Holo deploy prompt
  (`prompts.SOLFAN_SYSTEM_PROMPT`); we redistribute no weights.

## License

Our scripts: **MIT** (see [../LICENSE](../LICENSE)). Base models
`inclusionAI/UI-Venus-1.5-2B` and `Solfanbtc/Holo-3.1-0.8B-v1`: **Apache-2.0**.