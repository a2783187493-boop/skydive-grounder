#!/usr/bin/env python3
"""Offline full-set analysis for eval_zoom_recipe.py output (pure Python, no GPU).

Adapted from the internal full-set analysis script (analyze_uivenus_zoom_full.py). Every
decision rule is replayed from the saved per-item points and log-probabilities (prep() and
policy_stats() are also imported by analyze_combo.py):

  single        pass-1 answer only
  pass2-only    zoom (pass-2) answer for every zoomed item
  winner-stays  accept pass-2 iff delta = lp2 - lp1 > dt, replayed over a grid of dt

Reported per grid point: accuracy, number of accepted zooms, rescues, harms and an exact
two-sided McNemar p-value. The report also includes:
  * lp1 calibration: AUC of -lp1 for predicting pass-1 errors, and quantile-gated zoom;
  * delta buckets (where zoom helps / hurts);
  * breakdowns by platform / ui_type / group / split / data_source;
  * optional clean out-of-sample check: --pilot-sspro FILE (a smaller pilot eval JSON) splits
    the full SS-Pro run into pilot-overlap and clean-remainder subsets and replays the grid on
    the remainder.

Caveat: the headline thresholds (delta -0.10, zoom_ratio 0.40) were selected on the same full
splits that are reported (in-sample). Treat all numbers as best-config self-reports, not
unbiased held-out estimates.

Inputs (--sspro / --ssv2): JSON files written by eval_zoom_recipe.py, e.g.
  runs/uivenus_sspro_zoom.json, runs/uivenus_ssv2_zoom.json
Outputs: summary JSON (--out) and markdown report (--md).
"""
import argparse
import json
import math
import os

# Replay grid for winner-stays (dt in delta = lp2 - lp1); covers the published table.
DELTA_GRID = [-0.30, -0.25, -0.20, -0.15, -0.12, -0.10, -0.08, -0.06, -0.05, -0.04, -0.02,
              0.0, 0.01, 0.02, 0.03, 0.05, 0.10, 0.20]
STAB_GRID = [0.002, 0.005, 0.01, 0.02, 0.05, 0.10, 0.20]


# ---------------------------------------------------------------- stats helpers
def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar_exact(resc, harm):
    """Two-sided exact McNemar p-value on discordant counts."""
    n = resc + harm
    if n == 0:
        return 1.0
    k = min(resc, harm)
    p = 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, p)


def auc_score(score, pos):
    """AUC of `score` for predicting pos=1 (higher score => pos). Ties get average rank."""
    order = sorted(range(len(score)), key=lambda i: score[i])
    ranks = [0.0] * len(score)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and score[order[j + 1]] == score[order[i]]:
            j += 1
        r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = r
        i = j + 1
    npos = sum(1 for v in pos if v)
    nneg = len(pos) - npos
    if npos == 0 or nneg == 0:
        return None
    rsum = sum(ranks[i] for i in range(len(score)) if pos[i])
    return (rsum - npos * (npos + 1) / 2.0) / (npos * nneg)


# ---------------------------------------------------------------- policy replay
def prep(results):
    """Add per-item delta = lp2 - lp1 and d = max normalised pass1/pass2 disagreement (in place)."""
    for x in results:
        x["delta"] = (x["lp2"] - x["lp1"]) if x.get("lp2") is not None else None
        x["d"] = None
        if x.get("xy1") is not None and x.get("xy2_global") is not None:
            x["d"] = max(abs(x["xy2_global"][0] - x["xy1"][0]) / 1000.0,
                         abs(x["xy2_global"][1] - x["xy1"][1]) / 1000.0)
    return results


def acc_of(D, pick):
    return sum(1 for x in D if pick(x)) / len(D) if D else None


def policy_stats(D, dt=None, mode="ws"):
    """mode ws: accept pass2 iff delta > dt; mode stab: delta>0 and d<=dt; mode single."""
    if mode == "single":
        ok = sum(1 for x in D if x["ok1"])
        return {"n": len(D), "ok": ok, "acc": round(ok / len(D), 4) if D else None, "n_acc": 0,
                "resc": 0, "harm": 0, "p_mcnemar": 1.0}

    def accept(x):
        if mode == "ws":
            return x["delta"] is not None and x["delta"] > dt
        if mode == "stab":
            return x["delta"] is not None and x["delta"] > 0 and x["d"] is not None and x["d"] <= dt
        raise ValueError(mode)

    ok = resc = harm = nacc = 0
    for x in D:
        if accept(x):
            nacc += 1
            if x["ok2"]:
                ok += 1
                if not x["ok1"]:
                    resc += 1
            else:
                if x["ok1"]:
                    harm += 1
        else:
            if x["ok1"]:
                ok += 1
    return {"n": len(D), "ok": ok, "acc": round(ok / len(D), 4), "n_acc": nacc, "resc": resc, "harm": harm,
            "p_mcnemar": round(mcnemar_exact(resc, harm), 5)}


def delta_table(D):
    rows = []
    for dt in DELTA_GRID:
        s = policy_stats(D, dt, "ws")
        s["dt"] = dt
        rows.append(s)
    return rows


def stab_table(D):
    return [{"tol": tol, **policy_stats(D, tol, "stab")} for tol in STAB_GRID]


def lp1_quantile_table(D):
    n = len(D)
    vals = sorted(x["lp1"] for x in D)
    rows = []
    for q in [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0]:
        th = vals[max(0, int(q * n) - 1)]
        g = acc_of(D, lambda x, th=th: x["ok2"] if x["lp1"] <= th else x["ok1"])
        gw = acc_of(D, lambda x, th=th: x["ok2"] if (x["lp1"] <= th and x["delta"] is not None and x["delta"] > 0)
                    else x["ok1"])
        rows.append({"q": q, "th": th, "zoom": round(sum(1 for x in D if x["lp1"] <= th) / n, 3),
                     "gated": round(g, 4), "gated_ws": round(gw, 4)})
    return rows


def delta_buckets(D):
    out = []
    for lo, hi, nm in [(None, -0.2, "<-0.2"), (-0.2, -0.05, "-0.2..-0.05"), (-0.05, 0.0, "-0.05..0"),
                       (0.0, 0.05, "0..0.05"), (0.05, 0.2, "0.05..0.2"), (0.2, None, ">0.2")]:
        sel = [x for x in D if x["delta"] is not None and (lo is None or x["delta"] > lo)
               and (hi is None or x["delta"] <= hi)]
        m = max(1, len(sel))
        out.append({"bucket": nm, "n": len(sel),
                    "ok1": round(sum(1 for x in sel if x["ok1"]) / m, 3),
                    "ok2": round(sum(1 for x in sel if x["ok2"]) / m, 3),
                    "resc": sum(1 for x in sel if x["ok2"] and not x["ok1"]),
                    "harm": sum(1 for x in sel if x["ok1"] and not x["ok2"])})
    return out


def breakdown(D, keys=("platform", "ui_type", "group", "split", "data_source")):
    out = {}
    for key in keys:
        vals = sorted(set(str(x.get(key)) for x in D if x.get(key) is not None))
        if not (1 < len(vals) < 25):
            continue
        rows = {}
        for v in vals:
            sub = [x for x in D if str(x.get(key)) == v]
            if not sub:
                continue
            ws = policy_stats(sub, 0.0, "ws")
            wsp = policy_stats(sub, 0.05, "ws")
            wsm = policy_stats(sub, -0.05, "ws")
            rows[v] = {
                "n": len(sub),
                "single": round(sum(1 for x in sub if x["ok1"]) / len(sub), 4),
                "pass2_only": round(sum(1 for x in sub if x["ok2"]) / len(sub), 4),
                "ws0": ws["acc"], "ws0_n_acc": ws["n_acc"], "ws0_resc": ws["resc"], "ws0_harm": ws["harm"],
                "ws_m05": wsm["acc"], "ws_p05": wsp["acc"],
            }
        out[key] = rows
    return out


def analyze_dataset(D, name):
    n = len(D)
    singles = [1 if x["ok1"] else 0 for x in D]
    s_ok = sum(singles)
    errs = [0 if x["ok1"] else 1 for x in D]
    # lp1 lower = less confident => error. score for error = -lp1
    auc_err = auc_score([-x["lp1"] for x in D], errs)
    eps = [abs(x["delta"]) for x in D if x["delta"] is not None]
    eps_sorted = sorted(eps)

    def qtl(a, q):
        return a[min(len(a) - 1, int(q * len(a)))] if a else None

    return {
        "n": n,
        "single": round(s_ok / n, 4),
        "single_ci95": [round(v, 4) for v in wilson(s_ok, n)],
        "pass2_only": round(sum(1 for x in D if x["ok2"]) / n, 4),
        "ws_delta0": policy_stats(D, 0.0, "ws"),
        "ws_m005": policy_stats(D, -0.05, "ws"),
        "ws_p005": policy_stats(D, 0.05, "ws"),
        "zoomed_frac": round(sum(1 for x in D if x.get("zoomed")) / n, 4),
        "parse_fail_1": sum(1 for x in D if x.get("xy1") is None or x["xy1"][0] < 0),
        "lp1_auc_err": round(auc_err, 4) if auc_err is not None else None,
        "delta_quantiles": {str(q): round(qtl(eps_sorted, q), 4)
                            for q in (0.05, 0.25, 0.5, 0.75, 0.95) if eps_sorted},
        "delta_grid": delta_table(D),
        "stab_grid": stab_table(D),
        "lp1_quantile_grid": lp1_quantile_table(D),
        "delta_buckets": delta_buckets(D),
        "breakdown": breakdown(D),
    }


# ---------------------------------------------------------------- pilot overlap / clean remainder
def reconstruct_pilot_keys(pilot_path):
    """Set of (img_filename, instruction) keys in a pilot eval JSON."""
    d = json.load(open(pilot_path))
    return {(r.get("img_filename"), r.get("instruction")) for r in d["results"]}


def split_in_out_full(D, pilot_keys):
    """Split full results into pilot-overlap vs clean remainder."""
    in_set, out_set = [], []
    for x in D:
        k = (x.get("img_filename"), x.get("instruction"))
        (in_set if k in pilot_keys else out_set).append(x)
    return in_set, out_set


def pilot_vs_full_consistency(pilot, full):
    """Compare per-item pass1/pass2 outcomes for items present in both runs."""
    fmap = {(x.get("img_filename"), x.get("instruction")): x for x in full}
    n = same_ok1 = same_ok2 = 0
    dists = []
    for p in pilot:
        k = (p.get("img_filename"), p.get("instruction"))
        f = fmap.get(k)
        if f is None:
            continue
        n += 1
        same_ok1 += int(bool(p["ok1"]) == bool(f["ok1"]))
        same_ok2 += int(bool(p["ok2"]) == bool(f["ok2"]))
        if p.get("xy1") and f.get("xy1"):
            dists.append(math.hypot(p["xy1"][0] - f["xy1"][0], p["xy1"][1] - f["xy1"][1]))
    identical_xy = sum(1 for d in dists if d < 1e-6)
    return {
        "matched": n,
        "ok1_agree": round(same_ok1 / max(1, n), 3),
        "ok2_agree": round(same_ok2 / max(1, n), 3),
        "xy1_exact_frac": round(identical_xy / max(1, len(dists)), 3) if dists else None,
        "xy1_mean_dist": round(sum(dists) / len(dists), 2) if dists else None,
    }


# ---------------------------------------------------------------- markdown report
def pct(x):
    return f"{100 * x:.1f}" if isinstance(x, (int, float)) else "-"


def main():
    ap = argparse.ArgumentParser(description="Offline winner-stays / gating analysis for eval_zoom_recipe JSONs.")
    ap.add_argument("--sspro", default="runs/uivenus_sspro_zoom.json", help="SS-Pro two-pass zoom eval JSON")
    ap.add_argument("--ssv2", default="runs/uivenus_ssv2_zoom.json", help="SSv2 two-pass zoom eval JSON")
    ap.add_argument("--pilot-sspro", default=None, help="optional SS-Pro pilot eval JSON (clean-remainder check)")
    ap.add_argument("--out", default="runs/uivenus_zoom_full_summary.json")
    ap.add_argument("--md", default="runs/uivenus_zoom_full_report.md")
    ap.add_argument("--tag", default="full")
    args = ap.parse_args()

    summary = {"tag": args.tag}
    md = [f"# UI-Venus-1.5-2B two-pass zoom — {args.tag} analysis", ""]
    have_sspro = os.path.exists(args.sspro)
    have_ssv2 = os.path.exists(args.ssv2)

    # ---------- SS-Pro
    if have_sspro:
        d = json.load(open(args.sspro))
        D = prep(d["results"])
        name = os.path.basename(args.sspro)
        print(f"\n==== SS-Pro {name} n={len(D)}")
        r = analyze_dataset(D, name)
        print(f"single {r['single']:.4f} CI {r['single_ci95']} | pass2_only {r['pass2_only']:.4f} | "
              f"ws(d>0) {r['ws_delta0']['acc']:.4f} (n_acc {r['ws_delta0']['n_acc']}, resc {r['ws_delta0']['resc']}, "
              f"harm {r['ws_delta0']['harm']}) | ws(d>-0.05) {r['ws_m005']['acc']:.4f} | lp1_AUC_err {r['lp1_auc_err']}")
        print("delta grid:")
        for g in r["delta_grid"]:
            print(f"  dt>{g['dt']:+.2f} acc={g['acc']:.4f} n_acc={g['n_acc']:4d} "
                  f"resc={g['resc']:3d} harm={g['harm']:3d} p={g['p_mcnemar']}")
        for key, rows in r["breakdown"].items():
            print(f"by {key}:")
            for v, row in rows.items():
                print(f"  {v:14s} n={row['n']:4d} single={row['single']:.3f} pass2={row['pass2_only']:.3f} "
                      f"ws0={row['ws0']:.3f}({row['ws0_resc']}/{row['ws0_harm']}) "
                      f"ws-0.05={row['ws_m05']:.3f} ws+0.05={row['ws_p05']:.3f}")

        # optional pilot-overlap / clean out-of-sample split
        inout = None
        if args.pilot_sspro and os.path.exists(args.pilot_sspro):
            pj = json.load(open(args.pilot_sspro))
            PK = reconstruct_pilot_keys(args.pilot_sspro)
            inD, outD = split_in_out_full(D, PK)
            cons = pilot_vs_full_consistency(prep(pj["results"]), D)
            print(f"pilot overlap: {len(inD)} / {len(D)} (clean remainder {len(outD)}); "
                  f"consistency ok1_agree={cons['ok1_agree']} ok2_agree={cons['ok2_agree']} "
                  f"xy1_exact={cons['xy1_exact_frac']} mean_d={cons['xy1_mean_dist']}")
            inout = {"pilot_keys": len(PK), "overlap": len(inD), "remainder": len(outD),
                     "consistency": cons,
                     "overlap_analysis": analyze_dataset(inD, "overlap") if inD else None,
                     "remainder_analysis": analyze_dataset(outD, "clean_remainder") if outD else None}
            if outD:
                print(f"  clean remainder (n={len(outD)}): single={inout['remainder_analysis']['single']:.4f} "
                      f"ws0={inout['remainder_analysis']['ws_delta0']['acc']:.4f} "
                      f"ws-0.05={inout['remainder_analysis']['ws_m005']['acc']:.4f} "
                      f"ws+0.05={inout['remainder_analysis']['ws_p005']['acc']:.4f}")
        summary["sspro"] = r
        summary["sspro_pilot_overlap"] = inout

        md += ["## SS-Pro full", "",
               f"- n={r['n']}, single **{pct(r['single'])}%** (95% CI {pct(r['single_ci95'][0])}–"
               f"{pct(r['single_ci95'][1])}), pass2-only {pct(r['pass2_only'])}%, "
               f"ws(delta>0) **{pct(r['ws_delta0']['acc'])}%** (n_acc {r['ws_delta0']['n_acc']}, "
               f"resc {r['ws_delta0']['resc']}/harm {r['ws_delta0']['harm']}, p={r['ws_delta0']['p_mcnemar']}), "
               f"ws(delta>-0.05) {pct(r['ws_m005']['acc'])}% (p={r['ws_m005']['p_mcnemar']}), "
               f"ws(delta>+0.05) {pct(r['ws_p005']['acc'])}%; lp1 AUC(err)={r['lp1_auc_err']}", ""]
        if inout:
            md += [f"- Pilot-overlap split: {inout['overlap']} overlap / {inout['remainder']} clean remainder; "
                   f"consistency ok1_agree={inout['consistency']['ok1_agree']} "
                   f"ok2_agree={inout['consistency']['ok2_agree']}", ""]
        if inout and inout["remainder_analysis"]:
            rem = inout["remainder_analysis"]
            md += [f"- Clean remainder (excl. pilot overlap, n={inout['remainder']}): single {pct(rem['single'])}%, "
                   f"ws(delta>0) {pct(rem['ws_delta0']['acc'])}% "
                   f"(resc {rem['ws_delta0']['resc']}/harm {rem['ws_delta0']['harm']}), "
                   f"ws(delta>-0.05) {pct(rem['ws_m005']['acc'])}% "
                   f"(resc {rem['ws_m005']['resc']}/harm {rem['ws_m005']['harm']}); "
                   f"consistency ok1_agree={inout['consistency']['ok1_agree']}", ""]
        md += ["### delta grid", "", "| accept when delta > | acc | n_acc | resc | harm | McNemar p |",
               "|---|---:|---:|---:|---:|---:|"]
        for g in r["delta_grid"]:
            md.append(f"| {g['dt']:+.2f} | {pct(g['acc'])} | {g['n_acc']} | {g['resc']} | {g['harm']} | {g['p_mcnemar']} |")
        md.append("")
        if inout and inout["remainder_analysis"]:
            md += ["### clean remainder delta grid", "",
                   "| accept when delta > | acc | n_acc | resc | harm | McNemar p |", "|---|---:|---:|---:|---:|---:|"]
            for g in inout["remainder_analysis"]["delta_grid"]:
                md.append(f"| {g['dt']:+.2f} | {pct(g['acc'])} | {g['n_acc']} | {g['resc']} | {g['harm']} | {g['p_mcnemar']} |")
            md.append("")
        if "group" in r["breakdown"]:
            md += ["### by group", "", "| group | n | single | pass2 | ws0 | resc/harm | ws-0.05 |",
                   "|---|---:|---:|---:|---:|---:|---:|"]
            for v, row in r["breakdown"]["group"].items():
                md.append(f"| {v} | {row['n']} | {pct(row['single'])} | {pct(row['pass2_only'])} | {pct(row['ws0'])} | "
                          f"{row['ws0_resc']}/{row['ws0_harm']} | {pct(row['ws_m05'])} |")
            md.append("")
        if "platform" in r["breakdown"]:
            md += ["### by platform", "", "| platform | n | single | pass2 | ws0 | resc/harm | ws-0.05 |",
                   "|---|---:|---:|---:|---:|---:|---:|"]
            for v, row in r["breakdown"]["platform"].items():
                md.append(f"| {v} | {row['n']} | {pct(row['single'])} | {pct(row['pass2_only'])} | {pct(row['ws0'])} | "
                          f"{row['ws0_resc']}/{row['ws0_harm']} | {pct(row['ws_m05'])} |")
            md.append("")
        if "ui_type" in r["breakdown"]:
            md += ["### by ui_type", "", "| ui_type | n | single | pass2 | ws0 | resc/harm | ws-0.05 |",
                   "|---|---:|---:|---:|---:|---:|---:|"]
            for v, row in r["breakdown"]["ui_type"].items():
                md.append(f"| {v} | {row['n']} | {pct(row['single'])} | {pct(row['pass2_only'])} | {pct(row['ws0'])} | "
                          f"{row['ws0_resc']}/{row['ws0_harm']} | {pct(row['ws_m05'])} |")
            md.append("")
    else:
        print(f"SS-Pro input missing: {args.sspro}")

    # ---------- SSv2 full
    if have_ssv2:
        d = json.load(open(args.ssv2))
        D = prep(d["results"])
        name = os.path.basename(args.ssv2)
        print(f"\n==== SSv2 {name} n={len(D)}")
        r = analyze_dataset(D, name)
        print(f"single {r['single']:.4f} CI {r['single_ci95']} | pass2_only {r['pass2_only']:.4f} | "
              f"ws(d>0) {r['ws_delta0']['acc']:.4f} (n_acc {r['ws_delta0']['n_acc']}, resc {r['ws_delta0']['resc']}, "
              f"harm {r['ws_delta0']['harm']}) | lp1_AUC_err {r['lp1_auc_err']}")
        print("delta grid:")
        for g in r["delta_grid"]:
            print(f"  dt>{g['dt']:+.2f} acc={g['acc']:.4f} n_acc={g['n_acc']:4d} "
                  f"resc={g['resc']:3d} harm={g['harm']:3d} p={g['p_mcnemar']}")
        print("by split:")
        for v, row in r["breakdown"].get("split", {}).items():
            print(f"  {v:8s} n={row['n']:4d} single={row['single']:.3f} pass2={row['pass2_only']:.3f} "
                  f"ws0={row['ws0']:.3f}({row['ws0_resc']}/{row['ws0_harm']}) ws+0.05={row['ws_p05']:.3f}")
        split_scale = {}
        for v in sorted(set(x.get("split") for x in D if x.get("split"))):
            sub = [x for x in D if x.get("split") == v]
            g = delta_table(sub)
            sng = round(sum(1 for x in sub if x["ok1"]) / len(sub), 4)
            split_scale[v] = {"n": len(sub), "single": sng, "delta_grid": g}
            print(f"  split {v} delta grid (single {sng:.3f}):")
            for row in g:
                print(f"    dt>{row['dt']:+.2f} acc={row['acc']:.4f} n_acc={row['n_acc']:4d} "
                      f"resc={row['resc']:3d} harm={row['harm']:3d}")
        r["per_split_delta_grid"] = split_scale
        summary["ssv2full"] = r

        md += ["## SSv2 full", "",
               f"- n={r['n']}, single **{pct(r['single'])}%** (95% CI {pct(r['single_ci95'][0])}–"
               f"{pct(r['single_ci95'][1])}), pass2-only {pct(r['pass2_only'])}%, "
               f"ws(delta>0) {pct(r['ws_delta0']['acc'])}% (n_acc {r['ws_delta0']['n_acc']}, "
               f"resc {r['ws_delta0']['resc']}/harm {r['ws_delta0']['harm']}, p={r['ws_delta0']['p_mcnemar']}); "
               f"lp1 AUC(err)={r['lp1_auc_err']}", ""]
        if "split" in r["breakdown"]:
            md += ["### by split", "", "| split | n | single | pass2 | ws0 | resc/harm | ws+0.05 |",
                   "|---|---:|---:|---:|---:|---:|---:|"]
            for v, row in r["breakdown"]["split"].items():
                md.append(f"| {v} | {row['n']} | {pct(row['single'])} | {pct(row['pass2_only'])} | {pct(row['ws0'])} | "
                          f"{row['ws0_resc']}/{row['ws0_harm']} | {pct(row['ws_p05'])} |")
            md.append("")
        for v, sd in split_scale.items():
            md += [f"#### {v} delta grid (single {pct(sd['single'])}%)", "",
                   "| accept when delta > | acc | n_acc | resc | harm |", "|---|---:|---:|---:|---:|"]
            for row in sd["delta_grid"]:
                md.append(f"| {row['dt']:+.2f} | {pct(row['acc'])} | {row['n_acc']} | {row['resc']} | {row['harm']} |")
            md.append("")
        if "platform" in r["breakdown"]:
            md += ["### by platform/data_source", "", "| platform | n | single | pass2 | ws0 | resc/harm | ws-0.05 |",
                   "|---|---:|---:|---:|---:|---:|---:|"]
            for v, row in r["breakdown"]["platform"].items():
                md.append(f"| {v} | {row['n']} | {pct(row['single'])} | {pct(row['pass2_only'])} | {pct(row['ws0'])} | "
                          f"{row['ws0_resc']}/{row['ws0_harm']} | {pct(row['ws_m05'])} |")
            md.append("")
    else:
        print(f"SSv2 input missing: {args.ssv2}")

    if not have_sspro and not have_ssv2:
        print("No inputs found. Run eval_zoom_recipe.py first (or pass --sspro / --ssv2).")
        return

    for p in (args.out, args.md):
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    json.dump(summary, open(args.out, "w"), indent=1, ensure_ascii=False)
    open(args.md, "w").write("\n".join(md) + "\n")
    print("\nwrote", args.out)
    print("wrote", args.md)


if __name__ == "__main__":
    main()