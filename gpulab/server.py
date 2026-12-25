"""The lab's own web server: the page, and the API behind it (docs/api.md).

It listens on this computer only, unless told otherwise with a token. Any page in any browser tab can send requests to
127.0.0.1, so a request must name this server as its host and, when it changes something, come from this server's own page
(or from a program, which sends no Origin) as JSON.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import math
import urllib.parse
from importlib.resources import files
from pathlib import Path

import aiohttp
from aiohttp import web

from . import __version__, compare, fit
from .config import ConfigError, Machines, public
from .engine import EngineError
from .machines import Machine, MachineError
from .packs import Pack, PackError, from_hugging_face
from .runner import Runner
from .store import Store, accept, brief, export
from .trials import registry

LOOK_EVERY = 5.0
CARD_SIZES = (6, 8, 10, 12, 16, 24, 32, 48, 96)
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Lab:
    def __init__(self, folder: Path, token: str = "", hosts: tuple[str, ...] = ()) -> None:
        self.machines_file, self.store, self.token = Machines(folder), Store(folder / "lab.db"), token
        self.hosts = {"127.0.0.1", "localhost", "::1", *hosts}
        self.session: aiohttp.ClientSession | None = None
        self.machines: dict[str, Machine] = {}
        self.runner = Runner(self.store, self.machine, self.tell)
        self.listeners: set[asyncio.Event] = set()
        self.local: dict[str, tuple[list[Pack], list[str]]] = {}
        self._tasks: list[asyncio.Task] = []

    # ---------- life ----------
    async def start(self, app: web.Application) -> None:
        self.session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0),
                                             headers={"User-Agent": f"gpulab/{__version__}"})
        for config in self.machines_file.items.values():
            self.machines[config["id"]] = Machine(config, self.session)
        self._tasks.append(asyncio.create_task(self._watch()))

    async def stop(self, app: web.Application) -> None:
        for event in self.listeners:
            event.set()
        await self.runner.stop()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await asyncio.gather(*(m.close() for m in self.machines.values()))
        await self.session.close()
        self.store.close()

    async def _watch(self) -> None:
        while True:
            await asyncio.gather(*(m.look() for m in list(self.machines.values())))
            self.tell()
            await asyncio.sleep(LOOK_EVERY)

    def tell(self) -> None:
        for event in self.listeners:
            event.set()

    def machine(self, id: str) -> Machine:
        if id not in self.machines:
            raise LookupError("there's no such machine")
        return self.machines[id]

    # ---------- what the page shows ----------
    def state(self) -> dict:
        return {"version": __version__, "machines": [{**public(m.config), "now": m.state} for m in self.machines.values()],
                "job": self.runner.job, "busy": self.runner.busy,
                "tests": [{"id": k, "name": m.NAME, "what": m.WHAT} for k, m in registry().items()]}

    def packs(self, card: float, context: int, kv: str) -> dict:
        """Every known and found pack, laid on a card of `card` GiB."""
        catalog, rows = fit.catalog(), []
        have: dict[str, set[str]] = {}
        for machine in self.machines.values():
            for model in machine.state["models"]:
                have.setdefault(model.get("file") or "", set()).add(machine.config["name"])
        found: dict[str, Pack] = {}
        for id, (packs, _) in self.local.items():
            for pack in packs:
                found[pack.file] = pack
                have.setdefault(pack.file, set()).add(self.machines[id].config["name"])
        known = {p["file"]: p for p in catalog["packs"]}
        for file in [*(f for f in found if f not in known), *known]:
            pack, info = found.get(file), known.get(file, {})
            sections, size = (pack.sections, pack.bytes) if pack else ({}, info["bytes"])
            parts = fit.split(file, sections, size)
            rows.append({"file": file, "bytes": size, "family": parts["family"], "sections": sections,
                         "where": sorted(have.get(file, ())), "fit": fit.fit(parts, card, context, kv),
                         "longest": fit.longest(parts, card, kv),
                         **{k: info.get(k) for k in ("quant", "bpw", "tier", "kld", "top1", "ppl", "repo")}})
        return {"card": card, "context": context, "kv": kv, "packs": rows, "read": catalog["read"], "note": catalog["note"],
                "families": [{k: f[k] for k in ("id", "name", "cut_name", "sources", "spills")} for f in catalog["families"]],
                "problems": [p for _, problems in self.local.values() for p in problems], "sizes": CARD_SIZES}


def number(value: str | None, default: float, low: float, high: float) -> float:
    try:
        got = float(value) if value else default
    except ValueError:
        got = default
    return default if math.isnan(got) else min(high, max(low, got))


def build(lab: Lab) -> web.Application:
    routes = web.RouteTableDef()

    @web.middleware
    async def guard(request: web.Request, handler):
        host = urllib.parse.urlsplit(f"//{request.host}").hostname or ""
        if host not in lab.hosts:
            return web.json_response({"error": "This address isn't one the lab answers at"}, status=403)
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("Origin")
            if origin is not None and urllib.parse.urlsplit(origin).netloc != request.host:
                return web.json_response({"error": "That request came from another page"}, status=403)
            if request.content_type != "application/json":
                return web.json_response({"error": "Send JSON"}, status=415)
        if lab.token and request.path.startswith("/api/"):
            given = request.headers.get("Authorization", "").removeprefix("Bearer ") or request.cookies.get("gpulab", "")
            if not hmac.compare_digest(given.encode(), lab.token.encode()):
                return web.json_response({"error": "This lab needs its token"}, status=401)
        try:
            response = await handler(request)
        except web.HTTPException:
            raise
        except (ValueError, ConfigError, PackError) as err:
            return web.json_response({"error": str(err)}, status=400)
        except LookupError as err:
            return web.json_response({"error": str(err.args[0]) if err.args else "Not found"}, status=404)
        except (EngineError, MachineError, aiohttp.ClientError, TimeoutError) as err:
            return web.json_response({"error": str(err) or "No answer"}, status=502)
        if not response.prepared:
            response.headers.setdefault("Content-Security-Policy", CSP)
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    async def body(request: web.Request) -> dict:
        try:
            got = await request.json()
        except ValueError:
            raise ValueError("That isn't JSON") from None
        if not isinstance(got, dict):
            raise ValueError("Send a JSON object")
        return got

    def ids(request: web.Request) -> list[int]:
        try:
            return [int(i) for i in request.query.get("ids", "").split(",") if i]
        except ValueError:
            raise ValueError("ids are run numbers, separated by commas") from None

    @routes.get("/")
    async def index(request: web.Request) -> web.Response:
        return static("index.html")

    def static(name: str) -> web.Response:
        path = files("gpulab").joinpath("web", *name.split("/"))
        suffix = "." + name.rsplit(".", 1)[-1]
        if suffix not in TYPES or ".." in name or not path.is_file():
            raise web.HTTPNotFound()
        kept = {"Cache-Control": "max-age=86400"} if suffix == ".woff2" else {}
        return web.Response(body=path.read_bytes(), content_type=TYPES[suffix], headers=kept,
                            charset=None if suffix == ".woff2" else "utf-8")

    @routes.get("/web/{name:[a-z0-9./-]+}")
    async def asset(request: web.Request) -> web.Response:
        return static(request.match_info["name"])

    @routes.get("/api/state")
    async def state(request: web.Request) -> web.Response:
        return web.json_response(lab.state())

    @routes.get("/api/events")
    async def events(request: web.Request) -> web.StreamResponse:
        """The state again whenever it changes, at most four times a second."""
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store"})
        await response.prepare(request)
        changed = asyncio.Event()
        lab.listeners.add(changed)
        try:
            while not lab.session.closed and request.transport is not None:
                changed.clear()
                await response.write(f"data: {json.dumps(lab.state())}\n\n".encode())
                await asyncio.sleep(0.25)
                await changed.wait()
        except ConnectionResetError:
            pass
        finally:
            lab.listeners.discard(changed)
        return response

    @routes.post("/api/signin")
    async def signin(request: web.Request) -> web.Response:  # the guard has checked the token already
        response = web.json_response({"ok": True})
        if lab.token:
            response.set_cookie("gpulab", lab.token, httponly=True, samesite="Strict", max_age=30 * 86400)
        return response

    # ---------- machines ----------
    @routes.post("/api/machines")
    async def save_machine(request: web.Request) -> web.Response:
        raw = await body(request)
        raw.pop("simulated", None)
        id = str(raw.get("id") or "")
        if lab.runner.uses(id):
            raise ValueError("That machine is being tested. Stop the tests first")
        config = lab.machines_file.put(raw)
        if config["id"] in lab.machines:
            await lab.machines[config["id"]].close()
        machine = lab.machines[config["id"]] = Machine(config, lab.session)
        lab.local.pop(config["id"], None)
        await machine.look(afresh=True)
        lab.tell()
        return web.json_response({**public(config), "now": machine.state})

    @routes.delete("/api/machines/{id}")
    async def drop_machine(request: web.Request) -> web.Response:
        id = request.match_info["id"]
        if lab.runner.uses(id):
            raise ValueError("That machine is being tested. Stop the tests first")
        machine = lab.machine(id)
        del lab.machines[id]
        lab.local.pop(id, None)
        await machine.close()
        lab.machines_file.remove(id)
        lab.tell()
        return web.json_response({"ok": True})

    @routes.post("/api/machines/{id}/{do:check|load|unload|packs}")
    async def act(request: web.Request) -> web.Response:
        machine, do = lab.machine(request.match_info["id"]), request.match_info["do"]
        if do in ("load", "unload"):
            if lab.runner.uses(machine.config["id"]):
                raise ValueError("That machine is being tested. Stop the tests first")
            model = str((await body(request)).get("model") or "")
            if not any(m["name"] == model for m in machine.state["models"]):
                raise LookupError(f"{machine.config['name']} has no model called {model}")
            await (machine.load(model) if do == "load" else machine.unload(model))
        if do == "packs":
            lab.local[machine.config["id"]] = await machine.packs()
        now = await machine.look(afresh=do == "check")
        lab.tell()
        return web.json_response(now)

    # ---------- packs ----------
    @routes.get("/api/packs")
    async def packs(request: web.Request) -> web.Response:
        q, kv = request.query, request.query.get("kv", "int8")
        if kv not in fit.KV:
            raise ValueError(f"kv is one of: {', '.join(fit.KV)}")
        return web.json_response(lab.packs(number(q.get("card"), 16, 1, 1024),
                                           int(number(q.get("context"), 32768, 0, 1 << 20)), kv))

    @routes.post("/api/packs/inspect")
    async def inspect(request: web.Request) -> web.Response:
        raw = await body(request)
        card, context = number(str(raw.get("card") or ""), 16, 1, 1024), int(number(str(raw.get("context") or ""), 32768, 0, 1 << 20))
        kv = raw.get("kv") if raw.get("kv") in fit.KV else "int8"
        found, problems = await from_hugging_face(lab.session, str(raw.get("where") or ""))
        return web.json_response({"packs": [
            {**p.public(), "fit": fit.fit(fit.split(p.file, p.sections, p.bytes), card, context, kv)} for p in found],
            "problems": problems})

    # ---------- tests ----------
    @routes.post("/api/bench/start")
    async def bench_start(request: web.Request) -> web.Response:
        raw = await body(request)
        entries = raw.get("entries")
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            raise ValueError("entries lists each machine and model")
        return web.json_response(lab.runner.start(entries, raw.get("tests") or [], raw.get("options") or {}))

    @routes.post("/api/bench/stop")
    async def bench_stop(request: web.Request) -> web.Response:
        await lab.runner.stop()
        return web.json_response({"job": lab.runner.job})

    # ---------- results ----------
    @routes.get("/api/runs")
    async def runs(request: web.Request) -> web.Response:
        return web.json_response({"runs": [brief(r) for r in lab.store.all()]})

    @routes.get(r"/api/runs/{id:\d+}")
    async def one_run(request: web.Request) -> web.Response:
        return web.json_response(lab.store.get(int(request.match_info["id"])))

    @routes.post(r"/api/runs/{id:\d+}")
    async def note_run(request: web.Request) -> web.Response:
        id = int(request.match_info["id"])
        lab.store.update(id, note=str((await body(request)).get("note") or "")[:500])
        return web.json_response(brief(lab.store.get(id)))

    @routes.delete(r"/api/runs/{id:\d+}")
    async def drop_run(request: web.Request) -> web.Response:
        run = lab.store.get(int(request.match_info["id"]))
        if run["status"] == "running":
            raise ValueError("That run is still going. Stop it first")
        lab.store.delete(run["id"])
        return web.json_response({"ok": True})

    @routes.get("/api/compare")
    async def compared(request: web.Request) -> web.Response:
        """Runs side by side. The first is what the others are measured from."""
        picked = [lab.store.get(i) for i in ids(request)[:8]]
        if not picked:
            raise ValueError("Pick at least one run")
        return web.json_response({"runs": picked, "against": compare.against(picked[0], picked[1:])})

    @routes.get("/api/export")
    async def exported(request: web.Request) -> web.Response:
        kind, wanted = request.query.get("as", "json"), ids(request)
        text, type_ = export([lab.store.get(i) for i in wanted] if wanted else lab.store.all(), kind)
        return web.Response(text=text, content_type=type_,
                            headers={"Content-Disposition": f'attachment; filename="gpulab-runs.{kind}"'})

    @routes.post("/api/import")
    async def imported(request: web.Request) -> web.Response:
        raw = (await body(request)).get("runs")
        if not isinstance(raw, list) or not raw or len(raw) > 500:
            raise ValueError("That file holds no GPU Lab runs")
        new = [lab.store.add(r) for r in [accept(r) for r in raw]]
        return web.json_response({"added": len(new)})

    app = web.Application(middlewares=[guard], client_max_size=64 << 20)
    app.add_routes(routes)
    app.on_startup.append(lab.start)
    app.on_shutdown.append(lab.stop)
    return app
