#!/usr/bin/env python3
"""Single-image end-to-end skydive recipe (stdlib urllib + Pillow).

Runs the UI-Venus-1.5-2B recipe against an OpenAI-compatible /v1/chat/completions endpoint
(e.g. vLLM) and prints one JSON object:

  1. pass-1  full image, official UI-Venus prompt (greedy, 0-1000 coords) -> point + lp1
             (lp = mean token log-probability of the answer).
  2. pass-2  zoom: crop centred on pass-1 of size zoom_ratio * W x zoom_ratio * H (clamped to
             the image), upscale to (W, H) with LANCZOS, same prompt -> crop point + lp2,
             mapped back to global coordinates. Winner-stays: accept the zoom point iff it
             is a valid point and lp2 - lp1 > delta (default delta = -0.10); else keep pass-1.
  3. refusal retry  if pass-1 is a refusal ([-1,-1] / no valid point), skip zoom and re-ask
             the full image with the "force" prompt (prompts.PROMPT_FORCE).

ScreenSpot-v2 uses pass-1 + refusal retry only (no zoom): pass --no-zoom there.
The server must return token log-probabilities (vLLM does with logprobs=True).

Output JSON (stdout):
  {"x": int|null, "y": int|null,         final point, 0-1000 normalised to the full image
   "pass1": [x,y]|null,                  pass-1 point, null on refusal
   "pass2": [x,y]|null,                  zoom pass-2 point in global 0-1000 coords, null if not run / refused
   "used": "pass1"|"zoom"|"retry"|"none", which answer was returned ("none" = every attempt refused)
   "retry": bool}                        true iff the force refusal-retry prompt was used

Python API: point, meta = run_recipe(base_url, model, image, instruction, ...)
  point = {"x", "y"}; meta = {"pass1", "pass2", "used", "retry"}.

Example:
  python3 scripts/run_recipe.py --base-url http://127.0.0.1:8000/v1 --model ui-venus \\
      --image screenshot.png --instruction "Click the Save button"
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
from prompts import PROMPT_FORCE, UIVENUS_PROMPT  # noqa: E402

_RESAMPLE = getattr(Image, "Resampling", Image).LANCZOS

_POINT_RE = re.compile(
    r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*"
    r"(?:,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*)?\]"
)


def chat_url(base_url):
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


def _valid(xy):
    return xy is not None and xy[0] >= 0 and xy[1] >= 0


def _norm(xy):
    return [int(round(max(0.0, min(1000.0, xy[0])))), int(round(max(0.0, min(1000.0, xy[1]))))]


def _gen(url, model, img, prompt, max_tokens=128, timeout=300.0, api_key=""):
    """One greedy chat-completions call on a PIL image; returns xy, raw text and mean token lp."""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    payload = {"model": model, "messages": [
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
            {"type": "text", "text": prompt},
        ]}], "temperature": 0.0, "max_tokens": max_tokens, "logprobs": True, "top_logprobs": 1}
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read().decode())
    ch = resp["choices"][0]
    text = ch["message"]["content"] or ""
    lps = [float(t["logprob"]) for t in ((ch.get("logprobs") or {}).get("content") or [])]
    lp = float(sum(lps) / len(lps)) if lps else -0.5
    return {"xy": parse_point(text), "raw": text, "lp": lp, "dt": time.time()}


def run_recipe(base_url, model, image, instruction, zoom_ratio=0.4, delta=-0.10, max_tokens=128,
               timeout=300.0, api_key="", no_zoom=False):
    """Run pass-1 -> zoom pass-2 (winner-stays) -> refusal retry on one image.

    image: path (str / os.PathLike) or PIL.Image. Returns (point, meta):
      point = {"x": int|None, "y": int|None}   final 0-1000 coordinates of the full image
      meta  = {"pass1", "pass2", "used", "retry"}
    """
    if isinstance(image, (str, bytes, os.PathLike)):
        img = Image.open(image).convert("RGB")
    else:
        img = image.convert("RGB")
    W, H = img.size
    url = chat_url(base_url)
    ins = instruction[:-1] if instruction.endswith(".") else instruction
    prompt = UIVENUS_PROMPT.format(ins)

    # ---- pass-1: full image
    p1 = _gen(url, model, img, prompt, max_tokens, timeout, api_key)
    xy1 = p1["xy"]
    pass1 = _norm(xy1) if _valid(xy1) else None
    pass2 = None
    retry = False

    if pass1 is None:
        # ---- refusal retry: pass-1 said infeasible / produced no valid point
        retry = True
        r = _gen(url, model, img, PROMPT_FORCE.format(ins), max_tokens, timeout, api_key)
        if _valid(r["xy"]):
            xy = _norm(r["xy"])
            point, used = {"x": xy[0], "y": xy[1]}, "retry"
        else:
            point, used = {"x": None, "y": None}, "none"
    else:
        point, used = {"x": pass1[0], "y": pass1[1]}, "pass1"
        if not no_zoom:
            # ---- pass-2: zoom crop centred on pass-1, upscaled back to (W, H)
            cx = xy1[0] / 1000.0 * W
            cy = xy1[1] / 1000.0 * H
            x1, y1, x2, y2 = crop_box(cx, cy, W, H, zoom_ratio)
            crop = img.crop((x1, y1, x2, y2))
            cw, ch = crop.size
            up = crop.resize((W, H), _RESAMPLE)
            p2 = _gen(url, model, up, prompt, max_tokens, timeout, api_key)
            if _valid(p2["xy"]):
                lx = p2["xy"][0] / 1000.0 * cw
                ly = p2["xy"][1] / 1000.0 * ch
                gx = max(0.0, min(W - 1.0, x1 + lx)) / W * 1000.0
                gy = max(0.0, min(H - 1.0, y1 + ly)) / H * 1000.0
                pass2 = _norm([gx, gy])
                # ---- winner-stays: accept zoom iff lp2 - lp1 > delta (valid point required)
                if p2["lp"] - p1["lp"] > delta:
                    point, used = {"x": pass2[0], "y": pass2[1]}, "zoom"

    return point, {"pass1": pass1, "pass2": pass2, "used": used, "retry": retry}


def main():
    ap = argparse.ArgumentParser(description="Single-image skydive recipe: pass1 -> zoom (winner-stays) -> refusal retry.")
    ap.add_argument("--base-url", "--base_url", dest="base_url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--model", default="ui-venus", help="served model name (default: %(default)s)")
    ap.add_argument("--image", required=True, help="path to a screenshot (PNG/JPG)")
    ap.add_argument("--instruction", required=True, help="grounding instruction, e.g. 'Click the Save button'")
    ap.add_argument("--zoom-ratio", "--zoom_ratio", dest="zoom_ratio", type=float, default=0.4,
                    help="zoom crop side as a fraction of image size (default: %(default)s)")
    ap.add_argument("--delta", type=float, default=-0.10,
                    help="winner-stays threshold: accept zoom iff lp2 - lp1 > delta (default: %(default)s)")
    ap.add_argument("--no-zoom", "--no_zoom", dest="no_zoom", action="store_true",
                    help="skip pass-2 (ScreenSpot-v2 recipe = pass-1 + refusal retry only)")
    ap.add_argument("--max-tokens", "--max_tokens", dest="max_tokens", type=int, default=128)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--api-key", "--api_key", dest="api_key", default=os.environ.get("OPENAI_API_KEY", ""),
                    help="optional bearer token (default: $OPENAI_API_KEY; not needed for a local vLLM server)")
    args = ap.parse_args()

    try:
        point, meta = run_recipe(args.base_url, args.model, args.image, args.instruction,
                                 zoom_ratio=args.zoom_ratio, delta=args.delta, max_tokens=args.max_tokens,
                                 timeout=args.timeout, api_key=args.api_key, no_zoom=args.no_zoom)
    except Exception as e:
        sys.exit("run_recipe failed: %r" % (e,))
    out = {"x": point["x"], "y": point["y"], "pass1": meta["pass1"], "pass2": meta["pass2"],
           "used": meta["used"], "retry": meta["retry"]}
    print(json.dumps(out))


if __name__ == "__main__":
    main()