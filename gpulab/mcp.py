"""Tools for a SydeBy match from MCP servers (modelcontextprotocol.io), real ones: a call does what it says.

A server is either a command run on this computer (spoken to over its standard streams) or an address (Streamable HTTP). Only
the owner adds one, on the page, and picks which of its tools a model may use: at first just the ones the server says only
read. No file somebody else made can bring a server in. Each prompt, for each side, gets a connection of its own and, for a
command, an empty folder of its own, so two models never meet in one place.

Written from the specification of 28 July 2026, which has no handshake, and falls back to the handshake of 25 November 2025
and before: https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import glob
import json
import os
import re
import secrets
import shlex
import shutil
import sys
import urllib.parse
from collections import deque
from importlib.resources import files
from pathlib import Path

import aiohttp

from . import __version__, practice, starters
from .config import ConfigError

MODERN = ("2026-07-28",)
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
ERRORS = (-32020, -32021, -32022)
"""What only a server of the newer kind answers: the wrong headers, a missing capability, a version it doesn't have."""
PROBE, START, CALL, STEP = 5.0, 180.0, 60.0, 240.0
"""Seconds: before trying the older greeting, for a server to start (npx may be fetching it), for one call, and for a step the
lab takes around a turn."""
TOOLS, SAID = 64, 20_000
"""The most tools a match may have, and the most characters of a result a model is given."""
PRACTICE = {"id": "practice", "name": "Practice shop", "command": [sys.executable, "-m", "gpulab.practice"], "url": "", "key": "",
            "env": {}, "on": None, "builtin": True}
"""A made-up bike shop that comes with the lab (practice.py): every tool is on, and nothing it does leaves its memory."""
PASSED_ON = ("HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER", "LANG", "TMPDIR", "APPDATA", "HOMEDRIVE", "HOMEPATH",
             "LOCALAPPDATA", "PATHEXT", "PROCESSOR_ARCHITECTURE", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP", "USERNAME",
             "USERPROFILE", "COMSPEC", "PROGRAMFILES", "PROGRAMDATA", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE",
             "NODE_EXTRA_CA_CERTS")
"""What a command gets of this computer's settings. The rest may hold secrets, so the owner gives it what it needs."""
USUAL = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin", "~/.cargo/bin", "~/.volta/bin", "~/.nvm/versions/node/*/bin")
"""Where npx and uvx are on a Mac, which doesn't tell an app that's opened from its icon."""


def paths() -> str:
    known = os.environ.get("PATH", "").split(os.pathsep)
    if os.name != "nt":
        more = [p for u in USUAL for p in sorted(glob.glob(os.path.expanduser(u)), key=os.path.getmtime, reverse=True)]
        known += [p for p in more if p not in known]
    return os.pathsep.join(known)


class McpError(Exception):
    def __init__(self, text: str, code: int = 0, supported: tuple = ()) -> None:
        super().__init__(text)
        self.code, self.supported = code, supported


# ---------- the servers somebody keeps ----------
def split(line: str) -> list[str]:
    """A command as it's typed, in parts. On Windows a backslash is part of a path."""
    try:
        if os.name != "nt":
            return shlex.split(line)
        return [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in shlex.split(line, posix=False)]
    except ValueError:
        raise ConfigError("That command has a quote that isn't closed") from None


def joined(parts: list[str]) -> str:
    """The same command as a line to read and change."""
    def one(p: str) -> str:
        if '"' in p or ("\\" in p and os.name != "nt"):
            return shlex.quote(p)
        return p if re.fullmatch(r"[^\s']+", p) else f'"{p}"'
    return " ".join(map(one, parts))


def pasted(text: str) -> dict:
    """A server as other apps write it: {"mcpServers": {"name": {"command": ..., "args": [...], "env": {...}}}}."""
    try:
        raw = json.loads(text)
        raw = raw.get("mcpServers", raw)
        name, one = ("", raw) if "command" in raw or "url" in raw else next(iter(raw.items()))
        if one.get("url"):
            sent = next((v for k, v in (one.get("headers") or {}).items() if k.lower() == "authorization"), "")
            return {"name": name, "url": str(one["url"]), "command": [], "key": str(sent).removeprefix("Bearer ").strip()}
        return {"name": name, "command": [str(p) for p in (one["command"], *one.get("args", []))], "url": "",
                "env": {str(k): str(v) for k, v in (one.get("env") or {}).items()}}
    except (ValueError, AttributeError, KeyError, TypeError, StopIteration):
        raise ConfigError("That isn't a server's settings: they have a command or a url in them") from None


def step(raw, name: str) -> dict | None:
    """What the lab does with a tool of the server's around a turn: {"tool", "arguments"}, or that typed as `tool {...}`."""
    if isinstance(raw, str):
        tool, _, rest = raw.strip().partition(" ")
        try:
            raw = {"tool": tool, "arguments": json.loads(rest or "{}")} if tool else None
        except ValueError:
            raise ConfigError(f"Write what to do {name} each turn as a tool's name, then what it's given, like new_scene {{\"empty\": true}}") from None
    if raw and (not isinstance(raw, dict) or not isinstance(raw.get("tool"), str) or not isinstance(raw.get("arguments", {}), dict)):
        raise ConfigError(f"{name} is a tool and its arguments")
    return {"tool": raw["tool"], "arguments": raw.get("arguments", {})} if raw else None


def check_server(raw: dict, old: dict | None = None) -> dict:
    """A server as it's kept. A key or setting left out keeps the one already there."""
    if not isinstance(raw, dict):
        raise ConfigError("a server is an object")
    old, made, where = old or {}, {}, raw.get("where")
    if where is None:
        made = {k: old.get(k) for k in ("command", "url", "env", "key")}
    elif not isinstance(where, str) or len(where) > 20_000 or not where.strip():
        raise ConfigError("Give the command that starts the server, or its address")
    elif where.strip().startswith("{"):
        made = pasted(where)
    elif re.match(r"https?://", where.strip()):
        made = {"url": where.strip(), "command": []}
    else:
        made = {"command": split(where), "url": ""}
    url = urllib.parse.urlsplit(made["url"] or "")
    if made["url"] and (url.scheme not in ("http", "https") or not url.hostname or url.username):
        raise ConfigError("Give the server's whole address, like http://127.0.0.1:3000/mcp")
    if not made["url"] and not made["command"]:
        raise ConfigError("Give the command that starts the server, or its address")
    if [made["command"] or [], made["url"] or ""] != [old.get("command"), old.get("url")]:
        old = {k: old[k] for k in ("id", "name") if k in old}  # another server: it isn't given the last one's key
    env = raw.get("env")
    if isinstance(env, str):
        rows = [r.strip() for r in env.splitlines() if r.strip()]
        if not all(re.match(r"[A-Za-z_]\w*=", r) for r in rows):
            raise ConfigError("Write each setting on a line of its own, as NAME=value")
        env = dict(r.split("=", 1) for r in rows)
    key, on = raw.get("key"), raw.get("on", old.get("on"))
    name = str(raw.get("name") or made.get("name") or old.get("name") or "").strip()[:60]
    if on is not None and (not isinstance(on, list) or not all(isinstance(t, str) for t in on)):
        raise ConfigError("on lists the tools a model may use")
    return {"id": old.get("id") or secrets.token_hex(4), "name": name or url.hostname or Path(made["command"][0]).stem,
            "command": made["command"] or [], "url": made["url"] or "", "on": on,
            "env": env if isinstance(env, dict) else made.get("env") or old.get("env") or {},
            "key": str(key).strip() if key is not None else made.get("key") or old.get("key") or "",
            "shared": bool(raw.get("shared", old.get("shared"))),
            **{k: step(raw[k], k) if k in raw else old.get(k) for k in ("before", "after")}}


class Servers:
    """mcp.json, readable by its owner only: a key or a setting in it can be a secret."""

    def __init__(self, folder: Path) -> None:
        self.path, self.items, self.seen = folder / "mcp.json", {}, {PRACTICE["id"]: shown(practice.TOOLS)}
        """`seen` is what each server's tools were when it was last asked."""
        if self.path.exists():
            with contextlib.suppress(ValueError, KeyError, TypeError):
                self.items = {s["id"]: s for s in json.loads(self.path.read_text("utf-8"))["servers"]}

    def one(self, id: str) -> dict:
        if id == PRACTICE["id"]:
            return PRACTICE
        if id not in self.items:
            raise LookupError("there's no such server")
        return self.items[id]

    def _save(self) -> None:
        partial = self.path.with_suffix(".partial")
        with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump({"servers": list(self.items.values())}, f, indent=1)
        os.replace(partial, self.path)

    def start(self, id: str) -> dict:
        """Add one of the starters (starters.py), or bring it back to how it comes."""
        one = next((s for s in starters.STARTERS if s["id"] == id), None)
        if one is None:
            raise LookupError("there's no such starter")
        self.items[id] = check_server({"where": joined(one["command"]), **{k: one[k] for k in ("name", "on", "shared", "before", "after") if k in one}}
                                      ) | {"id": id}
        self._save()
        return self.items[id]

    def put(self, raw: dict) -> dict:
        server = check_server(raw, self.items.get(str(raw.get("id") or "")))
        self.items[server["id"]] = server
        self._save()
        return server

    def remove(self, id: str) -> None:
        self.seen.pop(id, None)
        if self.items.pop(id, None) is not None:
            self._save()

    def public(self) -> list[dict]:
        """The servers as the page sees them: whether there's a key and which settings, never what they are."""
        return [{"id": s["id"], "name": s["name"], "builtin": bool(s.get("builtin")), "on": s["on"], "has_key": bool(s["key"]),
                 "settings": sorted(s["env"]), "tools": self.seen.get(s["id"]), "shared": bool(s.get("shared")),
                 **{k: (s.get(k) or {}).get("tool") for k in ("before", "after")},
                 "where": "Comes with the lab" if s.get("builtin") else s["url"] or joined(s["command"])}
                for s in (PRACTICE, *self.items.values())]

    async def look(self, session: aiohttp.ClientSession, id: str) -> list[dict]:
        """Start it, ask what tools it has, and stop it. The first time, those it says only read are switched on."""
        server = self.one(id)
        async with connect(server, session) as link:
            tools = link.tools
        self.seen[id] = shown(tools)
        if server["on"] is None and not server.get("builtin"):
            self.put({"id": id, "on": [t["name"] for t in tools if reads(t)]})
        return self.seen[id]


def reads(tool: dict) -> bool:
    """Whether the server says a tool only reads. It's the server's word, so the owner has the last one."""
    return (tool.get("annotations") or {}).get("readOnlyHint") is True


def shown(tools: list[dict]) -> list[dict]:
    return [{"name": t["name"], "what": str(t.get("description") or t.get("title") or "")[:600], "reads": reads(t)} for t in tools]


# ---------- the messages ----------
def _meta(version: str) -> dict:
    return {"io.modelcontextprotocol/protocolVersion": version, "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {"name": "gpulab", "version": __version__}}


def _header(value: str) -> str:
    """A value as a header may hold it: anything but plain text goes in Base64, marked as such."""
    if re.fullmatch(r"[\x21-\x7e]([\x20-\x7e\t]*[\x21-\x7e])?", value) and not re.fullmatch(r"=\?base64\?.*\?=", value):
        return value
    return f"=?base64?{base64.b64encode(value.encode()).decode()}?="


def mirrored(schema: dict) -> list[tuple[tuple[str, ...], str]] | None:
    """The arguments a server wants as headers too, as (where in the arguments, the header's name). None when its
    description of them breaks the rules, and then the tool can't be used."""
    found: list = []

    def walk(node, path: tuple[str, ...], plain: bool) -> bool:
        if isinstance(node, list):
            return all(walk(n, path, False) for n in node)
        if not isinstance(node, dict):
            return True
        if "x-mcp-header" in node:
            name = node["x-mcp-header"]
            if not plain or not path or not isinstance(name, str) or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name) \
                    or node.get("type") not in ("string", "integer", "boolean") or name.lower() in {n.lower() for _, n in found}:
                return False
            found.append((path, name))
        for key, value in node.items():
            if key == "properties" and isinstance(value, dict):
                if not all(walk(v, (*path, k), plain) for k, v in value.items()):
                    return False
            elif key not in ("default", "examples", "enum", "const") and not walk(value, path, False):
                return False
        return True
    return found if walk(schema, (), True) else None


def said(result: dict) -> str:
    """A tool's result as text, which is all a language model here is given."""
    parts = []
    for part in result.get("content") or []:
        kind, inside = part.get("type"), part.get("resource") or {}
        parts.append(str(part.get("text") or "") if kind == "text" else str(inside.get("text") or f"[{inside.get('uri', 'a file')}]")
                     if kind == "resource" else str(part.get("uri") or "[a link]") if kind == "resource_link" else f"[{kind}]")
    if not parts and result.get("structuredContent") is not None:
        parts = [json.dumps(result["structuredContent"], ensure_ascii=False)]
    text = "\n".join(parts)
    return text if len(text) <= SAID else f"{text[:SAID]}\n[The rest is left out: {len(text):,} characters]"


class Link:
    """One connection. `tools` are the server's, once it's open."""

    def __init__(self, server: dict) -> None:
        self.server, self.tools, self.version, self.number = server, [], "", 0

    @property
    def modern(self) -> bool:
        return self.version in MODERN

    def _message(self, method: str, params: dict, version: str) -> dict:
        self.number += 1
        return {"jsonrpc": "2.0", "id": self.number, "method": method,
                "params": {**params, "_meta": _meta(version)} if version in MODERN else params}

    @staticmethod
    def _result(got: dict) -> dict:
        error = got.get("error")
        if error:
            data = error.get("data") if isinstance(error.get("data"), dict) else {}
            raise McpError(str(error.get("message") or "The server refused")[:500], error.get("code") or 0,
                           tuple(data.get("supported") or ()))
        return got.get("result") or {}

    def _agree(self, supported) -> None:
        self.version = next((v for v in MODERN if v in supported), "")
        if not self.version and not any(v in LEGACY for v in supported):
            raise McpError(f"{self.server['name']} speaks only MCP {', '.join(map(str, supported)) or 'of an unknown version'}, "
                           f"which this lab doesn't")

    def _greeting(self) -> dict:
        return {"protocolVersion": LEGACY[0], "capabilities": {}, "clientInfo": {"name": "gpulab", "version": __version__}}

    def _greeted(self, result: dict) -> None:
        self.version = str(result.get("protocolVersion"))
        if self.version not in LEGACY:
            raise McpError(f"{self.server['name']} speaks MCP {self.version}, which this lab doesn't")

    async def ask(self, method: str, params: dict, limit: float = CALL) -> dict:
        raise NotImplementedError

    async def _list(self) -> None:
        cursor, seen = None, []
        for _ in range(50):
            got = await self.ask("tools/list", {"cursor": cursor} if cursor else {})
            seen += [t for t in got.get("tools") or [] if isinstance(t, dict) and isinstance(t.get("name"), str)]
            cursor = got.get("nextCursor")
            if not cursor:
                break
        self.tools = seen

    async def call(self, name: str, arguments: dict, limit: float = CALL) -> tuple[str, bool]:
        """(what it said, whether it worked)"""
        got = await self.ask("tools/call", {"name": name, "arguments": arguments}, limit)
        if got.get("resultType") == "input_required":
            return "This tool stopped to ask a person something, and nobody is here to answer.", False
        return said(got) or "Done.", not got.get("isError")


class Command(Link):
    """A server run on this computer, a line of JSON each way."""

    def __init__(self, server: dict, folder: Path | None) -> None:
        super().__init__(server)
        self.folder, self.process, self.waiting, self.heard, self.readers = folder, None, {}, deque(maxlen=30), []

    async def _run(self) -> None:
        lab = str(files("gpulab").joinpath("data"))
        parts = [p.replace("{folder}", str(self.folder or "")).replace("{lab}", lab) for p in self.server["command"]]
        self.heard.clear()
        program = shutil.which(parts[0], path=paths())  # on Windows, npx is npx.cmd
        if program is None:
            raise McpError(f"There's no {parts[0]} on this computer, which {self.server['name']} is started with")
        kept = {k: v for k, v in os.environ.items() if k.upper() in PASSED_ON or k.startswith("LC_")} | {"PATH": paths()}
        hidden = {"creationflags": 0x08000000} if os.name == "nt" else {}  # no console window
        try:
            self.process = await asyncio.create_subprocess_exec(
                program, *parts[1:], stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=self.folder, env=kept | self.server["env"], limit=32 << 20, start_new_session=os.name != "nt", **hidden)
        except OSError as err:
            raise McpError(f"{self.server['name']} didn't start: {err}") from None
        self.readers = [asyncio.create_task(self._read(self.process)), asyncio.create_task(self._listen(self.process))]

    async def _listen(self, process) -> None:
        with contextlib.suppress(ValueError, OSError):
            async for line in process.stderr:
                self.heard.append(line.decode("utf-8", "replace").strip())

    async def _read(self, process) -> None:
        with contextlib.suppress(ValueError, OSError):  # a line past the limit
            async for line in process.stdout:
                try:
                    got = json.loads(line)
                except ValueError:
                    continue  # some print a greeting first
                if not isinstance(got, dict):
                    continue
                if "method" in got and "id" in got:  # an older server may ask things too: it gets a plain no
                    await self._write({"jsonrpc": "2.0", "id": got["id"], **({"result": {}} if got["method"] == "ping" else {
                        "error": {"code": -32601, "message": "Not something this client does"}})})
                elif got.get("id") in self.waiting and not self.waiting[got["id"]].done():
                    self.waiting[got["id"]].set_result(got)
        for future in self.waiting.values():
            if not future.done():
                future.set_exception(McpError(self._gone()))

    def _gone(self) -> str:
        last = [t for t in self.heard if t][-3:]
        return f"{self.server['name']} stopped" + (f": {' '.join(last)[-400:]}" if last else " without saying why")

    async def _write(self, message: dict) -> None:
        with contextlib.suppress(ConnectionError, RuntimeError):  # that it's gone is said by the reader
            self.process.stdin.write(json.dumps(message).encode() + b"\n")
            await self.process.stdin.drain()

    async def _send(self, method: str, params: dict, version: str) -> tuple[int, asyncio.Future]:
        message = self._message(method, params, version)
        future = self.waiting[message["id"]] = asyncio.get_running_loop().create_future()
        if self.readers[0].done():
            future.set_exception(McpError(self._gone()))
        await self._write(message)
        return message["id"], future

    async def open(self) -> None:
        await self._run()
        _, probe = await self._send("server/discover", {}, MODERN[0])
        try:
            async with asyncio.timeout(START):
                await self._meet(probe)
                await self._list()
        except TimeoutError:
            last = " ".join(t for t in self.heard if t)[-300:]
            raise McpError(f"{self.server['name']} didn't answer in {START:.0f} seconds{f': {last}' if last else ''}") from None

    async def _meet(self, probe: asyncio.Future) -> None:
        """Newer servers answer the probe. Older ones refuse it, say nothing, or fall over, and then get the older greeting."""
        await asyncio.wait([probe], timeout=PROBE)
        if probe.done():
            try:
                self._agree(self._result(probe.result()).get("supportedVersions") or ())
                if self.modern:
                    return
            except McpError as err:
                if err.code in ERRORS:
                    self._agree(err.supported)
                    if self.modern:
                        return
                elif self.readers[0].done():
                    await self._end()
                    await self._run()
        _, hello = await self._send("initialize", self._greeting(), "")
        await asyncio.wait([hello, *([] if probe.done() else [probe])], return_when=asyncio.FIRST_COMPLETED)
        if probe.done() and not probe.exception() and "result" in probe.result() and not (hello.done() and "result" in hello.result()):
            self._agree(probe.result()["result"].get("supportedVersions") or ())  # it was only slow to start
            hello.cancel()
            return
        self._greeted(self._result(await hello))
        await self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def ask(self, method: str, params: dict, limit: float = CALL) -> dict:
        id, future = await self._send(method, params, self.version)
        try:
            async with asyncio.timeout(limit):
                return self._result(await future)
        except TimeoutError:
            await self._write({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": id, "reason": "Too slow"}})
            raise McpError(f"{self.server['name']} didn't answer in {limit:.0f} seconds") from None
        finally:
            self.waiting.pop(id, None)

    async def _end(self) -> None:
        """Close its input, which asks it to go, and see that it does: it and whatever it started."""
        process, self.process = self.process, None
        if process is None:
            return
        with contextlib.suppress(ConnectionError, RuntimeError, OSError):
            process.stdin.close()
        try:
            async with asyncio.timeout(2):
                await process.wait()
        except TimeoutError:
            pass
        with contextlib.suppress(ProcessLookupError, PermissionError):
            if os.name != "nt":
                os.killpg(process.pid, 9)  # npx leaves its server behind otherwise
            elif process.returncode is None:
                done = await asyncio.create_subprocess_exec("taskkill", "/T", "/F", "/PID", str(process.pid), stdout=asyncio.subprocess.DEVNULL,
                                                            stderr=asyncio.subprocess.DEVNULL, creationflags=0x08000000)
                await done.wait()
        await process.wait()
        for reader in self.readers:
            reader.cancel()
        await asyncio.gather(*self.readers, return_exceptions=True)

    async def close(self) -> None:
        await asyncio.shield(self._end())


class Address(Link):
    """A server at an address: every message is a POST, answered with JSON or a stream of events."""

    def __init__(self, server: dict, session: aiohttp.ClientSession) -> None:
        super().__init__(server)
        self.session, self.id, self.headers = session, "", {}

    async def _post(self, message: dict, version: str, limit: float, extra: dict | None = None) -> tuple[int, dict]:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **(extra or {})}
        if version:
            headers["MCP-Protocol-Version"] = version
        if version in MODERN:
            headers["Mcp-Method"] = message["method"]
        if self.id:
            headers["Mcp-Session-Id"] = self.id
        if self.server["key"]:
            headers["Authorization"] = f"Bearer {self.server['key']}"
        try:
            async with self.session.post(self.server["url"], json=message, headers=headers, allow_redirects=False,
                                         timeout=aiohttp.ClientTimeout(total=limit, sock_connect=15)) as r:
                self.id = r.headers.get("Mcp-Session-Id", self.id) if version not in MODERN else ""
                if r.status in (401, 403):
                    raise McpError(f"{self.server['name']} wants a key" + (", and refused this one" if self.server["key"] else
                                   ". One that signs you in through a browser can't be used here"), r.status)
                if r.content_type == "text/event-stream":
                    return r.status, await self._events(r, message.get("id"), version)
                text = await r.text()
                try:
                    got = json.loads(text) if text else {}
                except ValueError:
                    got = {}
                return r.status, got if isinstance(got, dict) else {}
        except TimeoutError:
            raise McpError(f"{self.server['name']} didn't answer in {limit:.0f} seconds") from None
        except aiohttp.ClientError as err:
            raise McpError(f"Can't reach {self.server['name']}: {err or type(err).__name__}") from None

    async def _events(self, r: aiohttp.ClientResponse, id, version: str) -> dict:
        """The answer to message `id`, from among the events."""
        data, rest = [], b""
        async for piece in r.content.iter_any():
            *lines, rest = (rest + piece).split(b"\n")
            if len(rest) > 32 << 20:
                raise McpError(f"{self.server['name']} sent more than the lab will read")
            for line in lines:
                line = line.rstrip(b"\r")
                if line.startswith(b"data:"):
                    data.append(line[5:].removeprefix(b" "))
                elif not line and data:
                    try:
                        got = json.loads(b"\n".join(data))
                    except ValueError:
                        got = None
                    data = []
                    if isinstance(got, dict) and got.get("id") == id and "method" not in got:
                        return got
        raise McpError(f"{self.server['name']} hung up before it answered")

    async def open(self) -> None:
        message = self._message("server/discover", {}, MODERN[0])
        status, got = await self._post(message, MODERN[0], START)
        try:
            found = self._result(got)
            if status < 400 and "supportedVersions" in found:
                self._agree(found["supportedVersions"])
        except McpError as err:
            if err.code in ERRORS:
                self._agree(err.supported)
        if not self.modern:
            status, got = await self._post(self._message("initialize", self._greeting(), ""), "", START)
            if status >= 400 and "error" not in got:
                raise McpError(f"{self.server['name']} answered HTTP {status}, which isn't MCP. Is it the whole address, /mcp and all?")
            self._greeted(self._result(got))
            await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, self.version, CALL)
        await self._list()
        self.headers = {t["name"]: mirrored(t.get("inputSchema") or {}) for t in self.tools} if self.modern else {}
        self.tools = [t for t in self.tools if self.headers.get(t["name"], []) is not None]

    async def ask(self, method: str, params: dict, limit: float = CALL) -> dict:
        extra = {}
        if self.modern and method == "tools/call":
            extra["Mcp-Name"] = _header(params["name"])
            for path, name in self.headers.get(params["name"]) or []:
                value = params["arguments"]
                for step in path:
                    value = value.get(step) if isinstance(value, dict) else None
                if value is not None:
                    extra[f"Mcp-Param-{name}"] = _header(str(value).lower() if isinstance(value, bool) else str(value))
        status, got = await self._post(self._message(method, params, self.version), self.version, limit, extra)
        if status >= 400 and "error" not in got:
            raise McpError(f"{self.server['name']} answered HTTP {status}")
        return self._result(got)

    async def close(self) -> None:
        if self.id:
            with contextlib.suppress(aiohttp.ClientError, TimeoutError):
                async with self.session.delete(self.server["url"], headers={"Mcp-Session-Id": self.id, "MCP-Protocol-Version": self.version},
                                               timeout=aiohttp.ClientTimeout(total=5)):
                    pass


@contextlib.asynccontextmanager
async def connect(server: dict, session: aiohttp.ClientSession, folder: Path | None = None):
    link = Address(server, session) if server["url"] else Command(server, folder)
    try:
        await link.open()
        yield link
    finally:
        await link.close()


# ---------- what a model is given ----------
class Hands:
    """The tools of one side for one prompt, from every server picked, and what it did with them."""

    def __init__(self) -> None:
        self.tools: list[dict] = []
        self.links: dict[str, tuple[Link, str]] = {}
        self.acts: list[dict] = []
        self.last: list = []

    def take(self, link: Link, on: list[str] | None) -> None:
        for tool in link.tools:
            if on is not None and tool["name"] not in on:
                continue
            if len(self.tools) >= TOOLS:
                raise McpError(f"That's more than {TOOLS} tools. Switch some off: models lose their way among so many")
            plain = re.sub(r"[^\w-]", "_", tool["name"], flags=re.ASCII)[:56]
            name = next(n for n in (plain, *(f"{plain}_{i}" for i in range(2, 99))) if n not in self.links)
            self.links[name] = (link, tool["name"])
            schema = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {"type": "object"}
            self.tools.append({"type": "function", "function": {
                "name": name, "description": str(tool.get("description") or tool.get("title") or tool["name"])[:4000],
                "parameters": {k: v for k, v in schema.items() if k != "$schema"}}})

    async def call(self, name: str, arguments: str) -> str:
        """Do what the model asked, and hand back what it should be told. What goes wrong is the model's to deal with."""
        began, ok = asyncio.get_running_loop().time(), False
        try:
            given = json.loads(arguments or "{}")
        except ValueError:
            given = None
        if name not in self.links:
            text = f"There's no tool called {name}."
        elif not isinstance(given, dict):
            text = "The arguments weren't a JSON object."
        else:
            link, real = self.links[name]
            try:
                text, ok = await link.call(real, given)
            except McpError as err:
                text = f"The tool failed: {err}"
        self.acts.append({"tool": name, "given": (arguments or "")[:4000], "said": text[:4000], "ok": ok,
                          "seconds": round(asyncio.get_running_loop().time() - began, 2)})
        return text


    async def finish(self) -> str:
        """Take the steps that come after a turn, like keeping what was made. (what went wrong, if anything did)"""
        wrong = []
        for link, step, folder in self.last:
            try:
                await _take(link, step, folder)
            except McpError as err:
                wrong.append(f"{link.server['name']} couldn't keep what was made: {err}")
        return " ".join(wrong)


async def _take(link: Link, step: dict, folder: Path | None) -> None:
    """One step around a turn. {folder} in it becomes the side's folder, with / on every system so it can stand in code."""
    def filled(value):
        if isinstance(value, str):
            return value.replace("{folder}", folder.as_posix() if folder else "")
        if isinstance(value, dict):
            return {k: filled(v) for k, v in value.items()}
        return [filled(v) for v in value] if isinstance(value, list) else value
    text, ok = await link.call(step["tool"], filled(step["arguments"]), STEP)
    with contextlib.suppress(ValueError):
        got = json.loads(text)  # some say it only in what they send back
        if isinstance(got, dict) and got.get("status") == "error":
            text, ok = str(got.get("message") or text), False
    if not ok:
        last = text.strip().splitlines()[-1] if text.strip() else "It didn't say why"
        raise McpError(re.sub(r"^\w*(Error|Exception): ", "", last)[:400])


@contextlib.asynccontextmanager
async def hands(servers: list[dict], session: aiohttp.ClientSession, folder: Path | None):
    """The tools of every server given, each freshly started, all stopped again at the end."""
    made = Hands()
    try:
        async with contextlib.AsyncExitStack() as stack:
            for server in servers:
                if folder and not server["url"]:
                    folder.mkdir(parents=True, exist_ok=True)
                link = await stack.enter_async_context(connect(server, session, folder if not server["url"] else None))
                made.take(link, server["on"])
                if server.get("before"):
                    try:
                        await _take(link, server["before"], folder)
                    except McpError as err:
                        raise McpError(f"{server['name']} isn't ready: {err}") from None
                if server.get("after"):
                    made.last.append((link, server["after"], folder))
            yield made
    finally:  # only now has everything working in it stopped, which Windows insists on
        if folder:
            with contextlib.suppress(OSError):  # it has something in it, or was never made
                folder.rmdir()
