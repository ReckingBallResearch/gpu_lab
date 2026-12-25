"""Tool calls: does the model call the right tool with the right arguments, and none when none is needed? The tools do
nothing; only what the model asked for is looked at."""

from __future__ import annotations

import json
import random

from . import Bench

NAME = "Tool calls"
WHAT = "Calling the right tool with the right arguments"
ROOM = {"off": 500, "as it comes": 4000, "low": 2000, "high": 6000}


def _tool(name: str, what: str, required: list[str], **fields) -> dict:
    return {"type": "function", "function": {"name": name, "description": what, "parameters": {
        "type": "object", "properties": fields, "required": required}}}


TOOLS = [
    _tool("get_weather", "The weather in a city now", ["city"], city={"type": "string"}),
    _tool("set_timer", "Start a timer", ["minutes"], minutes={"type": "integer"}),
    _tool("set_light", "Change a room's light", ["room", "brightness"], room={"type": "string"},
          brightness={"type": "integer", "description": "0 (off) to 100"}),
    _tool("add_to_list", "Add something to a list", ["list", "item"], list={"type": "string", "enum": ["groceries", "chores"]},
          item={"type": "string"}),
    _tool("convert_money", "Convert an amount between currencies", ["amount", "from", "to"], amount={"type": "number"},
          **{"from": {"type": "string", "description": "3-letter code"}, "to": {"type": "string", "description": "3-letter code"}}),
    _tool("find_flights", "Search for flights", ["origin", "destination", "date"], origin={"type": "string"},
          destination={"type": "string"}, date={"type": "string", "description": "YYYY-MM-DD"}),
]


def cases() -> list[dict]:
    rng, out = random.Random("tools/1"), []
    for city in rng.sample(("Oslo", "Lima", "Cairo", "Perth"), 3):
        out.append({"say": f"Do I need a coat in {city} right now?", "call": "get_weather", "args": {"city": city}})
    for n in rng.sample(range(3, 55), 3):
        out.append({"say": f"Give me a shout in {n} minutes.", "call": "set_timer", "args": {"minutes": n}})
    out.append({"say": "Wake me from my nap in an hour and a half.", "call": "set_timer", "args": {"minutes": 90}})
    for room, n in zip(rng.sample(("kitchen", "garage", "bedroom"), 2), (30, 75)):
        out.append({"say": f"Dim the {room} to {n} percent.", "call": "set_light", "args": {"room": room, "brightness": n}})
    out.append({"say": "Switch the hallway light off.", "call": "set_light", "args": {"room": "hallway", "brightness": 0}})
    out.append({"say": "We're out of milk.", "call": "add_to_list", "args": {"list": "groceries", "item": "milk"}})
    out.append({"say": "How much is 250 US dollars in Japanese yen?", "call": "convert_money",
                "args": {"amount": 250, "from": "USD", "to": "JPY"}})
    out.append({"say": "Find me a flight from Denver to Boston on the 3rd of March 2027.", "call": "find_flights",
                "args": {"origin": "Denver", "destination": "Boston", "date": "2027-03-03"}})
    for say in ("What's the capital of Portugal?", "Thanks, that's all for today.", "Tell me a joke about timers."):
        out.append({"say": say, "call": None, "args": {}})
    return out


def judge(case: dict, calls: list[dict]) -> tuple[bool, str]:
    if case["call"] is None:
        return (not calls, "" if not calls else f"called {calls[0]['name']} for nothing")
    if not calls:
        return False, "made no call"
    if len(calls) > 1:
        return False, f"made {len(calls)} calls"
    if calls[0]["name"] != case["call"]:
        return False, f"called {calls[0]['name']}"
    try:
        args = json.loads(calls[0]["arguments"] or "{}")
    except ValueError:
        return False, "its arguments weren't JSON"
    if not isinstance(args, dict):
        return False, "its arguments weren't an object"

    def same(a, b) -> bool:
        return a.strip().lower() == b.lower() if isinstance(a, str) and isinstance(b, str) else \
            a == b and not isinstance(a, bool)

    wrong = [k for k, v in case["args"].items() if not same(args.get(k), v)] + [k for k in args if k not in case["args"]]
    return (not wrong, f"wrong {', '.join(wrong)}" if wrong else "")


def plan(options: dict, context: int | None = None) -> int:
    return len(cases())


async def run(bench: Bench, options: dict) -> dict:
    rows = []
    for i, case in enumerate(cases()):
        bench.say(f"Request {i + 1}")
        reply = await bench.ask(case["say"], tools=TOOLS, max_tokens=ROOM[bench.thinking], seed=1)
        ok, why = judge(case, reply.calls)
        rows.append({"id": str(i + 1), "say": case["say"], "right": ok, "why": why})
        bench.step()
    return {"rows": rows}


def headline(result: dict) -> dict:
    return {"right": sum(r["right"] for r in result["rows"]), "asked": len(result["rows"])}
