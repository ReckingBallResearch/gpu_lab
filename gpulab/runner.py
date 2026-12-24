"""Running tests: a list of models on machines, one after another. It can be stopped at any point, and the model that was
loaded when it began is loaded again at the end, however it ends."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from . import __version__
from .engine import THINKING, EngineError
from .machines import Machine, MachineError
from .store import Store
from .trials import Bench, exam, registry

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
    def __init__(self, store: Store, machine: Callable[[str], Machine], tell: Callable[[], None] = lambda: None) -> None:
        self.store, self.machine, self.tell = store, machine, tell
        self.task: asyncio.Task | None = None
        self.job: dict | None = None
        self.ending = False

    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    def uses(self, id: str) -> bool:
        return self.busy and any(e["machine"] == id for e in self.job["entries"])

    def start(self, entries: list[dict], tests: list[str], raw: dict) -> dict:
        if self.busy:
            raise ValueError("Tests are already running. Stop them first, or wait")
        options, known = check_options(raw), registry()
        tests = [t for t in known if t in (tests or [])]
        if not tests:
            raise ValueError("Pick at least one test")
        if not entries or len(entries) > 50:
            raise ValueError("Pick at least one model")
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
        self.job = {"entries": listed, "tests": tests, "options": options, "at": time.time(), "state": "running",
                    "note": "", "done": 0, "of": 0, "problem": ""}
        self.ending = False
        self.task = asyncio.create_task(self._run(tests, options))
        return self.job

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

    async def _run(self, tests: list[str], options: dict) -> None:
        job, before = self.job, {}
        try:
            for entry in job["entries"]:
                machine = self.machine(entry["machine"])
                entry["state"] = "running"
                self.tell()
                try:
                    if machine.config["id"] not in before:
                        rows = await (await machine.engine()).models()
                        before[machine.config["id"]] = [m["name"] for m in rows if m["state"] == "loaded"]
                    await self._one(machine, entry, tests, options)
                except (EngineError, MachineError) as err:
                    entry["state"], entry["problem"] = "failed", str(err)
                self.tell()
            job["state"] = "done"
        except asyncio.CancelledError:
            job["state"] = "stopped"
            for entry in job["entries"]:
                if entry["state"] in ("waiting", "running"):
                    entry["state"] = "stopped"
        except Exception as err:  # a fault of ours is shown, not lost with the task
            job["state"], job["problem"] = "failed", f"{type(err).__name__}: {err}"
            raise
        finally:
            self.ending = True
            await self._put_back(before)
            job["note"] = ""
            self.tell()

    async def _put_back(self, before: dict[str, list[str]]) -> None:
        for id, names in before.items():
            machine = self.machine(id)
            if not machine.config["may_load"]:
                continue
            try:
                now = [m["name"] for m in await (await machine.engine()).models() if m["state"] == "loaded"]
                for name in names:
                    if name not in now:
                        self._say(f"Loading {name} again")
                        await machine.load(name)
                if not names:
                    for name in now:
                        self._say(f"Unloading {name}")
                        await machine.unload(name)
            except (EngineError, MachineError) as err:
                self.job["problem"] = f"{machine.config['name']} wasn't put back as it was: {err}"

    async def _one(self, machine: Machine, entry: dict, tests: list[str], options: dict) -> None:
        job, modules = self.job, registry()
        engine, load_s = await machine.engine(), None
        row = next((m for m in await engine.models() if m["name"] == entry["model"]), None)
        if row is None:
            raise MachineError(f"{entry['where']} has no model called {entry['model']}")
        if row["state"] not in (None, "loaded"):
            start = time.monotonic()
            await machine.load(entry["model"], self._say)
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

        bench = Bench(engine, entry["model"], context, options["thinking"], self._say, step)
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
