"""A pretend Basalt server, for trying the lab without a graphics card and for its own tests.

It answers the addresses the lab uses, with made-up behavior: smaller builds get more questions wrong and drift sooner,
and a build that doesn't fit its card writes slower. The numbers are invented and stand for no real model: every run
against it is marked simulated, on the page and in every export.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
from collections.abc import Callable
from importlib.resources import files as package

from aiohttp import web

from . import custom, fit, sydeby
from .checks import passed
from .trials import drift, exam, tools

VOCAB = ("the light of a long day falls on stone and water while people work talk and carry what they need home again "
         "before night comes slowly over old walls").split()


def _draw(*what) -> float:
    """A fixed number from 0 to 1 for the same words, whichever computer asks."""
    return int.from_bytes(hashlib.sha256("/".join(map(str, what)).encode()).digest()[:6]) / 2**48


def _samples() -> dict[str, dict]:
    """What it answers to the built-in ladders and the example voice, by the words it's sent."""
    kept = json.loads(package("gpulab").joinpath("data/samples.json").read_text("utf-8"))["samples"]
    rungs = {r["name"]: r for one in sydeby.built_in() for r in one["rungs"]}
    out = {}
    for s in kept:
        r = rungs.get(s["name"])  # when both answers pass, which one it gives is no better or worse
        even = bool(r) and all(passed(c, s["texts"][1]) for c in r["checks"])
        out[s.get("say") or custom.messages(r)[-1]["content"]] = s | {"even": even and r.get("build") != "js"}
    return out


class Sim:
    """`own` says which card each model is set to, and then one is loaded on each; without it, one at a time on all of them."""

    def __init__(self, cards: list[tuple[str, float]], files: dict[str, str], loaded: str = "", pace: float = 0.0,
                 context: int = 131072, own: dict[str, int] | None = None, find: Callable[[str], dict | None] = lambda words: None) -> None:
        self.cards, self.files, self.pace, self.context, self.own, self.find = cards, files, pace, context, own or {}, find
        self.on: dict[int, str] = {self.own.get(name, 0): name for name in loaded.split()}
        self.loading: dict[int, str] = {}
        self.running: dict[int, int] = {}
        self.asked: list[dict] = []
        self.samples = _samples()
        self.answers = {q["prompt"]: q for q in exam.questions(max(exam.SIZES.values()))}
        self.cases = {c["say"]: c for c in tools.cases()}

    @property
    def loaded(self) -> str:
        return " ".join(self.on[c] for c in sorted(self.on))

    @loaded.setter
    def loaded(self, name: str) -> None:
        self.on = {self.own.get(name, 0): name} if name else {}

    def memory(self, model: str) -> float:
        return self.cards[self.own[model]][1] if model in self.own else sum(c for _, c in self.cards)

    def pack(self, model: str) -> dict:
        return fit.known(self.files[model]) or {"bpw": 4.0, "kld": 0.07}

    def fit(self, model: str) -> dict:
        parts = fit.split(self.files[model], {}, 0)
        return fit.fit(parts, self.memory(model), self.context, "int8")

    def rates(self, model: str, words: str, prompt_tokens: int) -> tuple[float, float]:
        laid = self.fit(model)
        spilled = laid["spill"] / (laid["spill"] + laid["cut"] or 1)
        kind = 2.1 if "Python" in words or "Code only" in words else 0.85 if "story" in words else 1.0
        write = 330 * kind * (1 - 0.75 * spilled) * (1 - 0.12 * min(1, prompt_tokens / 131072))
        wobble = 1 + random.uniform(-0.03, 0.03)  # nosec B311
        return write * wobble, 15000 * (1 - 0.6 * spilled) * wobble

    def reply(self, body: dict) -> tuple[str, list[dict], str]:
        """(text, tool calls, why it ended)"""
        model, words = body["model"], next(str(m["content"]) for m in reversed(body["messages"]) if m["role"] == "user")
        skill = 1 - self.pack(model)["kld"] * 1.1
        known = self.samples.get(words) or self.samples.get(words.split("\n")[-1])
        if known:
            names, last = {t["function"]["name"] for t in body.get("tools") or []}, 0
            for m in body["messages"]:
                last = 0 if m["role"] == "user" else last + bool(m.get("tool_calls"))
            steps = known.get("others" if "others" in known and list(self.files).index(model) % 2 else "steps") or []
            if last < len(steps) and all(c["name"] in names for c in steps[last]):
                return "", [{"name": c["name"], "arguments": json.dumps(c["arguments"])} for c in steps[last]], "tool_calls"
            calls = [c.strip() for c in (known.get("call") or "").split(",") if c.strip() in names]
            if calls and body["messages"][-1]["role"] == "user":
                return "", [{"name": c, "arguments": "{}"} for c in calls], "tool_calls"
            if known["even"] or "others" in known:
                return known["texts"][list(self.files).index(model) % 2], [], "stop"
            return known["texts"][_draw("sample", model, words, body.get("seed")) * (0.6 + 0.5 * known["level"]) > skill * 0.62], [], "stop"
        fetched = self.find(words)
        if fetched:
            want = next((c for c in fetched["checks"] if c["kind"] in ("letter", "number", "exact")), None)
            right = _draw("fetched", self.pack(model).get("family"), words) < skill * 0.72
            if want:
                wrong = "0" if want["kind"] == "number" else "A" if want["value"] != "A" else "B"
                return f"Thinking about each of them.\nANSWER: {want['value'] if right else wrong}", [], "stop"
            return "A pretend answer that follows no instruction." if not right else "Pretend words.", [], "stop"
        if words in self.answers:
            q = self.answers[words]
            hard = _draw("hard", self.pack(model).get("family"), q["id"]) * (0.85 + 0.17 * q["level"])
            if hard < skill * 0.93:
                want = q["answer"]
                return f"Working it out.\nANSWER: {json.dumps(want) if isinstance(want, dict) else want}", [], "stop"
            return "Working it out.\nANSWER: 7", [], "stop"
        if body.get("tools"):
            case = self.cases.get(words)
            if case and case["call"] and _draw("tool", case["say"]) < skill + 0.05:
                return "", [{"name": case["call"], "arguments": json.dumps(case["args"])}], "tool_calls"
            return "Happy to help.", [], "stop"
        hidden = re.search(r"code word for the archive is ([a-z]+-\d+)", words)
        if hidden:
            return hidden[1] if _draw("recall", len(words)) < skill + 0.1 else "I couldn't find it.", [], "stop"
        limit = body.get("max_tokens") or 100
        own, base = random.Random(f"{model}/{words}"), random.Random(words)  # nosec B311
        split = int(own.expovariate(self.pack(model)["kld"] / 6)) if words in drift.PROMPTS else limit
        out = [base.choice(VOCAB) if i < split else own.choice(VOCAB) for i in range(limit)]
        return " ".join(out), [], "length"

    # ---------- the addresses ----------
    async def models(self, request: web.Request) -> web.Response:
        def state(name: str) -> str:
            return "loading" if name in self.loading.values() else "loaded" if name in self.on.values() else "unloaded"
        return web.json_response({"object": "list", "data": [
            {"id": name, "object": "model", "owned_by": "basalt", "status": {"value": state(name)},
             "context_length": self.context, "kv": {"supported": ["fp16", "int8", "nvfp4"], "default": "int8"}}
            for name in self.files]})

    async def load(self, request: web.Request) -> web.Response:
        name = (await request.json()).get("model")
        if name not in self.files:
            return web.json_response({"error": {"message": f"no model {name}"}}, status=404)
        card = self.own.get(name, 0)
        if name != self.on.get(card):
            self.loading[card] = name
            self.on.pop(card, None)
            await asyncio.sleep(3 * self.pace)
            self.loading.pop(card, None)
            self.on[card] = name
        return web.json_response({"status": "ok"})

    async def unload(self, request: web.Request) -> web.Response:
        name = (await request.json()).get("model")
        self.on = {c: m for c, m in self.on.items() if name and m != name}
        return web.json_response({"status": "ok"})

    async def metrics(self, request: web.Request) -> web.Response:
        lines, spilled = [], 0.0
        laid = {c: self.fit(m) for c, m in self.on.items()}
        for i, (name, total) in enumerate(self.cards):
            on = laid.get(i if self.own else 0)
            share = 1 if self.own else total / sum(c for _, c in self.cards)
            spilled += on["spill"] * share if on else 0
            used = (on["fixed"] + on["cut"] + on["context"]) * share if on else 0.4
            where = f'gpu="{i}",name="{name}"'
            lines += [f"basalt_gpu_memory_used_bytes{{{where}}} {used * fit.GIB:.0f}",
                      f"basalt_gpu_memory_total_bytes{{{where}}} {total * fit.GIB:.0f}",
                      f'basalt_gpu_memory_part_bytes{{gpu="{i}",part="kv"}} {(on["context"] if on else 0) * share * fit.GIB:.0f}']
        lines += [f"basalt_ram_experts_bytes {spilled * fit.GIB:.0f}", "basalt_request_slots 4"]
        return web.Response(text="\n".join(lines) + "\n")

    async def chat(self, request: web.Request) -> web.StreamResponse:
        body = await request.json()
        self.asked.append(body)
        if body.get("model") not in self.files:
            return web.json_response({"error": {"message": f"no model {body.get('model')}"}}, status=404)
        card = self.own.get(body["model"], 0)
        self.on[card] = body["model"]  # as Basalt does: a request for another model swaps to it
        text, calls, finish = self.reply(body)
        words = next(str(m["content"]) for m in reversed(body["messages"]) if m["role"] == "user")
        pace = 1.0 if self.pace > 0.1 and any(text in s["texts"] for s in self.samples.values()) else self.pace  # a match, in true time
        prompt_tokens = max(8, int(len(words) / 5.1))
        tokens = re.findall(r"\s*\S{1,5}", text)
        write, read = self.rates(body["model"], words, prompt_tokens)
        self.running[card] = self.running.get(card, 0) + 1
        write /= self.running[card] ** 0.45
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)

        async def send(delta: dict, finish: str | None = None, **more) -> None:
            choice = {"index": 0, "delta": delta, "finish_reason": finish, **more.pop("choice", {})}
            await response.write(f"data: {json.dumps({'choices': [choice], **more})}\n\n".encode())

        try:
            await asyncio.sleep(pace * (0.03 + prompt_tokens / read))
            step = 20 if len(tokens) > 600 or not self.pace else 6
            for i in range(0, len(tokens), step):
                part = tokens[i:i + step]
                kept = {"choice": {"logprobs": {"content": [{"token": t, "logprob": -0.1} for t in part]}}} \
                    if body.get("logprobs") else {}
                await send({"content": "".join(part)}, **kept)
                await asyncio.sleep(pace * len(part) / write)
            if calls:
                await send({"tool_calls": [{"index": i, "id": f"c{i}", "type": "function", "function": c}
                                           for i, c in enumerate(calls)]})
            await send({}, finish, usage={"prompt_tokens": prompt_tokens, "completion_tokens": len(tokens)},
                       timings={"cache_n": 0, "prompt_per_second": round(read, 1), "predicted_per_second": round(write, 1)})
            await response.write(b"data: [DONE]\n\n")
        except ConnectionResetError:
            pass  # the lab hung up: a real server stops writing too
        finally:
            self.running[card] -= 1
        return response

    def app(self) -> web.Application:
        app = web.Application(client_max_size=64 << 20)
        app.add_routes([web.get("/v1/models", self.models), web.post("/v1/load", self.load),
                        web.post("/v1/unload", self.unload), web.get("/metrics", self.metrics),
                        web.post("/v1/chat/completions", self.chat)])
        return app


QWEN = "Qwen4-35B-A3B-"
MUSE = "Muse-Glimmer-1.5-30B-"
DEMOS = (
    ("Demo laptop", [("Pretend card, 12 GB", 11.9)],
     {"qwen4-2.00": QWEN + "STQ-2.000bpw-6GB-8GB.basalt", "qwen4-2.50": QWEN + "STQ-2.500bpw-8GB.basalt",
      "qwen4-2.75": QWEN + "STQ-2.750bpw-12GB.basalt", "qwen4-3.00": QWEN + "STQ-3.000bpw-16GB.basalt",
      "qwen4-4.00": QWEN + "STQ-4.000bpw-24GB.basalt"}, "qwen4-2.75", None),
    ("Demo desktop", [("Pretend card, 16 GB", 15.9), ("Pretend card, 16 GB", 15.9)],
     {"qwen4-nvfp4": QWEN + "NVFP4.basalt", "qwen4-3.00": QWEN + "STQ-3.000bpw-16GB.basalt",
      "glimmer-3.00": MUSE + "STQ-3.00bpw-Attn3.50.basalt", "glimmer-3.50": MUSE + "STQ-3.50bpw-Attn4.00.basalt"},
     "qwen4-nvfp4 glimmer-3.50", {"qwen4-nvfp4": 0, "glimmer-3.00": 0, "qwen4-3.00": 1, "glimmer-3.50": 1}),
)


async def serve(sim: Sim, port: int = 0) -> tuple[web.AppRunner, str]:
    runner = web.AppRunner(sim.app(), access_log=None, shutdown_timeout=1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    return runner, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
