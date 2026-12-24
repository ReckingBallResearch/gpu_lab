"""Drift: how long a smaller build says word for word what a bigger one says.

Each model answers the same prompts with no randomness, and its tokens are kept. Two builds of one model start out
identical and part where rounding first changes a choice; the later that is, the less the smaller build lost. It needs no
right answers, only a build to measure from (compare.py picks it), and it means nothing between different models.
It is not KLD: for that, `basalt-bench --quality` scores a pack against the original's own probabilities.
"""

from __future__ import annotations

import re

from . import Bench

NAME = "Drift"
WHAT = "How long two builds of a model stay word for word the same"
WRITE = 200
PROMPTS = (
    "Explain how a tide works to a ten-year-old.",
    "What are three good reasons to repair a bicycle rather than replace it?",
    "Write a polite email asking a landlord to fix a leaking tap.",
    "Describe how bread rises, step by step.",
    "What should I check before buying a used car?",
    "Summarize how a bill becomes a law in the United States.",
    "Write a Python function that merges two sorted lists, with a docstring.",
    "Write a SQL query for the five customers who spent the most last month, from tables customers and orders.",
    "Write a JavaScript function that debounces another function, and say when to use it.",
    "What does this do, and what's wrong with it? def f(x, seen=[]): seen.append(x); return seen",
    "A train leaves at 9:40 and arrives at 13:05 with two stops of 12 minutes. How long was it moving? Show the steps.",
    "I have 7 boxes of 24 pencils and give away 59. How many full boxes of 12 can I pack? Show the steps.",
    "Is 221 a prime number? Show how you know.",
    "Compare renting and buying a home for someone who moves every three years.",
    "Escribe un párrafo corto sobre la vida en un faro.",
    "Explique en français pourquoi le ciel est bleu, en trois phrases.",
    "Write the opening paragraph of a mystery set in a quarry.",
    "Write a four-line poem about basalt columns.",
    "List the planets in order from the Sun, with one fact about each.",
    "Give me a week of simple dinners for two people, no meat.",
    "What is the difference between a virus and a bacterium?",
    "Explain recursion with an example that isn't factorial.",
    "Turn this into a table: Ana 34 Lima, Bo 28 Oslo, Cleo 41 Cairo.",
    "What happened at the Battle of Hastings, and why did it matter?",
)


def plan(options: dict, context: int | None = None) -> int:
    return len(PROMPTS)


async def run(bench: Bench, options: dict) -> dict:
    kept = []
    for i, prompt in enumerate(PROMPTS):
        bench.say(f"Answer {i + 1} of {len(PROMPTS)}")
        reply = await bench.ask(prompt, max_tokens=WRITE, logprobs=True, seed=1, thinking="off")
        tokens = [t[0] for t in reply.tokens] if reply.tokens and not reply.thought else \
            re.findall(r"\s*\S+", reply.text)
        kept.append(tokens)
        bench.step()
    return {"unit": "tokens" if reply.tokens else "words", "answers": kept}


def headline(result: dict) -> dict:
    return {"kept": len(result["answers"])}
