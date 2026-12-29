"""Read-only, editable examples for the engines that the existing TEE planner understands.

A row describes the route, never a live model or blanket approval. Importing
this module must not boot a service, inspect user folders or touch the GPU.
"""
from __future__ import annotations

import sys

from scaffold.gateway import creator

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_PROMPTS = {
    "sdxl-base-1.0": "Use SDXL 512 by 512 12 steps: A ceramic owl on a sunlit library shelf",
    "juggernaut-xl": "Juggernaut XL 512 by 512 12 steps: A copper kettle in a mountain cabin",
    "ltx-2.5-22b-dev-int8": "LTX 2.5 512 by 320 17 frames 10 steps: A blue rose opening in soft light",
    "ace-step-1.5-turbo": "ACE-Step ten seconds: Original instrumental with soft drums and warm strings",
    "triposr": "Turn this photo into a 3D model with TripoSR",
    "voicebox-kokoro-82m": "Read aloud with Kokoro: A new rose opens at sunrise.",
    "tesseract-5.4-eng": "Extract the text from this picture using Tesseract",
    "qwen3.5-4b": "Qwen 3.5 4B: What does the sign say?",
    "gemma-4-e4b-it-qat": "Gemma 4 E4B: Describe the main subject in two sentences.",
    "gemma-4-26b-a4b-it-qat": "Gemma 4 26B: Which colors and shapes appear in this picture?",
    "qwen3-reranker-0.6b": "Reranker: Which fruit is yellow? | A ripe banana | A green apple",
}


def creator_engines():
    rows = []
    for engine, (kind, name, action) in creator.ENGINES.items():
        needs_image = kind in ("mesh", "vision", "ocr")
        blocked = creator.blocked_reason(engine)
        checks = ["Files and resources are checked again at run time."]
        if kind == "vision":
            checks.append(creator.VISION_NOTICE)
        if engine in creator.CARD_MIB:
            checks.append(creator.CARD_NOTICE)
        if kind == "mesh":
            checks.append("CPU reconstruction may take several minutes.")
        if kind == "rerank" and sys.platform == "linux":
            checks.append("On-device CPU. Two to sixteen passages, 512 tokens per query and passage pair, 2,048 tokens total.")
        if kind == "video":
            checks.append("The clip is silent.")
        rows.append({
            "id": engine, "family": "Creator engines", "engine": True,
            "capability": name, "aliases": [kind, action],
            "input": "one selected PNG, JPEG or WebP" if needs_image else "text",
            "output": action + " · " + creator.TYPES[kind][1:].upper(),
            "availability": "blocked" if blocked else "check_on_run",
            "blocked_reason": blocked,
            "limits": " ".join(checks),
            "prompt": None if blocked else _PROMPTS[engine],
        })
    return rows
