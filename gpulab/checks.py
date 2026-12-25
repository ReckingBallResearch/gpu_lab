"""What a good answer must have, as data: a custom test, a benchmark's question and a SydeBy rung all use these.

A check never runs anything, and takes no patterns: one from someone else's file can only look at text.
"""

from __future__ import annotations

import json
import re

KINDS = {"has": "Has this text", "any": "Has any of these", "lacks": "Doesn’t have this text", "exact": "Is exactly this",
         "number": "Ends on this number", "letter": "Picks this letter", "json": "Is JSON with these keys",
         "least": "At least this many words", "most": "At most this many words", "sentences": "At most this many sentences",
         "calls": "Uses any of these tools", "alone": "Uses no tool"}
COUNTED = ("least", "most", "sentences")
MOST = 12
NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def check(raw: dict) -> dict:
    """One check, or ValueError saying what's wrong with it."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        raise ValueError(f"a check is one of: {', '.join(KINDS)}")
    kind, value = raw["kind"], raw.get("value")
    if kind in COUNTED:
        if not str(value or "").strip().isdigit() or not 0 < int(value) <= 100_000:
            raise ValueError(f"“{KINDS[kind]}” needs a whole number")
        value = int(value)
    elif kind == "alone":
        value = ""
    elif kind == "number":
        said = str(value if value is not None else "").replace(",", "").strip()
        if not NUMBER.fullmatch(said):
            raise ValueError(f"“{KINDS[kind]}” needs a number")
        value = said
    else:
        value = ", ".join(map(str, value)) if isinstance(value, list) else str(value or "").strip()
        if len(value) > 2000 or not value and kind != "json":
            raise ValueError(f"“{KINDS[kind]}” needs text, up to 2,000 characters")
        if kind == "letter" and not re.fullmatch(r"[A-Za-z]", value):
            raise ValueError(f"“{KINDS[kind]}” needs one letter")
    return {"kind": kind, "value": value}


def checks(raw) -> list[dict]:
    if raw is not None and not isinstance(raw, list):
        raise ValueError("checks are a list")
    if len(raw or []) > MOST:
        raise ValueError(f"up to {MOST} checks each")
    return [check(c) for c in raw or []]


def given(text: str) -> str | None:
    """What follows the last ANSWER:, without the decoration models put around it."""
    found = re.findall(r"ANSWER\W{0,6}?:\s*(.+)", text, re.IGNORECASE)
    return found[-1].strip().strip("*`$").strip() if found else None


def _json(text: str):
    """The JSON in an answer: all of it, a fenced block, or from its first bracket to its last."""
    fenced = re.search(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL)
    for part in (text, fenced[1] if fenced else "", *(text[text.find(a):text.rfind(b) + 1] for a, b in ("{}", "[]"))):
        try:
            return json.loads(part)
        except ValueError:
            continue
    return None


def _plain(text: str, ends: str) -> str:
    return re.sub(r"\s+", " ", text.replace(",", " ")).strip(ends).casefold()


def _listed(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def passed(one: dict, text: str, calls: list[str] | tuple = ()) -> bool:
    """`calls` are the tools it used on the way to its answer, by name."""
    kind, value = one["kind"], one["value"]
    if kind == "alone":
        return not calls
    if kind == "calls":
        return any(v in calls for v in _listed(value))
    text = text.replace("\u2019", "'")  # a curly apostrophe is no other word
    value = value.replace("\u2019", "'") if isinstance(value, str) else value
    said = given(text)
    if kind == "has":
        return value.casefold() in text.casefold()
    if kind == "any":
        return any(v.casefold() in text.casefold() for v in _listed(value))
    if kind == "lacks":
        start = r"(?<!\w)" if re.match(r"\w", value) else ""  # "measure" doesn't have "sure"
        return not re.search(start + re.escape(value.casefold()), text.casefold())
    if kind == "exact":
        ends = " .\"'*`" + ("()" if re.search(r"\w", value) else "")  # an answer made of brackets keeps its own
        return _plain(said if said is not None else text, ends) == _plain(value, ends)
    if kind == "number":
        numbers = NUMBER.findall((said if said is not None else text).replace("\u2212", "-"))
        return bool(numbers) and float(numbers[-1].replace(",", "")) == float(value)
    if kind == "letter":
        found = re.match(r"\W*([A-Za-z])(?![A-Za-z])", said if said is not None else text)
        return bool(found) and found[1].upper() == value.upper()
    if kind == "json":
        got = _json(text)
        wanted = _listed(value)
        rows = got if isinstance(got, list) else [got]
        return got is not None and (not wanted or bool(rows) and all(isinstance(r, dict) and all(k in r for k in wanted)
                                                                     for r in rows))
    if kind == "follows":  # IFEval's own instructions; never from a person or a file
        from .benchmarks import follows
        return follows(value["rule"], value, text)
    if kind == "sentences":
        return len(re.findall(r"[.!?](?=\s|$)", text.strip())) <= value
    words = len(text.split())
    return words >= value if kind == "least" else words <= value
