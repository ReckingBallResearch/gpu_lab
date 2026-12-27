"""SydeBy: two models, side by side, up the same ladder of prompts.

Both get each rung at the same moment when they can be loaded together (two machines, or one with a card for each), and take
turns when they can't. Everything but the model is the same: the words, the settings, the seed, the room to answer. In a
blind match the page isn't told which answer is whose, nor how fast it came, until it's been judged: the sides are shuffled
on every rung, and what's hidden never leaves this module.
"""

from __future__ import annotations

import base64
import json
import random
import re
import statistics
from importlib.resources import files
from pathlib import Path

from . import compare, custom
from .starters import STARTERS

RUNGS = 12
PICKS = ("left", "right", "tie", "neither")
ALONE = ("default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
         "media-src data: blob:; worker-src blob:; base-uri 'none'; form-action 'none'")
"""What a saved match may load: only what's inside it. The frame its pages run in is under the same rules."""
PICTURE = 12 << 20
"""The largest picture shown, in bytes."""
BEAT = 60
"""Milliseconds between the points kept of how an answer grew: enough to play it back."""


def ladder(raw: dict) -> dict:
    """A ladder as it's kept. `room` is the room its answers need, and `practice` says it asks about the practice shop, the one
    server a file may name: it comes with the lab. `starter` says which of starters.py it's about, which adds nothing."""
    if not isinstance(raw, dict) or not isinstance(raw.get("rungs"), list) or not 1 <= len(raw["rungs"]) <= RUNGS:
        raise ValueError(f"a ladder has 1 to {RUNGS} prompts")
    name, about = str(raw.get("name") or "").strip()[:120], str(raw.get("about") or "").strip()[:400]
    rungs = []
    for i, r in enumerate(raw["rungs"], 1):
        try:
            rungs.append(custom.part(r))
        except ValueError as err:
            raise ValueError(f"Prompt {i}: {err}") from None
    room = int(custom.number(raw, "room", 0, 0, custom.ROOM[1]))
    return {"name": name or "My ladder", "about": about, "rungs": rungs, **({"room": room} if room else {}),
            **({"practice": True} if raw.get("practice") is True else {}),
            **({"starter": raw["starter"]} if raw.get("starter") in [s["id"] for s in STARTERS] else {})}


def built_in() -> list[dict]:
    raw = json.loads(files("gpulab").joinpath("data/ladders.json").read_text("utf-8"))
    return [{"id": f"lab-{i}", **ladder(r)} for i, r in enumerate(raw["ladders"], 1)]


def of_voice(id: int, voice: dict) -> dict | None:
    """A voice's own questions, as a ladder."""
    if not voice["questions"]:
        return None
    rungs = [custom.part({"name": q["name"], "task": q["say"], "checks": q["checks"]}) for q in voice["questions"][:RUNGS]]
    return {"id": f"voice-{id}", "name": f"{voice['name']}’s questions", "about": f"What people say to {voice['name']}", "voice": id,
            "rungs": rungs}


def new(sides: list[dict], one: dict, options: dict, voice: dict | None, servers: list[str] = ()) -> dict:
    """A match before its first rung. `sides` are the two models, in the order they were picked."""
    rng = random.SystemRandom()
    return {"ladder": {"name": one["name"], "about": one["about"]}, "options": options, "voice": voice["name"] if voice else "",
            "servers": list(servers), "sides": sides, "mode": "", "revealed": not options["blind"],
            "rungs": [{**r, "flip": options["blind"] and rng.random() < 0.5, "answers": [None, None], "vote": None} for r in one["rungs"]]}


class Beat:
    """How an answer grew, as [milliseconds, characters so far]."""

    def __init__(self, now) -> None:
        self.now, self.start, self.size, self.points, self.text, self.thought = now, now(), 0, [], "", 0

    def heard(self, text: str) -> None:
        at = round(1000 * (self.now() - self.start))
        self.text += text
        self.size += len(text)
        if self.points and at - self.points[-1][0] < BEAT:
            self.points[-1][1] = self.size
        else:
            self.points.append([at, self.size])

    def thinking(self, text: str) -> None:
        self.thought += len(text)


def tally(match: dict) -> dict:
    """The score, by side in the order they were picked."""
    votes, passed, asked, worked, tested, rungs = [0, 0], [0, 0], [0, 0], [0, 0], [0, 0], match["rungs"]
    for r in rungs:
        if r["vote"] in (0, 1):
            votes[r["vote"]] += 1
        for i, a in enumerate(r["answers"]):
            if a and a.get("passed"):
                passed[i] += sum(a["passed"])
                asked[i] += len(a["passed"])
            if a and a.get("tested"):
                worked[i] += sum(t["ok"] for t in a["tested"])
                tested[i] += len(a["tested"])

    def middles(field: str) -> list:
        out = []
        for i in (0, 1):
            seen = [r["answers"][i][field] for r in rungs if r["answers"][i] and r["answers"][i].get(field) is not None]
            out.append(round(statistics.median(seen), 2) if seen else None)
        return out
    chance = compare.chance(*votes)
    return {"votes": votes, "ties": sum(r["vote"] == "tie" for r in rungs), "neither": sum(r["vote"] == "neither" for r in rungs),
            "voted": sum(r["vote"] is not None for r in rungs), "chance": round(chance, 4),
            "called": None if not sum(votes) or chance >= compare.LINE else int(votes[1] > votes[0]),
            "passed": passed, "asked": asked, "worked": worked, "tested": tested, "write": middles("write"), "first_s": middles("first_s"),
            "seconds": [round(sum(r["answers"][i]["seconds"] or 0 for r in rungs if r["answers"][i] and "seconds" in r["answers"][i]), 1)
                        for i in (0, 1)]}


def place_of(n: int, i: int) -> str:
    """The folder of one side's work on one prompt, in its match's own."""
    return f"{n + 1}-{('first', 'second')[i]}"


def picture(folder: Path) -> bytes | None:
    """The picture of what a side made, where a step after its turn left one."""
    path = folder / "picture.png"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > PICTURE:
        return None
    data = path.read_bytes()
    return data if data.startswith(b"\x89PNG\r\n\x1a\n") else None


def picture_at(match: dict, rung: int, place: int, folder: Path) -> bytes | None:
    """The picture on the left (0) or right (1), once both answers are in."""
    if not 0 <= rung < len(match["rungs"]) or place not in (0, 1) or not all(match["rungs"][rung]["answers"]):
        return None
    return picture(folder / place_of(rung, 1 - place if match["rungs"][rung]["flip"] else place))


def view(match: dict) -> dict:
    """The match as the page may see it. Until a blind one is revealed: the answers in their shuffled places, and no names,
    speeds or tools beside them."""
    blind = not match["revealed"]
    out = {k: match[k] for k in ("id", "at", "status", "ladder", "options", "voice", "mode", "revealed", "simulated", "problem")}
    out |= {"servers": match.get("servers", []), "shared": match.get("shared", False)}
    rungs = []
    for r in match["rungs"]:
        order = (1, 0) if r["flip"] else (0, 1)
        answers = [r["answers"][i] for i in order]
        if blind:  # one alone would give away whose turn it was
            both = all(answers)
            answers = [{k: a[k] for k in ("text", "passed", "cut", "problem", "tested", "picture") if k in a} if both else None for a in answers]
        vote = r["vote"]
        rungs.append({k: r[k] for k in (*custom.FIELDS, "checks", "build", "fn", "tests") if k in r} | {
            "answers": answers, "order": None if blind else list(order),
            "vote": vote if vote in (None, "tie", "neither") else PICKS[order.index(vote)]})
    out |= {"rungs": rungs, "sides": sorted(({"model": s["model"]} for s in match["sides"]), key=lambda s: s["model"]) if blind
            else match["sides"], "tally": None if blind else tally(match), "voted": sum(r["vote"] is not None for r in match["rungs"])}
    return out


def brief(match: dict) -> dict:
    seen = view(match)
    return {k: seen[k] for k in ("id", "at", "status", "voice", "mode", "revealed", "simulated", "problem", "sides", "tally", "voted")} | {
        "ladder": seen["ladder"]["name"], "rungs": len(seen["rungs"]), "blind": match["options"]["blind"],
        "answered": sum(all(r["answers"]) for r in seen["rungs"])}


def vote(match: dict, rung: int, pick: str | None) -> None:
    if not isinstance(rung, int) or isinstance(rung, bool) or not 0 <= rung < len(match["rungs"]) or pick is not None and pick not in PICKS:
        raise ValueError(f"vote {', '.join(PICKS)} on one of its prompts")
    r = match["rungs"][rung]
    if not all(r["answers"]):
        raise ValueError("Both answers aren't in yet")
    if match["options"]["blind"] and match["revealed"]:
        raise ValueError("The names are out, so this match's votes are closed")
    order = (1, 0) if r["flip"] else (0, 1)
    r["vote"] = order[PICKS.index(pick)] if pick in ("left", "right") else pick


def tested(match: dict, rung: int, place: int, results: list) -> None:
    """Keep how a function did in its tests, which only the page can run. `place` is 0 for the left answer and 1 for the
    right, since in a blind match that's all the page knows."""
    if any(not isinstance(n, int) or isinstance(n, bool) for n in (rung, place)) or not 0 <= rung < len(match["rungs"]) or place not in (0, 1):
        raise ValueError("say which prompt, and which side")
    r = match["rungs"][rung]
    if not all(r["answers"]):
        raise ValueError("Both answers aren't in yet")
    wanted = len(r.get("tests") or [])
    if not wanted or not isinstance(results, list) or len(results) != wanted or not all(isinstance(t, dict) for t in results):
        raise ValueError(f"this prompt has {wanted} tests")
    r["answers"][1 - place if r["flip"] else place]["tested"] = [
        {"ok": t.get("ok") is True, "got": str(t.get("got") or "")[:300]} for t in results]


def page(match: dict, folder: Path | None = None) -> str:
    """A match as one page that plays anywhere, offline: what was asked, what was answered and how fast, and the score. It
    leaves out machines' names, a voice's instructions, any system prompt, which servers gave the tools, and what was put into
    a tool and what came out: those can hold anything on this computer. Pictures of what was made, from the match's `folder`,
    go inside it."""
    seen = view(match)
    seen["servers"] = []
    seen["sides"] = [{k: s.get(k) for k in ("model", "file", "context", "kv", "engine", "cards")} for s in seen["sides"]]
    for n, r in enumerate(seen["rungs"]):
        r.pop("role")
        for place, a in enumerate(r["answers"]):
            if a and a.pop("picture", None) and folder and (data := picture_at(match, n, place, folder)):
                a["picture"] = "data:image/png;base64," + base64.b64encode(data).decode()
        r["answers"] = [a and {k: v for k, v in a.items() if k not in ("folder", "unkept")} | (
            {"acts": [{k: act[k] for k in ("tool", "ok", "seconds")} for act in a["acts"]]} if a.get("acts") else {}) for a in r["answers"]]
    web = files("gpulab").joinpath("web")

    def read(*names: str) -> str:
        return "\n".join(web.joinpath(n).read_text("utf-8") for n in names)
    font = base64.b64encode(web.joinpath("fonts/archivo.woff2").read_bytes()).decode()
    data = json.dumps(seen).replace("<", "\\u003c")
    style = read("lab.css", "replay.css").replace("/web/fonts/archivo.woff2", f"data:font/woff2;base64,{font}")
    sealed = json.dumps(read("sealed.html")).replace("<", "\\u003c")
    script = re.sub(r"^import .*\n|^export (?=\w)", "", read("ui.js", "replay.js"), flags=re.MULTILINE)
    return ("<!doctype html>\n<html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<title>SydeBy match, GPU Lab</title>\n"
            f"<meta http-equiv=\"Content-Security-Policy\" content=\"{ALONE}\">\n"
            f"<style>{style}</style>\n<body class=\"alone\"><main><div id=\"match\"></div></main>\n<script type=\"module\">{script}\n"
            f"globalThis.SEALED = {sealed};\n"
            f"replay(document.getElementById(\"match\"), {data});</script></body></html>\n")
