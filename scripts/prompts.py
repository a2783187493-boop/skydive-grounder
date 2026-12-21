#!/usr/bin/env python3
"""Prompt constants for the skydive-grounder recipe (verbatim copies, pure constants).

Provenance
----------
UIVENUS_PROMPT
    Official grounding prompt from inclusionAI/UI-Venus-1.5 (eval_screenspot_pro.py,
    Apache-2.0). Used verbatim for UI-Venus-1.5-2B pass-1 (full image) and pass-2 (zoom crop).
PROMPT_NOINF / PROMPT_FORCE
    Refusal-retry variants of the same prompt:
      * ``noinf`` drops the ``[-1,-1]`` escape hatch;
      * ``force`` additionally asserts "The target is visible in the image.".
    ``force`` is the variant used by the headline recipe (refusal retry recovers 7/18 refused
    ScreenSpot-Pro items and 7/8 refused ScreenSpot-v2 items). ``noinf`` is kept for ablation.
SOLFAN_SYSTEM_PROMPT / SOLFAN_USER_TEMPLATE
    Deploy prompt for Solfan v1 = Solfanbtc/Holo-3.1-0.8B-v1 (Apache-2.0) + the Holo
    grounder system prompt ("holo-optimise"), used for the 0.8B confidence-gated zoom recipe.

Conventions
-----------
* UI-Venus prompts take a single ``{}`` placeholder (the instruction; pass it with a trailing
  full stop stripped, as in the official eval). Solfan's user template takes ``{instruction}``.
* All models return coordinates normalised to 0-1000 with (0, 0) at the top-left corner.
* UI-Venus answers with ``[x,y]`` (or ``[-1,-1]`` when it judges the task infeasible);
  Solfan answers with a JSON object ``{"x": int, "y": int}``.
"""

UIVENUS_PROMPT = (
    "Output the center point of the position corresponding to the following instruction: \n{}. "
    "\n\nThe output should just be the coordinates of a point, in the format [x,y]. "
    "Additionally, if the task is infeasible (e.g., the task is not related to the image), "
    "the output should be [-1,-1]."
)

# Same prompt without the [-1,-1] escape hatch (ablation variant).
PROMPT_NOINF = (
    "Output the center point of the position corresponding to the following instruction: \n{}. "
    "\n\nThe output should just be the coordinates of a point, in the format [x,y]."
)

# "force" variant used by the deployable recipe: tells the model the target is visible.
PROMPT_FORCE = (
    "Output the center point of the position corresponding to the following instruction: \n{}. "
    "\n\nThe target is visible in the image. The output should just be the coordinates of a point, "
    "in the format [x,y]."
)

PROMPTS = {"noinf": PROMPT_NOINF, "force": PROMPT_FORCE}

SOLFAN_SYSTEM_PROMPT = (
    "You are Holo, a GUI grounding agent for computer-use automation. "
    "Given a screenshot and an instruction, locate the exact UI element to click. "
    "Return ONLY a JSON object {\"x\": int, \"y\": int} where x and y are integers "
    "in [0, 1000] normalized to the image with (0, 0) at the top-left corner."
)

SOLFAN_USER_TEMPLATE = "Locate the UI element for: {instruction}"

__all__ = [
    "UIVENUS_PROMPT",
    "PROMPT_NOINF",
    "PROMPT_FORCE",
    "PROMPTS",
    "SOLFAN_SYSTEM_PROMPT",
    "SOLFAN_USER_TEMPLATE",
]