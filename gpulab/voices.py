"""A voice: an assistant's own instructions, its tools and some questions for it, so models can be compared at being that
assistant. It's a file somebody writes or exports, kept on this computer only.

Its tools are never run. When a model calls one, the lab hands back the stand-in result the voice gives for it, so what
comes after ("Kitchen's off.") can be compared too, and nothing real is touched.
"""

from __future__ import annotations

import hashlib
import json
import re
from importlib.resources import files

from .checks import checks
from .engine import Engine, Reply

FORMAT = "gpulab-voice/1"
TURNS = 6
"""Times it may go back to a voice's tools before it has to answer."""
TOOL_TURNS = 16
"""The same for real tools, which take more steps."""
MOST = {"system": 200_000, "note": 20_000, "result": 20_000, "say": 20_000}


def _text(value, name: str, most: int) -> str:
    if value is not None and not isinstance(value, str) or len(value or "") > most:
        raise ValueError(f"a voice's {name} is text, up to {most:,} characters")
    return (value or "").strip()


def voice(raw: dict) -> dict:
    """A voice as it's kept, or ValueError saying what's wrong with the file."""
    if not isinstance(raw, dict) or raw.get("format", FORMAT) != FORMAT:
        raise ValueError(f"that isn't a voice ({FORMAT})")
    name, system = _text(raw.get("name"), "name", 60), _text(raw.get("system"), "instructions", MOST["system"])
    if not name or not system:
        raise ValueError("a voice needs a name and its instructions")
    tools, results = raw.get("tools") or [], raw.get("results") or {}
    if not isinstance(tools, list) or len(tools) > 200 or not isinstance(results, dict):
        raise ValueError("a voice's tools are a list, and its results pair a tool's name with what it gives back")
    kept = []
    for tool in tools:
        made = tool.get("function") if isinstance(tool, dict) else None
        if not isinstance(made, dict) or not re.fullmatch(r"[\w.-]{1,64}", str(made.get("name") or "")):
            raise ValueError("each tool is {\"type\": \"function\", \"function\": {\"name\": ...}}")
        kept.append({"type": "function", "function": {k: made[k] for k in ("name", "description", "parameters") if k in made}})
    asked = []
    for q in raw.get("questions") or []:
        if not isinstance(q, dict) or not _text(q.get("say"), "question", MOST["say"]):
            raise ValueError("each of a voice's questions has what to say")
        say = q["say"].strip()
        asked.append({"name": _text(q.get("name"), "question's name", 120) or say[:60], "say": say, "checks": checks(q.get("checks"))})
    if len(asked) > 100:
        raise ValueError("a voice has up to 100 questions")
    return {"format": FORMAT, "name": name, "system": system, "note": _text(raw.get("note"), "note", MOST["note"]),
            "tools": kept, "results": {str(k)[:64]: _text(v, "result", MOST["result"]) for k, v in results.items()}, "questions": asked}


def example() -> dict:
    """A made-up guesthouse's voice: how a file looks, and something to try."""
    return voice(json.loads(files("gpulab").joinpath("data/voice-example.json").read_text("utf-8")))


def mark(one: dict | None) -> str:
    """The same for the same voice: a changed one isn't compared with what it was."""
    return hashlib.sha256(json.dumps({k: one[k] for k in ("system", "note", "tools", "results")}, sort_keys=True)
                          .encode()).hexdigest()[:12] if one else ""


def brief(id: int, one: dict) -> dict:
    return {"id": id, "name": one["name"], "tools": len(one["tools"]), "questions": one["questions"], "words": len(one["system"].split())}


def speak(messages: list[dict], one: dict | None) -> list[dict]:
    """The messages as that assistant gets them: its instructions first (a prompt's own follow them), and its note before
    what's said."""
    if not one:
        return messages
    own = [m["content"] for m in messages if m["role"] == "system"]
    rest = [dict(m) for m in messages if m["role"] != "system"]
    if one["note"] and rest:
        rest[-1]["content"] = f"{one['note']}\n{rest[-1]['content']}"
    return [{"role": "system", "content": "\n\n".join([one["system"], *own])}, *rest]


async def converse(engine: Engine, model: str, messages: list[dict], one: dict | None, *, hands=None, on_text=None,
                   on_thought=None, on_tool=None, **how) -> tuple[Reply, list[str]]:
    """Ask, and hand back what its tools say, until it answers: stand-in results for a voice's tools, real ones for the MCP
    tools in `hands` (mcp.py). (the whole reply, tools used)"""
    messages, stand_ins = speak(messages, one), (one or {}).get("tools") or []
    named = {t["function"]["name"] for t in stand_ins}
    tools = stand_ins + [t for t in (hands.tools if hands else []) if t["function"]["name"] not in named]
    whole, used = Reply(), []
    for _ in range(TOOL_TURNS if hands else TURNS):
        reply = await engine.ask(model, messages, tools=tools or None, on_text=on_text, on_thought=on_thought, **how)
        if whole.first_s is None and reply.text and reply.first_s is not None:
            whole.first_s = whole.seconds + reply.first_s
        gap = "\n" if whole.text and reply.text else ""
        whole.text += gap + reply.text
        whole.thought += reply.thought
        whole.seconds += reply.seconds
        whole.reply_tokens = (whole.reply_tokens or 0) + reply.reply_tokens if reply.reply_tokens is not None else whole.reply_tokens
        whole.prompt_tokens, whole.finish, whole.clock = reply.prompt_tokens, reply.finish, reply.clock
        if reply.text or whole.write_tok_s is None:
            whole.read_tok_s, whole.write_tok_s = reply.read_tok_s, reply.write_tok_s
        if not reply.calls or not tools:
            break
        whole.calls_left = True  # until it answers without calling another
        called = [{"id": f"call_{len(used) + i}", "type": "function", "function": c} for i, c in enumerate(reply.calls)]
        messages = [*messages, {"role": "assistant", "content": reply.text or None, "tool_calls": called}]
        for c in called:  # one after the other: what one changes, the next may read
            name = c["function"]["name"]
            if on_tool:
                on_tool(name)
            result = (one["results"].get(name) or "Done.") if name in named or not hands else \
                await hands.call(name, c["function"]["arguments"])
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": result})
            used.append(name)
    else:
        return whole, used
    whole.calls_left = False
    return whole, used
