"""Asking a model server. Any server with OpenAI's chat completions works; Basalt also says what it has loaded, loads on
request, and times its own work, which is used when it's there (`clock` says whose clock a figure came from)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import aiohttp

THINKING = ("off", "as it comes", "low", "high")


class EngineError(RuntimeError):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class Reply:
    text: str = ""
    thought: str = ""
    tokens: list = field(default_factory=list)  # [text, logprob] a token, when asked for and given
    calls: list = field(default_factory=list)  # {"name", "arguments"} as the model wrote them
    prompt_tokens: int | None = None
    reply_tokens: int | None = None
    cached_tokens: int = 0
    first_s: float | None = None
    seconds: float = 0.0
    read_tok_s: float | None = None
    write_tok_s: float | None = None
    clock: str = "lab"
    finish: str = ""
    calls_left: bool = False  # it was stopped while it was still calling tools


def _message(text: str, status: int) -> str:
    try:
        error = json.loads(text)
        error = error.get("error", error)
        said = error.get("message") if isinstance(error, dict) else error
    except (ValueError, AttributeError):
        said = text
    said = " ".join(str(said or "").split())[:300]
    if status in (401, 403):
        return "The server refused the key" + (f": {said}" if said else "")
    return said or f"The server answered HTTP {status}"


class Engine:
    def __init__(self, session: aiohttp.ClientSession, url: str, key: str = "") -> None:
        self.session, self.url = session, url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.no_effort = False
        """The server refused the thinking switches, so requests go without them."""

    async def get(self, path: str, timeout: float = 8.0, text: bool = False):
        try:
            async with self.session.get(self.url + path, headers=self.headers,
                                        timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                body = await r.text()
                if r.status >= 400:
                    raise EngineError(_message(body, r.status), r.status)
                return body if text else json.loads(body)
        except TimeoutError:
            raise EngineError(f"No answer from {self.url} in {timeout:.0f} s") from None
        except aiohttp.ClientError as err:
            raise EngineError(f"Can't reach {self.url}: {err}") from None
        except ValueError:
            raise EngineError(f"{self.url}{path} didn't answer with JSON. Is this a model server?") from None

    async def post(self, path: str, body: dict, timeout: float = 30.0) -> dict:
        try:
            async with self.session.post(self.url + path, json=body, headers=self.headers,
                                         timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                text = await r.text()
                if r.status >= 400:
                    raise EngineError(_message(text, r.status), r.status)
                try:
                    return json.loads(text or "{}")
                except ValueError:
                    return {}
        except TimeoutError:
            raise EngineError(f"No answer from {self.url} in {timeout:.0f} s") from None
        except aiohttp.ClientError as err:
            raise EngineError(f"Can't reach {self.url}: {err}") from None

    async def models(self) -> list[dict]:
        """Each model: its name, its state (None when the server doesn't say), its context."""
        raw = await self.get("/v1/models")
        rows = raw.get("data") if isinstance(raw, dict) else None
        if not isinstance(rows, list):
            raise EngineError(f"{self.url} answered, but not with a list of models")
        out = []
        for row in rows:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            status, meta = row.get("status"), row.get("meta") or {}
            state = status.get("value") if isinstance(status, dict) else status
            kv = row.get("kv") or {}
            out.append({"name": str(row["id"]), "state": state if isinstance(state, str) else None,
                        "error": (status.get("error") if isinstance(status, dict) else None) or row.get("error") or "",
                        "context": row.get("context_length") or row.get("max_model_len") or meta.get("n_ctx")
                        or meta.get("n_ctx_train"), "kv": kv.get("default"), "owner": row.get("owned_by") or ""})
        return out

    async def ask(self, model: str, messages: list[dict], *, max_tokens: int, thinking: str = "off",
                  temperature: float = 0.0, seed: int | None = None, tools: list | None = None,
                  logprobs: bool = False, on_text: Callable[[str], None] | None = None,
                  on_thought: Callable[[str], None] | None = None, timeout: float = 1800.0) -> Reply:
        body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                      "stream": True, "stream_options": {"include_usage": True}}
        if seed is not None:
            body["seed"] = seed
        if tools:
            body["tools"] = tools
        if logprobs:
            body["logprobs"] = True
        if thinking != "as it comes" and not self.no_effort:
            body["reasoning_effort"] = "none" if thinking == "off" else thinking
            body["chat_template_kwargs"] = {"enable_thinking": thinking != "off"}
        try:
            return await self._stream(body, on_text, on_thought, timeout)
        except EngineError as err:
            if err.status not in (400, 422) or "reasoning_effort" not in body or "context" in str(err).lower():
                raise
            for extra in ("reasoning_effort", "chat_template_kwargs"):
                body.pop(extra)
            reply = await self._stream(body, on_text, on_thought, timeout)  # refused only because of the switches
            self.no_effort = True
            return reply

    async def _stream(self, body: dict, on_text, on_thought, timeout: float) -> Reply:
        reply, start, last = Reply(), time.perf_counter(), None
        calls: dict[int, dict] = {}
        timings: dict = {}
        try:
            async with self.session.post(f"{self.url}/v1/chat/completions", json=body, headers=self.headers,
                                         timeout=aiohttp.ClientTimeout(total=timeout, sock_connect=15)) as r:
                if r.status >= 400:
                    raise EngineError(_message(await r.text(), r.status), r.status)
                rest = b""
                async for piece in r.content.iter_any():
                    rest += piece
                    *lines, rest = rest.split(b"\n")
                    now = time.perf_counter()
                    for line in lines:
                        if not line.startswith(b"data:") or line[5:].strip() in (b"", b"[DONE]"):
                            continue
                        chunk = json.loads(line[5:])
                        if chunk.get("error"):
                            raise EngineError(_message(json.dumps(chunk), 500), 500)
                        timings = chunk.get("timings") or timings
                        usage = chunk.get("usage")
                        if usage:
                            reply.prompt_tokens = usage.get("prompt_tokens")
                            reply.reply_tokens = usage.get("completion_tokens")
                            details = usage.get("prompt_tokens_details") or {}
                            reply.cached_tokens = details.get("cached_tokens") or 0
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            text = delta.get("content") or ""
                            thought = delta.get("reasoning_content") or delta.get("reasoning") or ""
                            for call in delta.get("tool_calls") or []:
                                kept = calls.setdefault(call.get("index", 0), {"name": "", "arguments": ""})
                                made = call.get("function") or {}
                                kept["name"] += made.get("name") or ""
                                kept["arguments"] += made.get("arguments") or ""
                            for token in (choice.get("logprobs") or {}).get("content") or []:
                                reply.tokens.append([token.get("token", ""), round(token.get("logprob") or 0.0, 4)])
                            if text or thought or delta.get("tool_calls"):
                                if reply.first_s is None:
                                    reply.first_s = now - start
                                last = now
                            reply.text += text
                            reply.thought += thought
                            if text and on_text:
                                on_text(text)
                            if thought and on_thought:
                                on_thought(thought)
                            reply.finish = choice.get("finish_reason") or reply.finish
        except TimeoutError:
            raise EngineError("The model took too long to answer") from None
        except aiohttp.ClientError as err:
            raise EngineError(f"The connection broke off: {err}") from None
        except ValueError:
            raise EngineError("The server sent something that isn't a chat reply") from None
        reply.seconds = time.perf_counter() - start
        reply.calls = [calls[i] for i in sorted(calls)]
        self._rates(reply, timings, last - start if last else None)
        return reply

    @staticmethod
    def _rates(reply: Reply, timings: dict, last_s: float | None) -> None:
        """Tokens a second: the server's own clock if it gives one, else ours (reading is the wait for the first token,
        so it counts any queue; writing is the tokens after the first over the time after it)."""
        reply.cached_tokens = timings.get("cache_n") or reply.cached_tokens
        read, write = timings.get("prompt_per_second"), timings.get("predicted_per_second")
        if read or write:
            reply.clock = "engine"
            reply.read_tok_s, reply.write_tok_s = read, write
            return
        if reply.first_s and reply.prompt_tokens:
            reply.read_tok_s = max(0, reply.prompt_tokens - reply.cached_tokens) / reply.first_s or None
        if reply.first_s is not None and last_s and (reply.reply_tokens or 0) > 1 and last_s > reply.first_s:
            reply.write_tok_s = (reply.reply_tokens - 1) / (last_s - reply.first_s)
