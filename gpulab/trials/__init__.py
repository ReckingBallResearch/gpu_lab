"""The tests a model can be put through. Each is a module with NAME, WHAT, `plan(options)` (how many steps) and
`run(bench, options)`, which returns plain data to keep. Every model gets exactly the same questions, so two runs can be
compared question by question (compare.py)."""

from __future__ import annotations

import random
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field

from ..engine import Engine, Reply

WORDS = {
    "who": ("The keeper", "A mapmaker", "The miller", "An old sailor", "The archivist", "A stonecutter", "The clockmaker"),
    "did": ("counted", "painted", "measured", "repaired", "described", "carried", "catalogued", "sorted"),
    "what": ("the lanterns", "seven barrels", "the north wall", "a ledger of tides", "the copper pipes", "the quarry carts"),
    "when": ("before dawn", "after the storm", "on the third day", "while the kettle cooled", "at the turn of the tide"),
    "how": ("slowly", "with great care", "without a word", "twice over", "by candlelight", "as the bells rang"),
}


@dataclass
class Bench:
    """One model on one machine, being tested."""

    engine: Engine
    model: str
    context: int
    thinking: str = "off"
    say: Callable[[str], None] = lambda note: None
    step: Callable[[], None] = lambda: None
    questions: Callable[[str, int], list[dict]] = lambda id, count: []
    """A fetched benchmark's questions (benchmarks.py)."""
    voice: dict | None = None
    """The assistant the model is asked to be (voices.py), in a custom test."""
    chars_per_token: float = 4.6
    nonce: random.Random = field(default_factory=random.Random)

    async def ask(self, prompt: str | list[dict], **kwargs) -> Reply:
        messages = [{"role": "user", "content": prompt}] if isinstance(prompt, str) else prompt
        kwargs.setdefault("thinking", self.thinking)
        return await self.engine.ask(self.model, messages, **kwargs)

    def fresh(self) -> str:
        """The first words of a timed prompt, new each time: a server that remembers how a prompt began would
        otherwise skip reading it, and look faster than it is."""
        return f"[{self.nonce.getrandbits(48):012x}] "

    def filler(self, tokens: int) -> str:
        """Plain sentences of about `tokens` tokens, going by what this model's tokenizer has made of the last ones."""
        out, size, want = [], 0, tokens * self.chars_per_token
        while size < want:
            sentence = " ".join(self.nonce.choice(WORDS[k]) for k in ("who", "did", "what", "when", "how")) + "."
            out.append(sentence)
            size += len(sentence) + 1
        return " ".join(out)

    def learn(self, prompt: str, reply: Reply) -> None:
        if reply.prompt_tokens and len(prompt) > 2000:
            self.chars_per_token = max(1.0, len(prompt) / reply.prompt_tokens)


def middle(values) -> float | None:
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def spread(values, places: int = 1) -> dict | None:
    """The median with the lowest and highest seen, and how many: a single number hides how much it moves."""
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"mid": round(statistics.median(values), places), "low": round(min(values), places),
            "high": round(max(values), places), "n": len(values)}


def registry() -> dict:
    """The standard tests: the lab's own, with raw numbers for any model."""
    from . import drift, exam, recall, speed, together, tools
    return {m.__name__.rsplit(".", 1)[-1]: m for m in (speed, exam, drift, recall, tools, together)}


def everything() -> dict:
    """The standard tests, and those that need something chosen first: a benchmark or a prompt of your own."""
    from . import benchmarks, custom
    return registry() | {"benchmarks": benchmarks, "custom": custom}
