"""What goes where when a model is loaded on a card: an estimate to choose by, before a run measures it.

A pack has a part its maker cuts to size (the experts of a mixture-of-experts model, or a dense model's weights) and a
part that is the same in every size. On the card go the fixed part, the context (KV cache) and as much of the cut part
as is left room for. Experts that don't fit run from system RAM, slower; a dense model that doesn't fit doesn't run.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib.resources import files

GIB = 1 << 30
MARGIN_GIB = 0.3  # kept free: the desktop and the engine's own headroom
ENGINE_GIB = 1.0  # allowed for the engine when a family's own figure isn't known
OFF_CARD = ("tokenizer/", "vision/", "meta", "experts.layout", "stq.layout")
KV = ("nvfp4", "int8", "fp8", "fp16")


@cache
def catalog() -> dict:
    return json.loads(files("gpulab").joinpath("data/catalog.json").read_text("utf-8"))


def family_of(file: str) -> dict | None:
    name = file.rsplit("/", 1)[-1]
    return next((f for f in catalog()["families"] if re.search(f["match"], name, re.IGNORECASE)), None)


def known(file: str) -> dict | None:
    name = file.rsplit("/", 1)[-1]
    return next((p for p in catalog()["packs"] if p["file"] == name), None)


def split(file: str, sections: dict[str, int], total: int) -> dict:
    """The pack's fixed and cut parts in GiB, and how sure that is: `documented` from its engine's own figures,
    `rough` from its section sizes alone."""
    family = family_of(file)
    entry = known(file)
    cut = (sections.get(family["cut"]) if family else None) or (entry or {}).get("cut_bytes")
    if family and cut:
        kv = family["kv_kib"]
        return {"family": family["id"], "fixed": family["fixed_gib"], "cut": cut / GIB, "spills": family["spills"],
                "kv_kib": kv, "sure": "documented", "max_context": family["max_context"],
                "notes": [family["fixed_note"], family["kv_note"], family["disk_note"]]}
    experts = sections.get("experts", 0)
    rest = sum(size for name, size in sections.items() if name != "experts" and not name.startswith(OFF_CARD))
    if "dflash2" in sections:  # one drafter is loaded, not both
        rest -= sum(size for name, size in sections.items() if name.startswith("mtp/"))
    body = experts or rest or total
    fixed = (rest if experts else 0) / GIB + ENGINE_GIB
    return {"family": None, "fixed": fixed, "cut": body / GIB, "spills": bool(experts), "kv_kib": {}, "sure": "rough",
            "max_context": None,
            "notes": ["GPU Lab has no figures for this model, so everything in the file but its experts, tokenizer and "
                      "image encoder is counted as on the card, plus 1 GiB for the engine.",
                      "The context isn't counted: its size per token isn't known here."]}


def fit(parts: dict, card_gib: float, context: int, kv: str) -> dict:
    """The parts laid on a card: fixed, context, the cut part on the card, what spills, and what's free (GiB)."""
    context = min(context, parts["max_context"] or context)
    rate = parts["kv_kib"].get(kv)
    used_kv = kv if rate else next((k for k in ("int8", "fp16") if k in parts["kv_kib"]), None)
    rate = rate or parts["kv_kib"].get(used_kv, 0.0)
    held = context * rate / (1 << 20)
    room = card_gib - MARGIN_GIB - parts["fixed"] - held
    on_card = max(0.0, min(parts["cut"], room))
    spill = parts["cut"] - on_card
    if room < 0 or (spill > 0.005 and not parts["spills"]):
        verdict = "no"
    else:
        verdict = "fits" if spill <= 0.005 else "spills"
    need = parts["fixed"] + held + parts["cut"] + MARGIN_GIB
    return {"verdict": verdict, "fixed": round(parts["fixed"], 2), "context": round(held, 2),
            "cut": round(on_card, 2), "spill": round(max(0.0, spill), 2),
            "free": round(max(0.0, card_gib - parts["fixed"] - held - on_card), 2), "need": round(need, 2),
            "tokens": context, "kv": used_kv, "sure": parts["sure"], "notes": parts["notes"]}


def longest(parts: dict, card_gib: float, kv: str) -> int | None:
    """The longest context with the whole model on the card, to the nearest 1,024 under; None if not known."""
    rate = parts["kv_kib"].get(kv)
    if not rate:
        return None
    room = card_gib - MARGIN_GIB - parts["fixed"] - parts["cut"]
    return min(parts["max_context"], max(0, int(room * (1 << 20) / rate) // 1024 * 1024))
