"""Running things, one job at a time: tests over a list of models on machines, or a SydeBy match between two. It can be
stopped at any point, and the models that were loaded when it began are loaded again at the end, however it ends."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from . import __version__, custom, mcp, sydeby, voices
from .benchmarks import Benchmarks
from .engine import THINKING, EngineError
from .machines import Machine, MachineError
from .store import Store
from .trials import Bench, everything, exam
from .trials.custom import kept

LOOK_EVERY = 2.0
SIZE_RANGE = (512, 1 << 20)


def check_options(raw: dict) -> dict:
    """The settings of a run, or ValueError saying what's wrong."""
    raw = raw or {}
    options = {"thinking": raw.get("thinking", "off"), "size": raw.get("size", "standard"), "reps": raw.get("reps", 3)}
    if options["thinking"] not in THINKING:
        raise ValueError(f"thinking is one of: {', '.join(THINKING)}")
    if options["size"] not in exam.SIZES:
        raise ValueError(f"the exam's size is one of: {', '.join(exam.SIZES)}")
    if not isinstance(options["reps"], int) or not 1 <= options["reps"] <= 10:
        raise ValueError("each timing is taken 1 to 10 times")
    sizes = raw.get("sizes")
    if sizes:
        if not isinstance(sizes, list) or not all(isinstance(s, int) and SIZE_RANGE[0] <= s <= SIZE_RANGE[1] for s in sizes):
            raise ValueError("prompt sizes are between 512 and 1,048,576 tokens")
        options["sizes"] = sorted(set(sizes))[:12]
    return options


class Memory:
    """The cards while a model is tested: the most memory each held, the heat, the power."""

    def __init__(self, machine: Machine) -> None:
        self.machine, self.cards, self.ram = machine, {}, None

    def note(self, seen: dict) -> None:
        for c in seen["cards"]:
            kept = self.cards.setdefault(c["index"], {"name": c["name"], "total": c["total"], "peak": None, "context": None,
                                                      "temp": None, "watts": []})
            for key, now in (("peak", c.get("used")), ("context", c.get("context")), ("temp", c.get("temp"))):
                if now is not None:
                    kept[key] = max(kept[key] or 0, round(now, 2))
            if c.get("power") is not None and (c.get("busy") or 0) > 20:  # only while it works
                kept["watts"].append(c["power"])
        if seen.get("ram_experts") is not None:
            self.ram = max(self.ram or 0, round(seen["ram_experts"], 2))

    async def watch(self) -> None:
        while True:
            self.note(await self.machine.cards())
            await asyncio.sleep(LOOK_EVERY)

    def summary(self) -> dict:
        cards = [{**{k: v for k, v in c.items() if k != "watts"},
                  "watts": round(sum(c["watts"]) / len(c["watts"])) if c["watts"] else None} for c in self.cards.values()]
        return {"cards": cards, "ram_experts": self.ram}


class Runner:
    def __init__(self, store: Store, machine: Callable[[str], Machine], tell: Callable[[], None] = lambda: None,
                 benchmarks: Benchmarks | None = None, servers: mcp.Servers | None = None) -> None:
        self.store, self.machine, self.tell, self.benchmarks, self.servers = store, machine, tell, benchmarks, servers
        self.task: asyncio.Task | None = None
        self.job: dict | None = None
        self.ending = False
        self.before: dict[str, list[str]] = {}
        self.brought: dict[str, set[str]] = {}
        """What was loaded on each machine when it was first touched, and what this job has loaded there since."""

    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    def uses(self, id: str) -> bool:
        return self.busy and any(e["machine"] == id for e in self.job["entries"])

    # ---------- starting and stopping ----------
    def _listed(self, entries: list[dict]) -> list[dict]:
        """The models asked for, or ValueError when one of them can't be tested."""
        listed = []
        for e in entries:
            machine = self.machine(str(e.get("machine")))
            row = next((m for m in machine.state["models"] if m["name"] == e.get("model")), None)
            if row is None:
                raise ValueError(f"{machine.config['name']} has no model called {e.get('model')}")
            if row["state"] not in (None, "loaded") and not machine.config["may_load"]:
                raise ValueError(f"{row['name']} isn't loaded on {machine.config['name']}, which is set to test only what "
                                 "it already has loaded")
            listed.append({"machine": machine.config["id"], "where": machine.config["name"], "model": row["name"],
                           "file": row.get("file") or "", "state": "waiting", "run": None})
        return listed

    def _idle(self) -> None:
        if self.busy:
            raise ValueError("Something is running already. Stop it first, or wait")

    def _begin(self, job: dict, work: Awaitable[None]) -> dict:
        self.job = {"at": time.time(), "state": "running", "note": "", "done": 0, "of": 0, "problem": "", **job}
        self.ending, self.before, self.brought = False, {}, {}
        self.task = asyncio.create_task(self._around(work))
        return self.job

    def start(self, entries: list[dict], tests: list[str], raw: dict) -> dict:
        self._idle()
        raw = raw or {}
        options, known = check_options(raw), everything()
        tests = [t for t in known if t in (tests or [])]
        if not tests:
            raise ValueError("Pick at least one test")
        if not entries or len(entries) > 50:
            raise ValueError("Pick at least one model")
        voice = None
        if "benchmarks" in tests:
            options["benchmarks"] = self.benchmarks.check_sets(raw.get("benchmarks"))
        if "custom" in tests:
            options["custom"] = custom.test(raw.get("custom"))
            if options["custom"]["voice"] is not None:
                voice = self.store.one_saved("voice", options["custom"]["voice"])
        kind = "custom" if tests[0] == "custom" else "standard"
        listed = self._listed(entries)
        return self._begin({"kind": kind, "entries": listed, "tests": tests, "options": options},
                           self._tests(listed, tests, options, voice))

    def start_match(self, sides: list[dict], ladder: dict, raw: dict) -> dict:
        """A SydeBy match. `sides` are two models; `raw` is the settings, whether it's blind, a voice's number, and the MCP
        servers whose tools both get."""
        self._idle()
        raw = raw or {}
        if not isinstance(sides, list) or len(sides) != 2 or not all(isinstance(s, dict) for s in sides):
            raise ValueError("Pick two models")
        listed, ladder = self._listed(sides), sydeby.ladder(ladder)
        if (listed[0]["machine"], listed[0]["model"]) == (listed[1]["machine"], listed[1]["model"]):
            raise ValueError("Pick two different models, or the same one on two machines")
        options = {**custom.settings(raw), "blind": bool(raw.get("blind")), "seed": int(custom.number(raw, "seed", 1, 0, 2**31 - 1))}
        voice = self.store.one_saved("voice", raw["voice"]) if raw.get("voice") is not None else None
        servers = self._picked(raw.get("servers") or [])
        machines = [self.machine(s["machine"]) for s in listed]
        match = sydeby.new([{"machine": s["where"], "model": s["model"], "file": s["file"]} for s in listed], ladder, options, voice,
                           [s["name"] for s in servers])
        match |= {"status": "running", "problem": "", "simulated": any(m.config["simulated"] for m in machines), "lab": __version__}
        id = match["id"] = self.store.add_match(match)
        blind = options["blind"]
        return self._begin({"kind": "match", "match": id, "entries": listed, "mode": "", "rung": 0, "rungs": len(match["rungs"]),
                            "of": 2 * len(match["rungs"]), "blind": blind, "live": None if blind else [None, None]},
                           self._match(id, match, listed, voice, servers))

    def _picked(self, ids: list) -> list[dict]:
        """The servers asked for, or ValueError when one of them has nothing to offer."""
        if not isinstance(ids, list) or len(ids) > 8 or ids and not self.servers:
            raise ValueError("Pick up to eight servers")
        servers = [self.servers.one(str(id)) for id in dict.fromkeys(ids)]
        for s in servers:
            if not s.get("builtin") and not s["on"]:
                raise ValueError(f"Switch on at least one of {s['name']}’s tools first")
        return servers

    async def stop(self) -> None:
        if self.busy:
            if not self.ending:  # once it's putting models back, cancelling would leave a machine changed
                self.ending = True
                self._say("Stopping")
                self.task.cancel()
            await asyncio.wait([self.task])

    def _say(self, note: str) -> None:
        self.job["note"] = note
        self.tell()

    # ---------- around any job ----------
    async def _around(self, work: Awaitable[None]) -> None:
        job = self.job
        try:
            await work
            job["state"] = "done"
        except asyncio.CancelledError:
            job["state"] = "stopped"
            for entry in job["entries"]:
                if entry["state"] in ("waiting", "running"):
                    entry["state"] = "stopped"
        except (EngineError, MachineError, mcp.McpError) as err:
            job["state"], job["problem"] = "failed", str(err)
        except Exception as err:  # a fault of ours is shown, not lost with the task
            job["state"], job["problem"] = "failed", f"{type(err).__name__}: {err}"
            raise
        finally:
            self.ending = True
            await self._put_back()
            job["note"], job["live"] = "", None
            self.tell()

    async def _remember(self, machine: Machine) -> None:
        if machine.config["id"] not in self.before:
            rows = await (await machine.engine()).models()
            self.before[machine.config["id"]] = [m["name"] for m in rows if m["state"] == "loaded"]
            self.brought[machine.config["id"]] = set()

    async def _load(self, machine: Machine, model: str) -> None:
        self.brought[machine.config["id"]].add(model)
        await machine.load(model, self._say)

    async def _put_back(self) -> None:
        """What the job loaded goes, unless it was there before; what was there before comes back. A model somebody else
        loaded meanwhile is left alone."""
        for id, names in self.before.items():
            machine = self.machine(id)
            if not machine.config["may_load"] or not self.brought[id]:
                continue
            try:
                now = [m["name"] for m in await (await machine.engine()).models() if m["state"] == "loaded"]
                for name in now:
                    if name in self.brought[id] and name not in names:
                        self._say(f"Unloading {name}")
                        await machine.unload(name)
                for name in names:
                    if name not in now:
                        self._say(f"Loading {name} again")
                        await machine.load(name)
            except (EngineError, MachineError) as err:
                self.job["problem"] = f"{machine.config['name']} wasn't put back as it was: {err}"

    # ---------- tests, a model at a time ----------
    async def _tests(self, entries: list[dict], tests: list[str], options: dict, voice: dict | None) -> None:
        for entry in entries:
            machine = self.machine(entry["machine"])
            entry["state"] = "running"
            self.tell()
            try:
                await self._remember(machine)
                await self._one(machine, entry, tests, options, voice)
            except (EngineError, MachineError) as err:
                entry["state"], entry["problem"] = "failed", str(err)
            self.tell()

    async def _one(self, machine: Machine, entry: dict, tests: list[str], options: dict, voice: dict | None) -> None:
        job, modules = self.job, everything()
        engine, load_s = await machine.engine(), None
        row = next((m for m in await engine.models() if m["name"] == entry["model"]), None)
        if row is None:
            raise MachineError(f"{entry['where']} has no model called {entry['model']}")
        if row["state"] not in (None, "loaded"):
            start = time.monotonic()
            await self._load(machine, entry["model"])
            load_s = round(time.monotonic() - start, 1)
            row = next((m for m in await engine.models() if m["name"] == entry["model"]), row)
        context = row["context"] or 8192
        job["done"], job["of"] = 0, sum(modules[t].plan(options, context) for t in tests)
        memory, start = Memory(machine), time.monotonic()
        seen = await machine.cards()
        memory.note(seen)
        cards = [{"name": c["name"], "total": round(c["total"], 2) if c["total"] else None} for c in seen["cards"]]
        entry["run"] = run = self.store.add({
            "machine": entry["where"], "model": entry["model"], "file": entry["file"], "status": "running",
            "simulated": machine.config["simulated"], "engine": machine.state.get("engine"), "context": row["context"],
            "kv": row["kv"], "options": options | {"tests": tests}, "cards": cards, "load_s": load_s, "lab": __version__})

        def step() -> None:
            job["done"] += 1
            self.tell()

        bench = Bench(engine, entry["model"], context, options["thinking"], self._say, step,
                      self.benchmarks.questions if self.benchmarks else lambda id, count: [], voice)
        results: dict = {}
        watch = asyncio.create_task(memory.watch())
        status = "stopped"
        try:
            for name in tests:
                expected = job["done"] + modules[name].plan(options, context)
                try:
                    results[name] = await modules[name].run(bench, options)
                except EngineError as err:  # one test failing doesn't cost the others
                    results[name] = {"problem": str(err)}
                    if err.status == 0:
                        raise
                job["done"] = expected
                self.store.update(run, results=results)
            status = "done" if any("problem" not in r for r in results.values()) else "failed"
            entry["state"] = status
            if status == "failed":
                entry["problem"] = next((r["problem"] for r in results.values() if "problem" in r), "")
        except EngineError:
            status = "failed"
            raise
        finally:
            watch.cancel()
            await asyncio.gather(watch, return_exceptions=True)
            thought = "The server wouldn't take the thinking switch" if engine.no_effort else ""
            self.store.update(run, status=status, results=results, memory=memory.summary(), problem=thought,
                              seconds=round(time.monotonic() - start, 1))

    # ---------- a SydeBy match ----------
    def folder(self, id: int) -> Path | None:
        """Where a match's servers may put files: a folder of its own for each prompt and side, gone with the match."""
        return self.servers.path.parent / "sydeby" / str(id) if self.servers else None

    @contextlib.asynccontextmanager
    async def _hands(self, id: int, n: int, i: int, machine: Machine, servers: list[dict]):
        """The tools for one side's answer to one prompt, fresh each time so no prompt finds what another left."""
        if not servers:
            yield None
            return
        async with mcp.hands(servers, machine.session, self.folder(id) / sydeby.place_of(n, i)) as made:
            yield made

    async def _match(self, id: int, match: dict, entries: list[dict], voice: dict | None, servers: list[dict]) -> None:
        job, machines = self.job, [self.machine(e["machine"]) for e in entries]
        status = "stopped"
        try:
            for m in machines:
                await self._remember(m)
            for m, e in zip(machines, entries):
                await self._have(m, e["model"])
            order = [0, 1]
            if machines[0] is machines[1]:
                on = await self._loaded(machines[0])
                there = [e["model"] in on for e in entries]
                both = all(there)
                order.sort(key=lambda i: not there[i])  # the one that's loaded now goes first
            else:
                both = True
            shared = match["shared"] = any(s.get("shared") for s in servers)
            match["mode"] = "together" if both and not shared else "turns"
            job["mode"] = match["mode"]
            for i, (m, e) in enumerate(zip(machines, entries)):
                await self._describe(match["sides"][i], m, e["model"], both and machines[0] is machines[1])
            async def turn(n: int, i: int) -> None:
                job["rung"] = n + 1
                self._say(f"{'' if job['blind'] else entries[i]['model'] + ', '}prompt {n + 1} of {len(match['rungs'])}")
                async with self._hands(id, n, i, machines[i], servers) as tools:
                    await self._answer(match, n, i, machines[i], entries[i], voice, tools)
                self.store.save_match(id, self._with_votes(id, match))
            if both:
                await asyncio.gather(*(self._warm(m, e) for m, e in zip(machines, entries)))
            if match["mode"] == "together":
                for n in range(len(match["rungs"])):
                    job["rung"] = n + 1
                    self._say(f"Prompt {n + 1} of {len(match['rungs'])}")
                    async with self._hands(id, n, 0, machines[0], servers) as first, self._hands(id, n, 1, machines[1], servers) as second:
                        await asyncio.gather(*(self._answer(match, n, i, machines[i], entries[i], voice, tools)
                                               for i, tools in enumerate((first, second))))
                    self.store.save_match(id, self._with_votes(id, match))
            elif both:  # one program between them: one after the other, and not the same one first each time
                for n in range(len(match["rungs"])):
                    for i in (0, 1) if n % 2 == 0 else (1, 0):
                        await turn(n, i)
            else:
                for i in order:
                    await self._have(machines[i], entries[i]["model"])
                    await self._warm(machines[i], entries[i])
                    for n in range(len(match["rungs"])):
                        await turn(n, i)
            status = "done"
        except (EngineError, MachineError, mcp.McpError) as err:
            status, match["problem"] = "failed", str(err)
            raise
        finally:
            for e in entries:
                e["state"] = status
            match = self._with_votes(id, match)
            match["status"] = status
            if status != "done" and not any(all(r["answers"]) for r in match["rungs"]):
                match["revealed"] = True  # nothing to judge, so nothing to hide
            self.store.save_match(id, match)

    def _with_votes(self, id: int, match: dict) -> dict:
        """The match with what's been voted meanwhile: the page writes votes while this writes answers."""
        kept = self.store.match(id)
        for mine, theirs in zip(match["rungs"], kept["rungs"]):
            mine["vote"] = theirs["vote"]
            for a, b in zip(mine["answers"], theirs["answers"]):
                if a and b and "tested" in b:
                    a["tested"] = b["tested"]
        match["revealed"] = kept["revealed"]
        return match

    @staticmethod
    async def _loaded(machine: Machine) -> set[str]:
        return {m["name"] for m in await (await machine.engine()).models() if m["state"] == "loaded"}

    async def _have(self, machine: Machine, model: str) -> None:
        """Have a model loaded, where the server says which are."""
        row = next((m for m in await (await machine.engine()).models() if m["name"] == model), None)
        if row is None:
            raise MachineError(f"{machine.config['name']} has no model called {model}")
        if row["state"] not in (None, "loaded"):
            if not machine.config["may_load"]:
                raise MachineError(f"{machine.config['name']} can't keep both loaded, and is set to test only what it has loaded")
            await self._load(machine, model)

    async def _describe(self, side: dict, machine: Machine, model: str, apart: bool) -> None:
        """What the side ran on, so the match can say how even it was."""
        row = next((m for m in await (await machine.engine()).models() if m["name"] == model), {})
        cards = [{"name": c["name"], "total": round(c["total"], 1) if c["total"] else None} for c in (await machine.cards())["cards"]]
        its = machine.gpus.get(model) if apart else None
        if its and all(n < len(cards) for n in its):
            cards = [cards[n] | {"number": n + 1} for n in its]
        elif apart and len(cards) == 2:  # two loaded models never share a card
            cards = cards[:1] if cards[0] == cards[1] else cards
        side |= {"engine": machine.state.get("engine"), "context": row.get("context"), "kv": row.get("kv"), "cards": cards}

    async def _warm(self, machine: Machine, entry: dict) -> None:
        self._say("Warming up")
        await (await machine.engine()).ask(entry["model"], [{"role": "user", "content": "Say hello."}], max_tokens=16)

    async def _answer(self, match: dict, n: int, i: int, machine: Machine, entry: dict, voice: dict | None,
                      hands: mcp.Hands | None) -> None:
        job, options, rung = self.job, match["options"], match["rungs"][n]
        beat, doing = sydeby.Beat(time.perf_counter), [""]
        entry["state"] = "running"

        def show(done: bool = False) -> None:
            if job.get("live"):
                seconds = time.perf_counter() - beat.start
                job["live"][i] = {"text": beat.text, "thinking": beat.thought > 0 and not beat.text, "seconds": round(seconds, 1), "doing": doing[0],
                                  "first_s": round(beat.points[0][0] / 1000, 2) if beat.points else None, "done": done}
            self.tell()

        def heard(text: str) -> None:
            doing[0] = ""
            beat.heard(text)
            show()

        def using(tool: str) -> None:
            doing[0] = tool
            show()

        def thinking(text: str) -> None:
            beat.thinking(text)
            show()
        show()
        try:
            reply, used = await voices.converse(
                await machine.engine(), entry["model"], custom.messages(rung), voice, hands=hands, on_text=heard, on_thought=thinking,
                on_tool=using,
                max_tokens=options["room"], temperature=options["temperature"], thinking=options["thinking"], seed=options["seed"])
            answer = kept(reply, used, rung["checks"]) | {"beat": beat.points}
            if hands:
                answer |= {"acts": hands.acts, "tools_s": round(sum(a["seconds"] for a in hands.acts), 1)}
                if hands.last:
                    doing[0] = ""
                    self._say("Keeping what was made")
                    answer["unkept"] = await hands.finish()
                folder = self.folder(match["id"]) / sydeby.place_of(n, i)
                if sydeby.picture(folder):
                    answer["picture"] = True
                if folder.is_dir() and any(folder.iterdir()):
                    answer["folder"] = str(folder)
                if reply.calls_left:
                    answer["problem"] = f"It was still calling tools after {voices.TOOL_TURNS} rounds, so it was stopped"
            rung["answers"][i] = answer
        except EngineError as err:
            if err.status == 0:
                raise
            rung["answers"][i] = {"text": "", "passed": [False] * len(rung["checks"]), "used": [], "problem": str(err), "beat": []}
        job["done"] += 1
        show(True)
