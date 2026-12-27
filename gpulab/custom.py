"""A prompt of your own, built in guided steps, with what a good answer must have. It's data: the page, a file and a SydeBy
rung all hold the same thing."""

from __future__ import annotations

import hashlib
import json
import re
import textwrap

from .checks import checks
from .engine import THINKING

FIELDS = {"name": 120, "role": 20_000, "task": 100_000, "source": 400_000, "shape": 20_000}
ROOM = (16, 32_768)
BUILDS = ("", "page", "js")
"""What the answer is: words, a page to run, or a JavaScript function to test. Both run only in the page's sealed frame
(web/sealed.html), never on the computer itself."""
TESTS = 40


def number(raw: dict, field: str, default: float, low: float, high: float) -> float:
    value = raw.get(field, default)
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError(f"{field} is a number from {low:g} to {high:g}")
    return value


def settings(raw: dict) -> dict:
    """How it's asked: the same for every model, so only the model differs."""
    thinking = raw.get("thinking", "off")
    if thinking not in THINKING:
        raise ValueError(f"thinking is one of: {', '.join(THINKING)}")
    return {"thinking": thinking, "temperature": float(number(raw, "temperature", 0.0, 0, 2)),
            "room": int(number(raw, "room", 1500, *ROOM))}


def part(raw: dict) -> dict:
    """What's asked and how it's marked: a custom test's middle, and all of a SydeBy rung."""
    if not isinstance(raw, dict):
        raise ValueError("a test is an object")
    out = {}
    for field, most in FIELDS.items():
        value = raw.get(field) or ""
        if not isinstance(value, str) or len(value) > most:
            raise ValueError(f"{field} is text, up to {most:,} characters")
        out[field] = value.strip()
    if not out["task"]:
        raise ValueError("Say what the model should do")
    out["name"] = out["name"] or textwrap.shorten(out["task"], 60, placeholder="…") or out["task"][:60]
    return out | {"checks": checks(raw.get("checks"))} | build(raw)


def build(raw: dict) -> dict:
    """What a coding task adds. Its tests are data, like a check: what the function is given, and what it should give back."""
    kind, fn, tests = raw.get("build") or "", str(raw.get("fn") or "").strip(), raw.get("tests") or []
    if kind not in BUILDS:
        raise ValueError(f"build is one of: {', '.join(b or 'nothing' for b in BUILDS)}")
    if not kind:
        return {}
    if kind == "page":
        return {"build": kind}
    if not re.fullmatch(r"[A-Za-z_$][\w$]{0,60}", fn, re.ASCII):
        raise ValueError("Give the name of the function to test")
    if not isinstance(tests, list) or not 1 <= len(tests) <= TESTS or len(json.dumps(tests)) > 100_000:
        raise ValueError(f"Give 1 to {TESTS} tests of the function")
    kept = []
    for t in tests:
        if not isinstance(t, dict) or not isinstance(t.get("args"), list) or ("want" in t) == bool(t.get("throws")):
            raise ValueError("Each test has what the function is given, and either what it gives back or that it throws")
        kept.append({"args": t["args"], **({"throws": True} if t.get("throws") else {"want": t["want"]})})
    return {"build": kind, "fn": fn, "tests": kept}


def test(raw: dict) -> dict:
    """A custom test as it's kept, or ValueError saying what's missing. `voice` is a kept voice's number (voices.py)."""
    voice = raw.get("voice") if isinstance(raw, dict) else None
    if voice is not None and (isinstance(voice, bool) or not isinstance(voice, int)):
        raise ValueError("voice is the number of one you keep")
    return part(raw) | {"voice": voice, "tries": int(number(raw, "tries", 1, 1, 10)), **settings(raw)}


def messages(one: dict) -> list[dict]:
    """What's sent, word for word: the page shows the same before anything runs."""
    parts = [one["task"]]
    if one.get("source"):
        parts.append(f"Work from this:\n\n{one['source']}")
    if one.get("shape"):
        parts.append(one["shape"])
    system = [{"role": "system", "content": one["role"]}] if one.get("role") else []
    return [*system, {"role": "user", "content": "\n\n".join(parts)}]


def mark(one: dict, voice: str = "") -> str:
    """The same for the same question asked the same way: only then are two runs' answers side by side."""
    asked = [messages(one), one["checks"], one["thinking"], one["temperature"], one["room"], voice]
    if one.get("build"):
        asked.append([one["build"], one.get("fn"), one.get("tests")])
    return hashlib.sha256(json.dumps(asked, sort_keys=True).encode()).hexdigest()[:16]
