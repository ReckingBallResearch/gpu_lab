"""A prompt of the owner's own, given to each model the same way."""

from __future__ import annotations

from .. import custom, voices
from ..checks import passed
from . import Bench, middle

NAME = "Custom"
WHAT = "A prompt of your own"


def plan(options: dict, context: int | None = None) -> int:
    return options["custom"]["tries"]


def kept(reply, used: list[str], checks: list[dict]) -> dict:
    """An answer as it's kept, here and in a SydeBy match."""
    return {"text": reply.text, "passed": [passed(c, reply.text, used) for c in checks], "used": used,
            "thought": len(reply.thought), "tokens": reply.reply_tokens, "cut": reply.finish == "length",
            "write": round(reply.write_tok_s, 1) if reply.write_tok_s else None,
            "first_s": round(reply.first_s, 2) if reply.first_s is not None else None, "seconds": round(reply.seconds, 1)}


async def run(bench: Bench, options: dict) -> dict:
    test, answers = options["custom"], []
    for i in range(test["tries"]):
        bench.say("Writing" if test["tries"] == 1 else f"Writing, {i + 1} of {test['tries']}")
        reply, used = await voices.converse(bench.engine, bench.model, custom.messages(test), bench.voice, max_tokens=test["room"],
                                            seed=i + 1, temperature=test["temperature"], thinking=test["thinking"])
        answers.append(kept(reply, used, test["checks"]))
        bench.step()
    return {"mark": custom.mark(test, voices.mark(bench.voice)), "voice": bench.voice["name"] if bench.voice else "", "test": test,
            "answers": answers}


def headline(result: dict) -> dict:
    ticks = [p for a in result["answers"] for p in a["passed"]]
    return {"name": result["test"]["name"], "passed": sum(ticks), "asked": len(ticks), "tries": len(result["answers"]),
            "write": middle([a["write"] for a in result["answers"]])}
