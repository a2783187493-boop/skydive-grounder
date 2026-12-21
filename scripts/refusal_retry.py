#!/usr/bin/env python3
"""Refusal retry for UI-Venus: re-ask refused ([-1,-1]) items with alternate prompts.

Adapted from the internal eval_uivenus_refusal_retry.py; defaults are relative paths and the
endpoint is passed as --base-url (plus --model).

Input: one or more eval JSONs written by eval_zoom_recipe.py ({"results": [...]}, records
with raw1/xy1/bbox/bbox_xywh/instruction/img_filename); legacy single-pass JSONs with
raw/pred_raw and xy fields, or a plain list of records, are accepted too. --zoom-json
defaults to the ScreenSpot-Pro file and --ssv2-json to the ScreenSpot-v2 file; pass ''
to disable one. Every item whose pass-1 answer is a refusal
([-1,-1], negative coordinates, or an unparseable answer when a point field exists) is
re-asked on the full image with each prompt variant from prompts.PROMPTS:
  noinf  same prompt without the "infeasible -> [-1,-1]" escape hatch
  force  same + "The target is visible in the image."   <- used by the headline recipe
The retried point is scored against the ground-truth box; a successful retry flips the item
from wrong to right. Pure vLLM / OpenAI-compatible API, greedy decoding, logprobs requested.

Output (--out): {"items": [{"ds", "fn", "instruction", "bbox", "ui_type", "group", "wh",
"bbox_xywh", "noinf": {"xy", "ok", "lp", "raw", "dt"}, "force": {...}}, ...]}.
analyze_combo.py reads this file (keyed by (fn, instruction), field ds = sspro|ssv2).

Example:
  python3 scripts/refusal_retry.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \\
      --zoom-json runs/uivenus_sspro_zoom.json --out runs/uivenus_sspro_refusal_retry.json
"""
import argparse
import base64
import io
import json
import os
import re
import sys
import time
import urllib.request

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from prompts import PROMPTS  # noqa: E402

_POINT_RE = re.compile(
    r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*"
    r"(?:,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*)?\]"
)


def chat_url(base_url):
    u = base_url.rstrip("/")
    return u if u.endswith("/chat/completions") else u + "/chat/completions"


def parse_point(text):
    if not text:
        return None
    for mm in _POINT_RE.finditer(text):
        if mm.group(3) is not None:
            return (float(mm.group(1)) + float(mm.group(3))) / 2.0, (float(mm.group(2)) + float(mm.group(4))) / 2.0
        return float(mm.group(1)), float(mm.group(2))
    return None


def ok_of(xy, W, H, bbox, xywh):
    if xy is None or xy[0] < 0 or xy[1] < 0:
        return False
    ax = xy[0] / 1000.0 * W
    ay = xy[1] / 1000.0 * H
    if xywh:
        return bbox[0] <= ax <= bbox[0] + bbox[2] and bbox[1] <= ay <= bbox[1] + bbox[3]
    return bbox[0] <= ax <= bbox[2] and bbox[1] <= ay <= bbox[3]


def post_json(url, payload, timeout=300, api_key=""):
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def gen(url, model, img, prompt, max_tokens=64, timeout=300, api_key=""):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    payload = {"model": model, "messages": [
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
            {"type": "text", "text": prompt},
        ]}], "temperature": 0.0, "max_tokens": max_tokens, "logprobs": True, "top_logprobs": 1}
    t0 = time.time()
    r = post_json(url, payload, timeout=timeout, api_key=api_key)
    ch = r["choices"][0]
    text = ch["message"]["content"] or ""
    lps = [float(t["logprob"]) for t in ((ch.get("logprobs") or {}).get("content") or [])]
    lp = float(sum(lps) / len(lps)) if lps else -0.5
    return parse_point(text), text, lp, time.time() - t0


def _get_xy(x):
    """Return (xy, has_xy_field) for old single-pass records and eval_zoom_recipe records."""
    for k in ("xy1", "xy", "pred"):
        if k in x:
            return x[k], True
    return None, False


def _is_refusal(raw, xy, has_xy):
    if xy is not None and (xy[0] < 0 or xy[1] < 0):
        return True
    if str(raw or "").strip().replace(" ", "") == "[-1,-1]":
        return True
    if has_xy and xy is None:
        return True  # unparseable answer = no valid point produced
    return False


def _append_refused(items, path, default_xywh, sspro_images, ssv2_images, seen):
    if not path or not os.path.exists(path) or os.path.getsize(path) < 2:
        return
    d = json.load(open(path, encoding="utf-8"))
    ds_hint = str((d.get("summary") or {}).get("dataset") or "").lower() if isinstance(d, dict) else ""
    records = d.get("results", []) if isinstance(d, dict) else d
    for x in records:
        raw = x.get("raw1") or x.get("pred_raw") or x.get("raw") or ""
        xy, has_xy = _get_xy(x)
        if not _is_refusal(raw, xy, has_xy):
            continue
        xywh = bool(x["bbox_xywh"]) if "bbox_xywh" in x else default_xywh
        if ds_hint:
            ds = "ssv2" if ds_hint.startswith("ssv2") else "sspro"
        else:
            ds = "ssv2" if xywh else "sspro"
        fn = x["img_filename"]
        imgs = ssv2_images if ds == "ssv2" else sspro_images
        ipath = os.path.join(imgs, fn)
        if not os.path.exists(ipath):
            ipath = os.path.join(imgs, os.path.basename(fn))
        key = (ds, fn, x["instruction"])
        if key in seen:
            continue
        seen.add(key)
        items.append({"ds": ds, "path": ipath, "instruction": x["instruction"], "bbox": x["bbox"],
                      "xywh": xywh, "fn": fn,
                      "ui_type": x.get("ui_type") or x.get("data_type"),
                      "group": x.get("group") or x.get("split")})


def main():
    ap = argparse.ArgumentParser(description="Re-ask refused ([-1,-1]) UI-Venus items with force/noinf prompts.")
    ap.add_argument("--base-url", "--base_url", dest="base_url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--model", default="ui-venus", help="served model name (default: %(default)s)")
    ap.add_argument("--api-key", "--api_key", dest="api_key", default=os.environ.get("OPENAI_API_KEY", ""))
    ap.add_argument("--zoom-json", "--sspro-json", "--sspro_json", dest="zoom_json",
                    default="runs/uivenus_sspro_zoom.json",
                    help="eval_zoom_recipe.py output to scan for refused items (default: %(default)s)")
    ap.add_argument("--ssv2-json", "--ssv2_json", dest="ssv2_json", default="runs/uivenus_ssv2_zoom.json",
                    help="optional second eval JSON (default: %(default)s; skipped if missing; pass '' to disable)")
    ap.add_argument("--sspro-images", "--sspro_images", dest="sspro_images", default="data/sspro/images")
    ap.add_argument("--ssv2-images", "--ssv2_images", dest="ssv2_images",
                    default="data/ssv2/images/screenspotv2_image")
    ap.add_argument("--out", default="runs/uivenus_refusal_retry.json")
    ap.add_argument("--variants", default="noinf,force", help="comma-separated: noinf,force")
    ap.add_argument("--max-tokens", "--max_tokens", dest="max_tokens", type=int, default=64)
    ap.add_argument("--timeout", type=float, default=300.0)
    args = ap.parse_args()

    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    bad = [v for v in variants if v not in PROMPTS]
    if bad or not variants:
        ap.error("unknown variant(s) %r; choose from %s" % (bad, sorted(PROMPTS)))

    url = chat_url(args.base_url)
    items, seen = [], set()
    _append_refused(items, args.zoom_json, False, args.sspro_images, args.ssv2_images, seen)
    _append_refused(items, args.ssv2_json, True, args.sspro_images, args.ssv2_images, seen)
    n_sp = sum(1 for it in items if it["ds"] == "sspro")
    print("refused items: %d (sspro %d, ssv2 %d)" % (len(items), n_sp, len(items) - n_sp), flush=True)

    out = []
    for it in items:
        try:
            img = Image.open(it["path"]).convert("RGB")
        except Exception as e:
            print("img fail", it["path"], repr(e)[:80], flush=True)
            continue
        W, H = img.size
        ins = it["instruction"][:-1] if it["instruction"].endswith(".") else it["instruction"]
        rec = {k: it[k] for k in ("ds", "fn", "instruction", "bbox", "ui_type", "group")}
        rec["wh"] = [W, H]
        rec["bbox_xywh"] = it["xywh"]
        rec["orig_ok"] = False
        for v in variants:
            xy, text, lp, dt = gen(url, args.model, img, PROMPTS[v].format(ins),
                                   args.max_tokens, args.timeout, args.api_key)
            ok = ok_of(xy, W, H, it["bbox"], it["xywh"])
            rec[v] = {"xy": xy, "ok": ok, "lp": round(lp, 5), "raw": text, "dt": round(dt, 2)}
        out.append(rec)
        print("  %-5s %-28s " % (it["ds"], os.path.basename(it["fn"])[:28]) +
              " ".join("%s=%s ok=%s lp=%s" % (v, rec[v]["xy"], rec[v]["ok"], rec[v]["lp"]) for v in variants),
              flush=True)

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"items": out}, open(args.out, "w"), ensure_ascii=False, indent=1)
    for ds in ("sspro", "ssv2"):
        sub = [x for x in out if x["ds"] == ds]
        if not sub:
            continue
        print("SUMMARY %s n=%d " % (ds, len(sub)) +
              " ".join("%s=%d/%d" % (v, sum(1 for x in sub if x[v]["ok"]), len(sub)) for v in variants),
              flush=True)
    print("saved", args.out, flush=True)


if __name__ == "__main__":
    main()