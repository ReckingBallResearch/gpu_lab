"""Together: several answers at the same moment, as agents or a household would ask. What each one gets, and what the card
gives in all."""

from __future__ import annotations

import asyncio
import time

from . import Bench, middle

NAME = "Together"
WHAT = "Several requests at once"
AT_ONCE = (1, 2, 4, 8)
WRITE = 256
TOPICS = ("bridges", "beekeeping", "tides", "clockmaking", "volcanoes", "bread", "lighthouses", "maps")


def plan(options: dict, context: int | None = None) -> int:
    return len(options.get("at_once") or AT_ONCE)


async def run(bench: Bench, options: dict) -> dict:
    rows = []
    for n in options.get("at_once") or AT_ONCE:
        bench.say(f"{n} at once" if n > 1 else "One alone")
        start = time.perf_counter()
        replies = await asyncio.gather(*(
            bench.ask(f"{bench.fresh()}Write at least 400 words about {TOPICS[i % len(TOPICS)]}.", max_tokens=WRITE, seed=i + 1)
            for i in range(n)))
        took = time.perf_counter() - start
        wrote = sum(r.reply_tokens or 0 for r in replies)
        rows.append({"at_once": n, "all": round(wrote / took, 1) if wrote else None,
                     "each": round(middle([r.write_tok_s for r in replies]) or 0, 1) or None,
                     "first_s": round(max(r.first_s or 0 for r in replies), 2)})
        bench.step()
    return {"rows": rows}


def headline(result: dict) -> dict:
    return {"best": max((r["all"] or 0 for r in result["rows"]), default=0) or None}
