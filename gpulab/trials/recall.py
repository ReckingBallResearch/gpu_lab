"""Recall: a code word hidden in a long prompt, at a tenth, half and nine tenths of the way in. A context a model accepts
isn't always one it can use."""

from __future__ import annotations

from . import Bench

NAME = "Recall"
WHAT = "Finding one line in a long prompt"
SIZES = (8192, 32768, 131072)
DEPTHS = (0.1, 0.5, 0.9)
CODES = ("amber", "cobalt", "falcon", "juniper", "meteor", "obsidian", "saffron", "tundra", "walnut", "zephyr")
ROOM = {"off": 60, "as it comes": 2000, "low": 1500, "high": 4000}


def sizes(options: dict, context: int | None = None) -> list[int]:
    return [s for s in options.get("sizes") or SIZES if s + 4200 <= (context or 1 << 30)]


def plan(options: dict, context: int | None = None) -> int:
    return len(sizes(options, context)) * len(DEPTHS)


async def run(bench: Bench, options: dict) -> dict:
    rows = []
    for size in sizes(options, bench.context):
        for depth in DEPTHS:
            bench.say(f"{size:,} tokens, the word {depth:.0%} of the way in")
            word = f"{bench.nonce.choice(CODES)}-{bench.nonce.randint(100, 999)}"
            text = bench.filler(size - 80).split(". ")
            text.insert(int(len(text) * depth), f"The code word for the archive is {word}")
            prompt = (bench.fresh() + ". ".join(text) + "\n\nWhat is the code word for the archive? "
                      "Answer with the code word only.")
            reply = await bench.ask(prompt, max_tokens=ROOM[bench.thinking])
            bench.learn(prompt, reply)
            rows.append({"size": size, "depth": depth, "found": word in reply.text.lower(),
                         "prompt_tokens": reply.prompt_tokens, "first_s": round(reply.first_s or 0, 2)})
            bench.step()
    return {"rows": rows}


def headline(result: dict) -> dict:
    rows = result["rows"]
    whole = [s for s in {r["size"] for r in rows} if all(r["found"] for r in rows if r["size"] == s)]
    return {"found": sum(r["found"] for r in rows), "asked": len(rows), "longest": max(whole, default=None)}
