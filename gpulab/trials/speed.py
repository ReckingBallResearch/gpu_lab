"""Speed: how fast a model reads a prompt and writes an answer.

Writing speed depends on what's being written. Engines that draft ahead (DFlash, MTP) guess code far better than prose, so
one figure would mislead: conversation, code and a story are timed apart. Then the same story is asked for after longer
and longer prompts, since a longer context takes card memory from the model.
"""

from __future__ import annotations

from . import Bench, middle, spread

NAME = "Speed"
WHAT = "Tokens a second, by kind of writing and by context"
KINDS = {
    "conversation": "I'm thinking of keeping bees in a small back garden. Talk me through what the first year is like, "
                    "month by month, as you would to a friend. Take your time: at least 600 words.",
    "code": "Write a complete Python module for a library's loans: dataclasses for books, members and loans, a class that "
            "lends, returns and renews with due dates, fines for late returns, and a unittest for each method. Code only.",
    "story": "Write a story of at least 700 words about a lighthouse keeper who finds a door in the rock below the light.",
}
SIZES = (2048, 8192, 32768, 131072)
WRITE = 400


def sizes(options: dict, context: int | None = None) -> list[int]:
    top = context or 1 << 30
    return [s for s in options.get("sizes") or SIZES if s + WRITE + 200 <= top]


def plan(options: dict, context: int | None = None) -> int:
    reps = options.get("reps", 3)
    return 1 + len(KINDS) * reps + sum(reps if s <= 32768 else 1 for s in sizes(options, context))


async def run(bench: Bench, options: dict) -> dict:
    reps = options.get("reps", 3)
    bench.say("Warming up")
    await bench.ask(bench.fresh() + "Say hello.", max_tokens=16)  # the first request after a load is never typical
    bench.step()
    kinds, clock = {}, set()
    for kind, prompt in KINDS.items():
        replies = []
        for i in range(reps):
            bench.say(f"Writing {kind}, {i + 1} of {reps}")
            replies.append(await bench.ask(bench.fresh() + prompt, max_tokens=WRITE, seed=i + 1))
            bench.step()
        clock |= {r.clock for r in replies}
        kinds[kind] = {"write": spread([r.write_tok_s for r in replies]),
                       "first_s": spread([r.first_s for r in replies], 3)}
    ladder = []
    for size in sizes(options, bench.context):
        rows = []
        for i in range(reps if size <= 32768 else 1):
            bench.say(f"Reading {size:,} tokens")
            ask = "\n\nThat was only filler. " + KINDS["story"]
            prompt = bench.fresh() + bench.filler(size - 60) + ask
            reply = await bench.ask(prompt, max_tokens=WRITE, seed=i + 1)
            bench.learn(prompt, reply)
            rows.append(reply)
            bench.step()
        ladder.append({"size": size, "prompt_tokens": middle([r.prompt_tokens for r in rows]),
                       "read": spread([r.read_tok_s for r in rows], 0), "write": spread([r.write_tok_s for r in rows]),
                       "first_s": spread([r.first_s for r in rows], 2)})
    return {"kinds": kinds, "ladder": ladder, "clock": "engine" if clock == {"engine"} else "lab"}


def headline(result: dict) -> dict:
    return {"write": (result["kinds"]["conversation"]["write"] or {}).get("mid"),
            "first_s": (result["kinds"]["conversation"]["first_s"] or {}).get("mid"),
            "read": max(((r["read"] or {}).get("mid") or 0 for r in result["ladder"]), default=0) or None}
