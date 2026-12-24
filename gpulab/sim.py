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

from aiohttp import web

from . import fit
from .trials import drift, exam, tools

VOCAB = ("the light of a long day falls on stone and water while people work talk and carry what they need home again "
         "before night comes slowly over old walls").split()


def _draw(*what) -> float:
    """A fixed number from 0 to 1 for the same words, whichever computer asks."""
    return int.from_bytes(hashlib.sha256("/".join(map(str, what)).encode()).digest()[:6]) / 2**48


class Sim:
    def __init__(self, cards: list[tuple[str, float]], files: dict[str, str], loaded: str, pace: float = 0.0,
                 context: int = 131072) -> None:
        self.cards, self.files, self.loaded, self.pace, self.context = cards, files, loaded, pace, context
        self.loading = ""
        self.running = 0
        self.asked: list[dict] = []
        self.answers = {q["prompt"]: q for q in exam.questions(max(exam.SIZES.values()))}
        self.cases = {c["say"]: c for c in tools.cases()}

    def pack(self, model: str) -> dict:
        return fit.known(self.files[model]) or {"bpw": 4.0, "kld": 0.07}

    def fit(self, model: str) -> dict:
        parts = fit.split(self.files[model], {}, 0)
        return fit.fit(parts, sum(c for _, c in self.cards), self.context, "int8")

    def rates(self, model: str, words: str, prompt_tokens: int) -> tuple[float, float]:
        laid = self.fit(model)
        spilled = laid["spill"] / (laid["spill"] + laid["cut"] or 1)
        kind = 2.1 if "Python" in words or "Code only" in words else 0.85 if "story" in words else 1.0
        write = 330 * kind * (1 - 0.75 * spilled) * (1 - 0.12 * min(1, prompt_tokens / 131072))
        wobble = 1 + random.uniform(-0.03, 0.03)  # nosec B311
        return write * wobble, 15000 * (1 - 0.6 * spilled) * wobble

    def reply(self, body: dict) -> tuple[str, list[dict], str]:
        """(text, tool calls, why it ended)"""
        model, words = body["model"], str(body["messages"][-1]["content"])
        skill = 1 - self.pack(model)["kld"] * 1.1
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
            return "loading" if name == self.loading else "loaded" if name == self.loaded else "unloaded"
        return web.json_response({"object": "list", "data": [
            {"id": name, "object": "model", "owned_by": "basalt", "status": {"value": state(name)},
             "context_length": self.context, "kv": {"supported": ["fp16", "int8", "nvfp4"], "default": "int8"}}
            for name in self.files]})

    async def load(self, request: web.Request) -> web.Response:
        name = (await request.json()).get("model")
        if name not in self.files:
            return web.json_response({"error": {"message": f"no model {name}"}}, status=404)
        if name != self.loaded:
            self.loading, self.loaded = name, ""
            await asyncio.sleep(3 * self.pace)
            self.loading, self.loaded = "", name
        return web.json_response({"status": "ok"})

    async def unload(self, request: web.Request) -> web.Response:
        self.loaded = ""
        return web.json_response({"status": "ok"})

    async def metrics(self, request: web.Request) -> web.Response:
        lines, laid = [], self.fit(self.loaded) if self.loaded else None
        for i, (name, total) in enumerate(self.cards):
            share = total / sum(c for _, c in self.cards)
            used = (laid["fixed"] + laid["cut"] + laid["context"]) * share if laid else 0.4
            where = f'gpu="{i}",name="{name}"'
            lines += [f"basalt_gpu_memory_used_bytes{{{where}}} {used * fit.GIB:.0f}",
                      f"basalt_gpu_memory_total_bytes{{{where}}} {total * fit.GIB:.0f}",
                      f'basalt_gpu_memory_part_bytes{{gpu="{i}",part="kv"}} {(laid["context"] if laid else 0) * share * fit.GIB:.0f}']
        lines += [f"basalt_ram_experts_bytes {(laid['spill'] if laid else 0) * fit.GIB:.0f}", "basalt_request_slots 4"]
        return web.Response(text="\n".join(lines) + "\n")

    async def chat(self, request: web.Request) -> web.StreamResponse:
        body = await request.json()
        self.asked.append(body)
        if body.get("model") not in self.files:
            return web.json_response({"error": {"message": f"no model {body.get('model')}"}}, status=404)
        if body["model"] != self.loaded:  # as Basalt does: a request for another model swaps to it
            self.loaded = body["model"]
        text, calls, finish = self.reply(body)
        words = str(body["messages"][-1]["content"])
        prompt_tokens = max(8, int(len(words) / 5.1))
        tokens = re.findall(r"\s*\S+", text)
        write, read = self.rates(body["model"], words, prompt_tokens)
        self.running += 1
        write /= self.running ** 0.45
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)

        async def send(delta: dict, finish: str | None = None, **more) -> None:
            choice = {"index": 0, "delta": delta, "finish_reason": finish, **more.pop("choice", {})}
            await response.write(f"data: {json.dumps({'choices': [choice], **more})}\n\n".encode())

        try:
            await asyncio.sleep(self.pace * (0.03 + prompt_tokens / read))
            for i in range(0, len(tokens), 20):
                part = tokens[i:i + 20]
                kept = {"choice": {"logprobs": {"content": [{"token": t, "logprob": -0.1} for t in part]}}} \
                    if body.get("logprobs") else {}
                await send({"content": "".join(part)}, **kept)
                await asyncio.sleep(self.pace * len(part) / write)
            if calls:
                await send({"tool_calls": [{"index": i, "id": f"c{i}", "type": "function", "function": c}
                                           for i, c in enumerate(calls)]})
            await send({}, finish, usage={"prompt_tokens": prompt_tokens, "completion_tokens": len(tokens)},
                       timings={"cache_n": 0, "prompt_per_second": round(read, 1), "predicted_per_second": round(write, 1)})
            await response.write(b"data: [DONE]\n\n")
        except ConnectionResetError:
            pass  # the lab hung up: a real server stops writing too
        finally:
            self.running -= 1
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
      "qwen4-4.00": QWEN + "STQ-4.000bpw-24GB.basalt"}, "qwen4-2.75"),
    ("Demo desktop", [("Pretend card, 16 GB", 15.9), ("Pretend card, 16 GB", 15.9)],
     {"qwen4-nvfp4": QWEN + "NVFP4.basalt", "glimmer-3.00": MUSE + "STQ-3.00bpw-Attn3.50.basalt",
      "glimmer-3.50": MUSE + "STQ-3.50bpw-Attn4.00.basalt"}, "qwen4-nvfp4"),
)


async def serve(sim: Sim, port: int = 0) -> tuple[web.AppRunner, str]:
    runner = web.AppRunner(sim.app(), access_log=None, shutdown_timeout=1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    return runner, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
