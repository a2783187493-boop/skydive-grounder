#!/usr/bin/env python3
"""Deployment-candidate combo analysis for UI-Venus-1.5-2B (pure offline, no GPU).

Adapted and simplified from the internal analyze_uivenus_deploy_combo.py. Combines, on the
saved eval outputs:
  1) two-pass zoom winner-stays: accept the zoom (pass-2) answer iff lp2 - lp1 > dt,
     replayed over a grid of dt thresholds;
  2) refusal retry: if pass-1 returned [-1,-1] (no valid point), re-ask with the "force"
     prompt (refusal_retry.py) and count the retried point;
into one deployable score ("ws + refusal retry"). Also reports the ScreenSpot-v2 section
(single pass + refusal retry; no zoom for this model on ScreenSpot-v2).

Inputs (positional, auto-classified by JSON content):
  * eval JSONs from eval_zoom_recipe.py   ({"summary", "results"}) -> zoom replay per file
  * retry JSONs from refusal_retry.py     ({"items"})              -> refusal map (ds field)
Typical call:
  python3 scripts/analyze_combo.py runs/uivenus_sspro_zoom.json runs/uivenus_sspro_refusal_retry.json
With no arguments, the default runs/ files below are used if they exist.

Output: markdown report printed to stdout and written to --out
(default runs/uivenus_combo_report.md).

Caveat: the "best combo" row is the argmax over a grid evaluated on the same full split
(in-sample). It is a best-config self-report, not an unbiased held-out estimate.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import analyze_zoom_full as A  # noqa: E402  (prep(), delta = lp2 - lp1)

# Winner-stays grid replayed on ScreenSpot-Pro full (dt in delta = lp2 - lp1).
GRID = [-0.30, -0.25, -0.20, -0.15, -0.12, -0.10, -0.08, -0.06, -0.05, -0.04, -0.02, 0.0, 0.02, 0.05]

DEFAULTS = [
    "runs/uivenus_sspro_zoom.json",
    "runs/uivenus_refusal_retry.json",
    "runs/uivenus_sspro_refusal_retry.json",
    "runs/uivenus_ssv2_zoom.json",
    "runs/uivenus_ssv2_refusal_retry.json",
]


def classify_results(d):
    """Return 'ssv2' or 'sspro' for a {"summary", "results"} eval file."""
    ds = str((d.get("summary") or {}).get("dataset") or "").lower()
    if ds.startswith("ssv2"):
        return "ssv2"
    if ds:
        return "sspro"  # sspro / json / any other non-ssv2 dataset
    res = d.get("results") or []
    if res and all(x.get("bbox_xywh") is True for x in res):
        return "ssv2"  # legacy file without summary: bbox layout heuristic
    return "sspro"


def refusal_map(items, ds):
    """{(img_filename, instruction): force_retry_ok} for one dataset."""
    return {(it.get("fn"), it.get("instruction")): bool((it.get("force") or {}).get("ok"))
            for it in items if it.get("ds", "sspro") == ds}


def combo_rows(D, ref):
    """Replay winner-stays + refusal retry over GRID; return (single, single_c, njc, rows)."""
    n = len(D)

    def ok1_comb(x):
        if x.get("xy1") is not None and x["xy1"][0] >= 0 and x["xy1"][1] >= 0:
            return x["ok1"]
        return ref.get((x.get("img_filename"), x.get("instruction")), False)

    single = sum(1 for x in D if x["ok1"]) / n
    single_c = sum(1 for x in D if ok1_comb(x)) / n
    njc = sum(1 for x in D if x["ok1"] != ok1_comb(x))
    rows = []
    for dt in GRID:
        ok = okc = 0
        for x in D:
            d = x["delta"]
            acc = d is not None and d > dt
            ok += (x["ok2"] if acc else x["ok1"])
            okc += (x["ok2"] if acc else ok1_comb(x))
        rows.append((dt, ok / n, okc / n))
    return single, single_c, njc, rows


def main():
    ap = argparse.ArgumentParser(description="Winner-stays zoom + refusal-retry combo report (offline).")
    ap.add_argument("inputs", nargs="*",
                    help="eval JSON(s) from eval_zoom_recipe.py and/or refusal-retry JSON(s) from "
                         "refusal_retry.py; auto-classified. Default: existing files among " + ", ".join(DEFAULTS))
    ap.add_argument("--out", default="runs/uivenus_combo_report.md")
    args = ap.parse_args()

    paths = args.inputs
    if not paths:
        paths = [p for p in DEFAULTS if os.path.exists(p)]
        if not paths:
            ap.error("no inputs given and none of the default files exist: " + ", ".join(DEFAULTS))

    fulls = {"sspro": [], "ssv2": []}
    refusal_items = []
    refusal_files = 0
    for p in paths:
        if not os.path.exists(p):
            print("skip (missing):", p)
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception as e:
            print("skip (bad json):", p, repr(e)[:80])
            continue
        if isinstance(d, dict) and "results" in d:
            fulls[classify_results(d)].append(p)
        elif isinstance(d, dict) and "items" in d:
            refusal_files += 1
            refusal_items.extend(d["items"])
        else:
            print("skip (unrecognised JSON):", p)

    ref_sp = refusal_map(refusal_items, "sspro")
    ref_v2 = refusal_map(refusal_items, "ssv2")

    md = ["# UI-Venus deployment combo — zoom winner-stays + refusal force-retry", ""]
    if ref_sp:
        md += [f"Refusal force-retry recovers {sum(ref_sp.values())}/{len(ref_sp)} SS-Pro refused items.", ""]
    elif refusal_files:
        md += ["Refusal-retry JSON supplied but it contains 0 SS-Pro refused items (no retries applied).", ""]
    else:
        md += ["No SS-Pro refusal-retry JSON supplied: refusal retry is not applied (ws only).", ""]
    md += ["> Thresholds are chosen in-sample on the same full split (argmax over the grid = best-config "
           "self-report, not a held-out estimate).", ""]

    # ---------- ScreenSpot-Pro
    if not fulls["sspro"]:
        md += ["## ScreenSpot-Pro", "", "No SS-Pro zoom eval JSON supplied.", ""]
    for p in fulls["sspro"]:
        raw = json.load(open(p, encoding="utf-8")).get("results") or []
        if not raw:
            print("skip (empty results):", p)
            continue
        D = A.prep(raw)
        n = len(D)
        tag = os.path.splitext(os.path.basename(p))[0]
        zr = raw[0].get("zoom_ratio")
        single, single_c, njc, rows = combo_rows(D, ref_sp)
        best = max(rows, key=lambda r: r[2])
        md += [f"## {tag} (zoom_ratio={zr}, n={n})", ""]
        md.append(f"- single {single*100:.2f}% -> +refusal retry {single_c*100:.2f}% "
                  f"(+{(single_c - single)*100:.2f}pt)")
        md.append(f"- **best combo: ws(delta>{best[0]:+.2f}) + refusal retry = {best[2]*100:.2f}%** "
                  f"(refusal items counted: {njc})")
        md += ["", "| dt> | ws | ws+refusal |", "|---|---:|---:|"]
        for dt, a, c in rows:
            md.append(f"| {dt:+.2f} | {a*100:.2f}% | {c*100:.2f}% |")
        md.append("")

    # ---------- ScreenSpot-v2 (single pass + refusal retry; no zoom)
    if fulls["ssv2"]:
        md += ["## ScreenSpot-v2 (single pass + refusal retry; no zoom)", ""]
        for p in fulls["ssv2"]:
            raw = json.load(open(p, encoding="utf-8")).get("results") or []
            if not raw:
                continue
            n = len(raw)
            single = sum(1 for x in raw if x.get("ok1")) / n
            tag = os.path.splitext(os.path.basename(p))[0]
            if ref_v2:
                rec = sum(1 for v in ref_v2.values() if v)
                comb = single + rec / n
                md.append(f"- `{tag}`: n={n}, single {single*100:.2f}% -> +refusal retry **{comb*100:.2f}%** "
                          f"({rec}/{len(ref_v2)} refused recovered)")
            else:
                md.append(f"- `{tag}`: n={n}, single {single*100:.2f}% (no SSv2 refusal-retry JSON supplied)")
        md.append("")
    elif ref_v2:
        md += ["## ScreenSpot-v2 (single pass + refusal retry; no zoom)", "",
               f"No SSv2 zoom eval JSON supplied ({len(ref_v2)} refused items found).", ""]

    text = "\n".join(md) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, "w", encoding="utf-8").write(text)
    print(text, end="")
    print("wrote", args.out)


if __name__ == "__main__":
    main()