#!/usr/bin/env python3
"""UI-Venus-1.5-2B two-pass zoom evaluation against an OpenAI-compatible endpoint.

Adapted from the internal skydive eval script (eval_uivenus_zoom_vllm.py). Defaults are
relative paths and the endpoint is passed as --base-url (plus --model).

Protocol (greedy, 0-1000 coordinates, official UI-Venus prompt = prompts.UIVENUS_PROMPT):
  pass-1  full image -> point xy1 + lp1 = mean token log-probability of the answer.
  pass-2  crop centred on xy1, size zoom_ratio * W x zoom_ratio * H (clamped to the image),
          resized back to (W, H) with LANCZOS, same prompt -> xy2 in crop coordinates,
          mapped back to global coordinates (xy2_global) + lp2.
  Every valid pass-1 point gets pass-2 (unconditional), so winner-stays thresholds and
  refusal-retry can be replayed offline (analyze_combo.py / analyze_zoom_full.py) with
  zero GPU: xy1, lp1, ok1, xy2_local, xy2_global, lp2, ok2, raw1, raw2 are all saved.
  Pass --no-zoom for a pass-1-only run (e.g. the ScreenSpot-v2 single-pass baseline,
  which feeds refusal_retry.py).

The server must support greedy decoding and token log-probabilities
(logprobs=True, top_logprobs=1); vLLM's OpenAI-compatible /v1/chat/completions does.

Datasets (--dataset):
  sspro         ScreenSpot-Pro: --annotations/*.json (list of records with img_filename,
                instruction, bbox [x1,y1,x2,y2], ui_type, group, platform, application) and
                --images/.
  ssv2desktop | ssv2mobile | ssv2web | ssv2full
                ScreenSpot-v2: --ssv2-data JSON list (img_filename, instruction, bbox
                [x,y,w,h], split, data_source, data_type) and --ssv2-images/.
  json          Generic template (root README):
                [{"image": "shots/a.png", "instruction": "...", "bbox": [x1,y1,x2,y2]}, ...]
                with --data FILE; bbox is [x1,y1,x2,y2] pixels unless --bbox-xywh is given.
                Relative image paths are resolved against the JSON file's directory.

Output (--out): {"summary": {...}, "results": [per-item record, ...]}.
Example:
  python3 scripts/eval_zoom_recipe.py --base-url http://127.0.0.1:8000/v1 \\
      --model ui-venus --dataset sspro --zoom-ratio 0.40 --out runs/uivenus_sspro_zoom.json
"""
import argparse
import base64
import glob
import io
import json
import os
import random
import re
import sys
import time
import urllib.request

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from prompts import UIVENUS_PROMPT  # noqa: E402

_RESAMPLE = getattr(Image, "Resampling", Image).LANCZOS

_POINT_RE = re.compile(
    r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*"
    r"(?:,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*)?\]"
)


def chat_url(base_url):
    """Accept either a base URL (.../v1) or a full .../chat/completions URL."""
    u = base_url.rstrip("/")
    return u if u.endswith("/chat/completions") else u + "/chat/completions"


def parse_point(text):
    """First [a,b] (or centre of [a,b,c,d]) in text, else None."""
    if not text:
        return None
    for mm in _POINT_RE.finditer(text):
        if mm.group(3) is not None:
            x = (float(mm.group(1)) + float(mm.group(3))) / 2.0
            y = (float(mm.group(2)) + float(mm.group(4))) / 2.0
            return x, y
        return float(mm.group(1)), float(mm.group(2))
    return None


def crop_box(cx, cy, w, h, ratio):
    """Zoom window centred at (cx, cy) in pixels, clamped to the image; min side 32 px."""
    cw = max(32, int(round(w * ratio)))
    ch = max(32, int(round(h * ratio)))
    x1 = max(0, min(w - cw, int(round(cx - cw / 2.0))))
    y1 = max(0, min(h - ch, int(round(cy - ch / 2.0))))
    return x1, y1, x1 + cw, y1 + ch


def post_json(url, payload, timeout=300, api_key=""):
    data = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def build_messages(img_b64, instruction):
    """Official UI-Venus layout: one user turn, image first, then prompt text, no system."""
    ins = instruction[:-1] if instruction.endswith(".") else instruction
    return [
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img_b64}},
            {"type": "text", "text": UIVENUS_PROMPT.format(ins)},
        ]},
    ]


def gen_point(url, model, img, instruction, max_tokens=128, timeout=300, api_key=""):
    """One greedy call. Returns xy (0-1000 or None), raw text, mean token log-prob, usage."""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    payload = {"model": model, "messages": build_messages(b64, instruction),
               "temperature": 0.0, "max_tokens": max_tokens, "logprobs": True, "top_logprobs": 1}
    t0 = time.time()
    r = post_json(url, payload, timeout=timeout, api_key=api_key)
    dt = time.time() - t0
    ch = r["choices"][0]
    text = ch["message"]["content"] or ""
    lps = [float(t["logprob"]) for t in ((ch.get("logprobs") or {}).get("content") or [])]
    lp = float(sum(lps) / len(lps)) if lps else -0.5
    usage = r.get("usage", {})
    return {"xy": parse_point(text), "raw": text, "lp": lp, "n_lp": len(lps),
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"), "dt": dt}


def ok_of(xy, W, H, bbox, xywh):
    """Is the 0-1000 point inside the ground-truth box? bbox is xyxy, or xywh if xywh=True."""
    if xy is None or xy[0] < 0 or xy[1] < 0:
        return False
    ax = xy[0] / 1000.0 * W
    ay = xy[1] / 1000.0 * H
    if xywh:
        return (bbox[0] <= ax <= bbox[0] + bbox[2]) and (bbox[1] <= ay <= bbox[1] + bbox[3])
    return (bbox[0] <= ax <= bbox[2]) and (bbox[1] <= ay <= bbox[3])


def _load_json_dataset(args):
    if not os.path.exists(args.data):
        raise SystemExit("dataset file not found: %s (pass --data FILE)" % args.data)
    d = json.load(open(args.data, encoding="utf-8"))
    raw_items = d["items"] if isinstance(d, dict) else d
    base = os.path.dirname(os.path.abspath(args.data))
    out = []
    for i, it in enumerate(raw_items):
        fn = it.get("image") or it.get("path") or it.get("img_filename")
        if not fn:
            print("skip item without image:", i)
            continue
        path = fn if os.path.isabs(fn) else os.path.join(base, fn)
        if not os.path.exists(path) and os.path.exists(fn):
            path = fn
        out.append({"path": path, "instruction": it["instruction"], "bbox": [float(v) for v in it["bbox"]],
                    "bbox_xywh": bool(args.bbox_xywh), "id": it.get("id", i),
                    "img_filename": os.path.basename(fn),
                    "ui_type": it.get("ui_type"), "group": it.get("group"), "platform": it.get("platform"),
                    "application": it.get("application"), "split": it.get("split"),
                    "data_source": it.get("data_source") or it.get("application")})
    if args.limit and args.limit < len(out):
        out = out[: args.limit]
    return out


def load_items(args):
    if args.dataset == "sspro":
        items = []
        for p in sorted(glob.glob(os.path.join(args.annotations, "*.json"))):
            try:
                items.extend(json.load(open(p, encoding="utf-8")))
            except Exception as e:
                print("skip", p, e)
        if args.limit and args.limit < len(items):
            items = random.Random(args.seed).sample(items, args.limit)
        out = []
        for it in items:
            fn = it["img_filename"]
            path = os.path.join(args.images, fn)
            if not os.path.exists(path):
                alt = os.path.join(args.images, fn.split("/", 1)[-1])
                path = alt if os.path.exists(alt) else path
            out.append({"path": path, "instruction": it["instruction"], "bbox": [float(v) for v in it["bbox"]],
                        "bbox_xywh": False, "id": it.get("id"), "img_filename": fn,
                        "ui_type": it.get("ui_type"), "group": it.get("group"), "platform": it.get("platform"),
                        "application": it.get("application"), "split": None, "data_source": it.get("application")})
        return out
    if args.dataset == "json":
        return _load_json_dataset(args)
    data = json.load(open(args.ssv2_data, encoding="utf-8"))
    if args.dataset != "ssv2full":
        want = args.dataset.replace("ssv2", "")
        data = [x for x in data if x.get("split") == want]
    if args.limit and args.limit < len(data):
        data = data[: args.limit]
    out = []
    for it in data:
        fn = it["img_filename"]
        path = os.path.join(args.ssv2_images, fn)
        if not os.path.exists(path):
            path = os.path.join(args.ssv2_images, os.path.basename(fn))
        out.append({"path": path, "instruction": it["instruction"], "bbox": [float(v) for v in it["bbox"]],
                    "bbox_xywh": True, "id": None, "img_filename": fn,
                    "ui_type": it.get("data_type"), "group": it.get("split"), "platform": it.get("data_source"),
                    "application": it.get("data_source"), "split": it.get("split"), "data_source": it.get("data_source")})
    return out


def main():
    ap = argparse.ArgumentParser(description="UI-Venus two-pass zoom eval (pass1 + zoom pass2, offline-replayable).")
    ap.add_argument("--base-url", "--base_url", dest="base_url", default="http://127.0.0.1:8000/v1",
                    help="OpenAI-compatible base URL (default: %(default)s)")
    ap.add_argument("--model", default="ui-venus", help="served model name (default: %(default)s)")
    ap.add_argument("--api-key", "--api_key", dest="api_key", default=os.environ.get("OPENAI_API_KEY", ""),
                    help="optional bearer token (default: $OPENAI_API_KEY; not needed for a local vLLM server)")
    ap.add_argument("--dataset", default="sspro",
                    choices=["sspro", "ssv2desktop", "ssv2mobile", "ssv2web", "ssv2full", "json"])
    ap.add_argument("--annotations", default="data/sspro/annotations", help="ScreenSpot-Pro annotations dir")
    ap.add_argument("--images", default="data/sspro/images", help="ScreenSpot-Pro images dir")
    ap.add_argument("--ssv2-data", "--ssv2_data", dest="ssv2_data", default="data/ssv2/screenspot_full_v2.json")
    ap.add_argument("--ssv2-images", "--ssv2_images", dest="ssv2_images",
                    default="data/ssv2/images/screenspotv2_image")
    ap.add_argument("--data", default="data/grounding.json", help="generic dataset JSON for --dataset json")
    ap.add_argument("--bbox-xywh", "--bbox_xywh", dest="bbox_xywh", action="store_true",
                    help="generic json bboxes are [x,y,w,h] instead of [x1,y1,x2,y2]")
    ap.add_argument("--out", default="runs/eval_zoom_recipe.json")
    ap.add_argument("--zoom-ratio", "--zoom_ratio", dest="zoom_ratio", type=float, default=0.4)
    ap.add_argument("--no-zoom", "--no_zoom", dest="no_zoom", action="store_true",
                    help="skip pass-2 (pass-1 only; e.g. ScreenSpot-v2 single-pass baseline)")
    ap.add_argument("--max-tokens", "--max_tokens", dest="max_tokens", type=int, default=128)
    ap.add_argument("--timeout", type=float, default=300.0, help="per-request timeout in seconds")
    ap.add_argument("--limit", type=int, default=0, help="0 = all items; sspro samples with --seed, others take first N")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    url = chat_url(args.base_url)
    items = load_items(args)
    print("items", len(items), "dataset", args.dataset, "zoom_ratio", args.zoom_ratio,
          "url", url, "model", args.model, flush=True)
    t0 = time.time()
    res = []
    for i, it in enumerate(items):
        try:
            img = Image.open(it["path"]).convert("RGB")
        except Exception as e:
            print("img fail", it["path"], repr(e)[:80], flush=True)
            continue
        W, H = img.size
        p1 = gen_point(url, args.model, img, it["instruction"], args.max_tokens, args.timeout, args.api_key)
        xy1 = p1["xy"]
        ok1 = ok_of(xy1, W, H, it["bbox"], it["bbox_xywh"])
        rec = {"i": i, "id": it.get("id"), "img_filename": it["img_filename"], "instruction": it["instruction"],
               "ui_type": it.get("ui_type"), "group": it.get("group"), "platform": it.get("platform"),
               "application": it.get("application"), "data_source": it.get("data_source"), "split": it.get("split"),
               "bbox": it["bbox"], "bbox_xywh": it["bbox_xywh"], "img_wh": [W, H], "zoom_ratio": args.zoom_ratio,
               "xy1": xy1, "lp1": round(p1["lp"], 5), "n_lp1": p1["n_lp"], "ok1": ok1,
               "raw1": p1["raw"], "ptok1": p1["prompt_tokens"], "ctok1": p1["completion_tokens"],
               "zoomed": False, "crop": None, "xy2_local": None, "xy2_global": None,
               "lp2": None, "ok2": False, "raw2": None, "ptok2": None, "ctok2": None}
        if not args.no_zoom and xy1 is not None and xy1[0] >= 0 and xy1[1] >= 0:
            cx = xy1[0] / 1000.0 * W
            cy = xy1[1] / 1000.0 * H
            x1, y1, x2, y2 = crop_box(cx, cy, W, H, args.zoom_ratio)
            crop = img.crop((x1, y1, x2, y2))
            cw, ch = crop.size
            up = crop.resize((W, H), _RESAMPLE)
            p2 = gen_point(url, args.model, up, it["instruction"], args.max_tokens, args.timeout, args.api_key)
            rec.update({"zoomed": True, "crop": [x1, y1, x2, y2], "xy2_local": p2["xy"],
                        "lp2": round(p2["lp"], 5), "raw2": p2["raw"],
                        "ptok2": p2["prompt_tokens"], "ctok2": p2["completion_tokens"]})
            if p2["xy"] is not None and p2["xy"][0] >= 0 and p2["xy"][1] >= 0:
                lx = p2["xy"][0] / 1000.0 * cw
                ly = p2["xy"][1] / 1000.0 * ch
                gxy = [max(0.0, min(W - 1.0, x1 + lx)) / W * 1000.0,
                       max(0.0, min(H - 1.0, y1 + ly)) / H * 1000.0]
                rec["xy2_global"] = gxy
                rec["ok2"] = ok_of(gxy, W, H, it["bbox"], it["bbox_xywh"])
        res.append(rec)
        if (i + 1) % 10 == 0 or i == len(items) - 1:
            n = len(res)
            print("  %d/%d single %.4f ok2 %.4f zoomed %.2f  %.0fs (%.2fs/it)" % (
                i + 1, len(items), sum(r["ok1"] for r in res) / n, sum(r["ok2"] for r in res) / n,
                sum(1 for r in res if r["zoomed"]) / n, time.time() - t0, (time.time() - t0) / n), flush=True)

    n = len(res)

    def acc(f):
        return round(sum(1 for r in res if f(r)) / max(1, n), 4)

    s = {"model": args.model, "prompt_style": "uivenus", "dataset": args.dataset, "n": n,
         "zoom_ratio": args.zoom_ratio, "no_zoom": bool(args.no_zoom),
         "acc_single": acc(lambda r: r["ok1"]), "acc_pass2_only": acc(lambda r: r["ok2"] and r["zoomed"]),
         "zoomed_frac": round(sum(1 for r in res if r["zoomed"]) / max(1, n), 4),
         "sec": round(time.time() - t0, 1)}
    for key in ("ui_type", "group", "platform", "split"):
        vals = sorted(set(r[key] for r in res if r.get(key) is not None))
        if vals and len(vals) < 40:
            s["acc_single_by_" + key] = {
                v: round(sum(1 for r in res if r[key] == v and r["ok1"]) / max(1, sum(1 for r in res if r[key] == v)), 4)
                for v in vals}
            s["acc_pass2_by_" + key] = {
                v: round(sum(1 for r in res if r[key] == v and r["ok2"]) / max(1, sum(1 for r in res if r[key] == v)), 4)
                for v in vals}
    print("EVAL_SUMMARY " + json.dumps(s), flush=True)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"summary": s, "results": res}, open(args.out, "w"))
    print("saved", args.out, flush=True)


if __name__ == "__main__":
    main()