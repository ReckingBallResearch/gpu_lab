"""Published benchmarks (benchmarks.py fetches them), asked and marked the same way for every model."""

from __future__ import annotations

from ..checks import given, passed
from . import Bench
from .exam import KEPT, ROOM

NAME = "Benchmarks"
WHAT = "Published tests, fetched from the web"


def plan(options: dict, context: int | None = None) -> int:
    return sum(b["count"] for b in options["benchmarks"])


async def run(bench: Bench, options: dict) -> dict:
    out = {}
    for one in options["benchmarks"]:
        asked, answers = bench.questions(one["id"], one["count"]), []
        for i, q in enumerate(asked):
            bench.say(f"{one['name']}, {i + 1} of {len(asked)}")
            reply = await bench.ask(q["prompt"], max_tokens=max(ROOM[bench.thinking], q.get("room", 0)), seed=1)
            answers.append({"id": q["id"], "right": all(passed(c, reply.text) for c in q["checks"]),
                            "said": (given(reply.text) or "")[:200], "text": reply.text[:KEPT],
                            "cut": reply.finish == "length", "tokens": reply.reply_tokens})
            bench.step()
        out[one["id"]] = {"name": one["name"], "seed": one["seed"], "answers": answers}
    return {"sets": out}


def headline(result: dict) -> dict:
    return {id: {"name": s["name"], "right": sum(a["right"] for a in s["answers"]), "asked": len(s["answers"]),
                 "pct": round(100 * sum(a["right"] for a in s["answers"]) / len(s["answers"]), 1) if s["answers"] else None,
                 "cut": sum(a["cut"] for a in s["answers"])} for id, s in result["sets"].items()}
