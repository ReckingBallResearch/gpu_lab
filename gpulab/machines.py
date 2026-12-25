"""A machine under test: how it's reached, what it serves, and how its cards are doing.

A model server that listens on its own machine only is reached through an SSH tunnel, opened here with the computer's own
`ssh` and its saved keys, never a password. The server's key can be read over the same SSH, and is then kept in memory only.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import time
import urllib.parse
from collections import deque
from pathlib import Path

import aiohttp

from .engine import Engine, EngineError
from .packs import HEADER_BYTES, LATER_PART, Pack, PackError, parse_header, scan

GIB = 1 << 30
SMI = "nvidia-smi --query-gpu=index,name,memory.used,memory.total,utilization.gpu,power.draw,temperature.gpu " \
      "--format=csv,noheader,nounits"
SSH = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8")
LOAD_TIMEOUT = 1800.0
BUSY_TIMEOUT = 60.0  # how long a load waits for the server to finish what it was doing
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
"""On Windows, a program started from an app with no console would flash one of its own."""
_SAMPLE = re.compile(r"^(basalt_\w+)(?:\{(.*)\})?\s+(\S+)")
_LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


class MachineError(RuntimeError):
    pass


async def run(*command: str, timeout: float = 15.0) -> bytes:
    try:
        process = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.DEVNULL,
                                                       stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                       **QUIET)
    except OSError as err:
        raise MachineError(f"{command[0]} can't be run: {err}") from None
    try:
        out, err = await asyncio.wait_for(process.communicate(), timeout)
    except TimeoutError:
        raise MachineError(f"{command[0]} didn't finish in {timeout:.0f} s") from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        said = err.decode("utf-8", "replace").strip().splitlines()
        raise MachineError(said[-1] if said else f"{command[0]} failed")
    return out


def read_cards(text: str) -> list[dict]:
    """nvidia-smi's lines, as cards. A figure a card doesn't report is None."""
    def number(value: str) -> float | None:
        try:
            return float(value)
        except ValueError:
            return None

    cards = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 7 or number(parts[3]) is None:
            continue
        cards.append({"index": int(number(parts[0]) or 0), "name": re.sub(r"^NVIDIA (GeForce )?", "", parts[1]),
                      "used": (number(parts[2]) or 0) / 1024, "total": number(parts[3]) / 1024,
                      "busy": number(parts[4]), "power": number(parts[5]), "temp": number(parts[6])})
    return cards


def read_metrics(text: str) -> dict:
    """Basalt's /metrics (Prometheus text): each card's memory, the experts held in RAM, the slots."""
    cards: dict[str, dict] = {}
    out: dict = {}
    for line in text.splitlines():
        match = _SAMPLE.match(line)
        if not match:
            continue
        name, labels, value = match[1], dict(_LABEL.findall(match[2] or "")), match[3]
        try:
            number = float(value)
        except ValueError:
            continue
        if name == "basalt_ram_experts_bytes":
            out["ram_experts"] = out.get("ram_experts", 0) + number / GIB
        elif name == "basalt_request_slots":
            out["slots"] = int(number)
        elif name.startswith("basalt_gpu_memory_") and "gpu" in labels:
            card = cards.setdefault(labels["gpu"], {"index": int(labels["gpu"]) if labels["gpu"].isdigit() else 0,
                                                    "name": "", "used": 0.0, "total": 0.0})
            if labels.get("name"):
                card["name"] = re.sub(r"^NVIDIA (GeForce )?", "", labels["name"])
            if name == "basalt_gpu_memory_used_bytes":
                card["used"] = number / GIB
            elif name == "basalt_gpu_memory_total_bytes":
                card["total"] = number / GIB
            elif name == "basalt_gpu_memory_part_bytes" and labels.get("part") == "kv":
                card["context"] = card.get("context", 0) + number / GIB
    out["cards"] = [c for c in sorted(cards.values(), key=lambda c: c["index"]) if c["total"]]
    return out


def strip_comments(text: str) -> str:
    """JSON with // comments (Basalt's config takes them), as plain JSON."""
    return re.sub(r'("(?:[^"\\]|\\.)*")|//[^\n]*', lambda m: m[1] or "", text)


def config_packs(text: str) -> dict[str, str]:
    """Which file each model name is, from a basalt_config.json."""
    try:
        models = json.loads(strip_comments(text)).get("models") or []
    except (ValueError, AttributeError):
        raise MachineError("its Basalt config isn't readable JSON") from None
    out = {}
    for m in models:
        if isinstance(m, dict) and isinstance(m.get("model"), str):
            file = re.split(r"[\\/]", m["model"])[-1]
            out[str(m.get("alias") or file)] = file
    return out


def config_gpus(text: str) -> dict[str, list[int]]:
    """Which cards a basalt_config.json puts each model on, where it says."""
    config = json.loads(strip_comments(text))
    base = (config.get("defaults") or {}) if isinstance(config.get("defaults"), dict) else {}
    out = {}
    for m in config.get("models") or []:
        if isinstance(m, dict) and isinstance(m.get("model"), str):
            said = str(m.get("gpu", base.get("gpu", "")))
            if re.fullmatch(r"\d+(,\d+)*", said):
                out[str(m.get("alias") or re.split(r"[\\/]", m["model"])[-1])] = [int(n) for n in said.split(",")]
    return out


class Machine:
    def __init__(self, config: dict, session: aiohttp.ClientSession) -> None:
        self.config, self.session = config, session
        self._tunnel: asyncio.subprocess.Process | None = None
        self._heard: deque[str] = deque(maxlen=20)  # what the tunnel's ssh said lately
        self._ears: asyncio.Task | None = None
        self._engine: Engine | None = None
        self._lock = asyncio.Lock()
        self._files: dict[str, str] | None = None
        self.gpus: dict[str, list[int]] = {}
        self._smi = True
        self.state: dict = {"ok": None, "models": [], "cards": [], "error": ""}

    @property
    def local(self) -> bool:
        host = urllib.parse.urlsplit(self.config["url"]).hostname or ""
        return not self.config["ssh"] and (host == "localhost" or host == "::1" or host.startswith("127."))

    async def over_ssh(self, command: str, timeout: float = 20.0) -> bytes:
        return await run(*SSH, "--", self.config["ssh"], command, timeout=timeout)

    async def _open_tunnel(self) -> str:
        """The server's address on this computer, through SSH."""
        url = urllib.parse.urlsplit(self.config["url"])
        port = url.port or (443 if url.scheme == "https" else 80)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            here = s.getsockname()[1]
        try:
            self._tunnel = await asyncio.create_subprocess_exec(
                *SSH, "-N", "-o", "LogLevel=INFO", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
                "-L", f"127.0.0.1:{here}:{url.hostname}:{port}", "--", self.config["ssh"],
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
                **QUIET)
        except OSError as err:
            raise MachineError(f"ssh can't be run: {err}") from None
        self._heard.clear()
        self._ears = asyncio.create_task(self._listen(self._tunnel.stderr))
        for _ in range(100):
            if self._tunnel.returncode is not None:
                await self._ears
                raise MachineError(f"SSH to {self.config['ssh']} failed: {self._heard[-1] if self._heard else 'no reason given'}")
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", here)
                writer.close()
                return f"{url.scheme}://127.0.0.1:{here}{url.path}"
            except OSError:
                await asyncio.sleep(0.1)
        await self.close()
        raise MachineError(f"SSH to {self.config['ssh']} didn't connect in 10 s")

    async def _listen(self, stderr: asyncio.StreamReader) -> None:
        """Keep up with the tunnel's ssh for as long as it runs: it says why a connection wasn't passed on, and would stop
        at a full pipe if nobody read it."""
        while line := await stderr.readline():
            if said := line.decode("utf-8", "replace").strip():
                self._heard.append(said)

    async def _why(self, err: Exception) -> str:
        """What went wrong, in terms of what the owner typed: never the tunnel's own address, which means nothing to them."""
        said, status = str(err), getattr(err, "status", 0)
        if status == 401:
            if not self._engine or not self._engine.headers:
                return "It asks for a key and none is set. Choose Edit, and give the key or the file it's in"
            return f"{said}. It was sent " + ("the key saved here" if self.config["key"] else f"what {self.config['key_path']} holds")
        if status or not self.config["ssh"] or not isinstance(err, EngineError):
            return said
        await asyncio.sleep(0.3)  # ssh's own words can come just after the connection drops
        there, name = urllib.parse.urlsplit(self.config["url"]).netloc, self.config["ssh"]
        refused = next((h for h in reversed(self._heard) if "open failed" in h), "")
        if "prohibited" in refused:
            return f"SSH to {name} works, but that machine doesn't allow tunnels (AllowTcpForwarding in its sshd_config)"
        if refused:
            return f"SSH to {name} works, but nothing answers at {there} on that machine. Check the address, and that the server is running"
        return said.replace(urllib.parse.urlsplit(self._engine.url).netloc, f"{there} through {name}") if self._engine else said

    async def _key(self) -> str:
        path = self.config["key_path"]
        if self.config["key"] or not path:
            return self.config["key"]
        try:
            if self.config["ssh"]:
                return (await self.over_ssh(f"cat -- {shlex.quote(path)}")).decode().strip()
            return Path(path).expanduser().read_text("utf-8").strip()
        except (OSError, UnicodeDecodeError, MachineError) as err:
            raise MachineError(f"The key at {path} couldn't be read: {err}") from None

    async def engine(self) -> Engine:
        async with self._lock:
            if self._tunnel is not None and self._tunnel.returncode is not None:
                self._engine = self._tunnel = None  # the connection dropped (sleep, network): open another
            if self._engine is None:
                url = await self._open_tunnel() if self.config["ssh"] else self.config["url"]
                try:
                    self._engine = Engine(self.session, url, await self._key())
                except MachineError:
                    await self.close()
                    raise
            return self._engine

    async def close(self) -> None:
        self._engine = None
        tunnel, self._tunnel = self._tunnel, None
        if tunnel is not None and tunnel.returncode is None:
            tunnel.terminate()
            try:
                await asyncio.wait_for(tunnel.wait(), 3)
            except TimeoutError:
                tunnel.kill()
        if self._ears is not None:
            self._ears.cancel()
            self._ears = None

    async def files(self) -> dict[str, str]:
        """Which file each model is: the server's own config when its path is given, then what the owner said."""
        if self._files is None:
            path, found = self.config["config_path"], {}
            if path:
                text = (await self.over_ssh(f"cat -- {shlex.quote(path)}")).decode("utf-8", "replace") \
                    if self.config["ssh"] else Path(path).expanduser().read_text("utf-8")
                found, self.gpus = config_packs(text), config_gpus(text)
            self._files = found
        return {**self._files, **self.config["packs"]}

    async def cards(self) -> dict:
        """The cards now: nvidia-smi where it can be run, and Basalt's own figures (the context's share, the experts
        in RAM). {"cards": [...], "ram_experts": GiB or None}"""
        found: dict = {"cards": [], "ram_experts": None, "slots": None}
        try:
            found |= read_metrics(await (await self.engine()).get("/metrics?format=prometheus", text=True))
        except (EngineError, MachineError):
            pass
        if self._smi and not self.config["simulated"] and (self.config["ssh"] or (self.local and shutil.which("nvidia-smi"))):
            try:
                text = await self.over_ssh(SMI) if self.config["ssh"] else await run(*SMI.split())
                context = {c["index"]: c.get("context") for c in found["cards"]}
                found["cards"] = [{**c, "context": context.get(c["index"])}
                                  for c in read_cards(text.decode("utf-8", "replace"))] or found["cards"]
            except MachineError:
                self._smi = False  # not there; asked again when the machine is next saved or checked by hand
        if not found["cards"]:
            found["cards"] = [{"index": i, "name": c["name"], "used": None, "total": c["gib"]}
                              for i, c in enumerate(self.config["cards"])]
        return found

    async def look(self, afresh: bool = False) -> dict:
        """The machine's state, for the page. Never raises: what's wrong is in `error`."""
        if afresh:
            self._files, self._smi = None, True
        try:
            engine = await self.engine()
            models = await engine.models()
            note = ""
            try:
                files = await self.files()
            except (MachineError, OSError, UnicodeDecodeError) as err:
                files, note = self.config["packs"], f"Its config couldn't be read: {err}"
            for m in models:
                m["gpus"] = self.gpus.get(m["name"])
                m["file"] = files.get(m["name"]) or (m["name"] if m["name"].endswith((".basalt", ".gguf")) else "")
            owner = next((m["owner"] for m in models if m["owner"]), "")
            seen = await self.cards()
            self._heard.clear()
            self.state = {"ok": True, "error": "", "note": note, "at": time.time(),
                          "engine": {"basalt": "Basalt", "vllm": "vLLM", "llamacpp": "llama.cpp"}.get(owner, owner),
                          "can_load": owner == "basalt" and self.config["may_load"], "models": models, **seen}
        except (EngineError, MachineError) as err:
            self.state = {**self.state, "ok": False, "error": await self._why(err), "at": time.time()}
        return self.state

    async def load(self, model: str, say=None) -> None:
        """Have Basalt load a model and wait until it has. Anything already running there finishes first."""
        if not self.config["may_load"]:
            raise MachineError(f"{self.config['name']} is set to test only what it already has loaded")
        engine = await self.engine()
        start = time.monotonic()
        while True:
            try:
                await engine.post("/v1/load", {"model": model}, timeout=LOAD_TIMEOUT)
                break
            except EngineError as err:
                if not err.status:  # a long load can outlast the connection: what it says below is what counts
                    break
                if err.status != 409 or time.monotonic() - start > BUSY_TIMEOUT:
                    raise MachineError(f"{model} didn't load: {err}") from None
            await asyncio.sleep(1)  # 409: a request or another load is still ending there
        while time.monotonic() - start < LOAD_TIMEOUT:
            row = next((m for m in await engine.models() if m["name"] == model), None)
            if row is None:
                raise MachineError(f"{self.config['name']} has no model called {model}")
            if row["state"] == "loaded":
                await self.look()
                return
            if row["state"] == "failed":
                raise MachineError(f"{model} didn't load: {row['error'] or 'the server gave no reason'}")
            if say:
                say(f"Loading {model}, {time.monotonic() - start:.0f} s")
            await asyncio.sleep(0.2 if self.config["simulated"] else 1.5)
        raise MachineError(f"{model} didn't load in {LOAD_TIMEOUT / 60:.0f} minutes")

    async def unload(self, model: str) -> None:
        if not self.config["may_load"]:
            raise MachineError(f"{self.config['name']} is set to test only what it already has loaded")
        await (await self.engine()).post("/v1/unload", {"model": model}, timeout=120)
        await self.look()

    async def packs(self) -> tuple[list[Pack], list[str]]:
        """The model files in the machine's folder, over SSH when it's another machine."""
        folder = self.config["models_path"]
        if not folder:
            return [], []
        if not self.config["ssh"]:
            return scan(folder) if self.local else ([], [])
        where = shlex.quote(folder)
        found, problems = [], []
        try:
            listing = await self.over_ssh(f"cd -- {where} && for f in *.basalt *.gguf; do [ -f \"$f\" ] && "
                                          "printf '%s\\t%s\\n' \"$(wc -c < \"$f\")\" \"$f\"; done; true")
        except MachineError as err:
            return [], [f"{folder}: {err}"]
        for line in listing.decode("utf-8", "replace").splitlines():
            size, _, name = line.strip().partition("\t")
            if not size.isdigit() or LATER_PART.search(name):
                continue
            if name.endswith(".gguf"):
                found.append(Pack(name, int(size), "gguf", source=self.config["name"]))
                continue
            try:
                head = await self.over_ssh(f"head -c {HEADER_BYTES} -- {where}/{shlex.quote(name)}")
                found.append(parse_header(head, name, self.config["name"]))
            except (MachineError, PackError) as err:
                problems.append(f"{name}: {err}")
        return found, problems
