"""Every run, in one SQLite file. A run is one model on one machine and the tests it was given; `data` holds the settings
and the results as JSON, so a run can be handed to someone else whole (export, import)."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import time
from pathlib import Path

from . import __version__
from .trials import everything

FORMAT = "gpulab-run/1"
UPGRADES = ("""CREATE TABLE runs (id INTEGER PRIMARY KEY, at REAL NOT NULL, machine TEXT NOT NULL, model TEXT NOT NULL,
               file TEXT NOT NULL, status TEXT NOT NULL, simulated INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '',
               origin TEXT NOT NULL DEFAULT '', data TEXT NOT NULL)""",
            """CREATE TABLE saved (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, at REAL NOT NULL, data TEXT NOT NULL)""",
            """CREATE TABLE matches (id INTEGER PRIMARY KEY, at REAL NOT NULL, status TEXT NOT NULL, simulated INTEGER NOT NULL,
               data TEXT NOT NULL)""",
            """CREATE TABLE sent (run INTEGER NOT NULL, hub TEXT NOT NULL, at REAL NOT NULL, problem TEXT NOT NULL,
               PRIMARY KEY (run, hub))""")
"""To change what's saved, add a step at the end; never edit one that has run on someone's computer."""
COLUMNS = ("id", "at", "machine", "model", "file", "status", "simulated", "note", "origin")


class Store:
    def __init__(self, path: Path | str) -> None:
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        for number, step in enumerate(UPGRADES[version:], version + 1):
            with self.db:
                self.db.execute(step)
                self.db.execute(f"PRAGMA user_version = {number}")
        with self.db:  # a run cut off by a crash or a restart never finishes
            for table in ("runs", "matches"):
                self.db.execute(f"UPDATE {table} SET status = 'stopped' WHERE status = 'running'")  # nosec B608

    @staticmethod
    def _run(row: sqlite3.Row) -> dict:
        run = {c: row[c] for c in COLUMNS} | json.loads(row["data"])
        run["simulated"] = bool(run["simulated"])
        run["headlines"] = headlines(run["results"])
        return run

    def add(self, run: dict) -> int:
        data = {k: run.get(k) for k in ("engine", "context", "kv", "options", "cards", "results", "memory", "seconds",
                                        "load_s", "problem", "lab")}
        data["results"] = data["results"] or {}
        with self.db:
            done = self.db.execute(
                "INSERT INTO runs (at, machine, model, file, status, simulated, note, origin, data) VALUES (?,?,?,?,?,?,?,?,?)",
                (run.get("at") or time.time(), run["machine"], run["model"], run.get("file") or "", run["status"],
                 int(bool(run.get("simulated"))), run.get("note") or "", run.get("origin") or "", json.dumps(data)))
        return done.lastrowid

    def update(self, id: int, status: str | None = None, note: str | None = None, **data) -> None:
        row = self.db.execute("SELECT * FROM runs WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise LookupError(f"there's no run {id}")
        with self.db:
            self.db.execute("UPDATE runs SET status = ?, note = ?, data = ? WHERE id = ?",
                            (status or row["status"], row["note"] if note is None else note,
                             json.dumps(json.loads(row["data"]) | data), id))

    def get(self, id: int) -> dict:
        row = self.db.execute("SELECT * FROM runs WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise LookupError(f"there's no run {id}")
        return self._run(row)

    def all(self) -> list[dict]:
        return [self._run(r) for r in self.db.execute("SELECT * FROM runs ORDER BY at DESC, id DESC")]

    def delete(self, id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM runs WHERE id = ?", (id,))
            self.db.execute("DELETE FROM sent WHERE run = ?", (id,))  # its number can be another run's next

    # ---------- what a results hub has had (hub.py) ----------
    def unsent(self, hub: str, machines: list[str]) -> list[int]:
        """The finished runs of these machines that this hub hasn't had, oldest first."""
        marks = ",".join("?" * len(machines))
        return [r[0] for r in self.db.execute(
            f"SELECT id FROM runs WHERE status = 'done' AND simulated = 0 AND origin = '' AND machine IN ({marks}) "  # nosec B608
            "AND id NOT IN (SELECT run FROM sent WHERE hub = ?) ORDER BY at, id", (*machines, hub))]

    def mark_sent(self, run: int, hub: str, problem: str = "") -> None:
        """This hub has it, or won't take it and said why."""
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO sent VALUES (?,?,?,?)", (run, hub, time.time(), problem[:300]))

    def sent(self, hub: str) -> dict:
        row = self.db.execute("SELECT COUNT(*), COALESCE(SUM(problem != ''), 0) FROM sent WHERE hub = ?", (hub,)).fetchone()
        return {"sent": row[0] - row[1], "refused": row[1]}

    # ---------- what's kept to use again: custom tests, ladders, voices ----------
    def keep(self, kind: str, name: str, data: dict, id: int | None = None) -> int:
        with self.db:
            if id is not None:
                changed = self.db.execute("UPDATE saved SET name = ?, at = ?, data = ? WHERE id = ? AND kind = ?",
                                          (name, time.time(), json.dumps(data), id, kind)).rowcount
                if not changed:
                    raise LookupError(f"there's no {kind} {id}")
                return id
            return self.db.execute("INSERT INTO saved (kind, name, at, data) VALUES (?,?,?,?)",
                                   (kind, name, time.time(), json.dumps(data))).lastrowid

    def saved(self, kind: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM saved WHERE kind = ? ORDER BY name COLLATE NOCASE, id", (kind,))
        return [{**json.loads(r["data"]), "id": r["id"], "at": r["at"]} for r in rows]

    def one_saved(self, kind: str, id: int) -> dict:
        row = self.db.execute("SELECT * FROM saved WHERE kind = ? AND id = ?", (kind, id)).fetchone()
        if row is None:
            raise LookupError(f"there's no {kind} {id}")
        return {**json.loads(row["data"]), "id": row["id"], "at": row["at"]}

    def drop(self, kind: str, id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM saved WHERE kind = ? AND id = ?", (kind, id))

    # ---------- SydeBy matches ----------
    def add_match(self, match: dict) -> int:
        with self.db:
            return self.db.execute("INSERT INTO matches (at, status, simulated, data) VALUES (?,?,?,?)",
                                   (time.time(), match.get("status") or "running", int(bool(match.get("simulated"))),
                                    json.dumps(match))).lastrowid

    def save_match(self, id: int, match: dict) -> None:
        with self.db:
            self.db.execute("UPDATE matches SET status = ?, data = ? WHERE id = ?", (match["status"], json.dumps(match), id))

    @staticmethod
    def _match(row: sqlite3.Row) -> dict:
        return {"problem": "", **json.loads(row["data"]), "id": row["id"], "at": row["at"], "status": row["status"],
                "simulated": bool(row["simulated"])}

    def match(self, id: int) -> dict:
        row = self.db.execute("SELECT * FROM matches WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise LookupError(f"there's no match {id}")
        return self._match(row)

    def matches(self) -> list[dict]:
        return [self._match(r) for r in self.db.execute("SELECT * FROM matches ORDER BY at DESC, id DESC")]

    def drop_match(self, id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM matches WHERE id = ?", (id,))

    def close(self) -> None:
        self.db.close()


def headlines(results: dict) -> dict:
    """Each test's figures in a line; a result this version can't read is left out rather than breaking the page."""
    out = {}
    for name, module in everything().items():
        if name in results and "problem" not in results[name]:
            try:
                out[name] = module.headline(results[name])
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
    return out


def brief(run: dict) -> dict:
    """A run for the list: without the answers."""
    options = {k: v for k, v in (run.get("options") or {}).items() if k != "custom"}
    return {k: v for k, v in run.items() if k != "results"} | {"options": options,
        "problems": {k: v["problem"] for k, v in run["results"].items() if "problem" in v}}


def shared(run: dict) -> dict:
    """A run as it leaves this computer: what was tested and on which cards. Not the machine's name, your notes, a prompt or
    voice of your own, nor the wording of its answers."""
    results = {k: v for k, v in run["results"].items() if k != "custom"}

    def bare(kept: dict) -> dict:
        return {**kept, "answers": [{k: v for k, v in a.items() if k != "text"} for a in kept["answers"]]}
    if "answers" in results.get("exam", {}):
        results["exam"] = bare(results["exam"])
    if "sets" in results.get("benchmarks", {}):
        results["benchmarks"] = {"sets": {id: bare(s) for id, s in results["benchmarks"]["sets"].items()}}
    run = run | {"results": results, "options": {k: v for k, v in (run.get("options") or {}).items() if k != "custom"}}
    keep = ("at", "model", "file", "status", "simulated", "engine", "context", "kv", "options", "cards", "results",
            "memory", "seconds", "load_s", "lab")
    return {"format": FORMAT, **{k: run.get(k) for k in keep}}


def cards_line(run: dict) -> str:
    cards = run.get("cards") or []
    if not cards:
        return "Card not known"
    names = {c["name"] for c in cards}
    return f"{len(cards)} x {cards[0]['name']}" if len(cards) > 1 and len(names) == 1 else ", ".join(c["name"] for c in cards)


def accept(raw: dict) -> dict:
    """Someone else's run, checked before it's kept. Its text is only ever shown as text."""
    if not isinstance(raw, dict) or raw.get("format") != FORMAT:
        raise ValueError(f"that isn't a GPU Lab run ({FORMAT})")
    if not isinstance(raw.get("model"), str) or not isinstance(raw.get("results"), dict) \
            or not all(isinstance(v, dict) for v in raw["results"].values()):
        raise ValueError("that run is missing its model or its results")
    raw = raw | {"results": {k: v for k, v in raw["results"].items() if k in everything() and k != "custom"}}
    cards = [{"name": str(c.get("name", ""))[:80], "total": c.get("total")} for c in raw.get("cards") or []
             if isinstance(c, dict)]
    at = raw.get("at")
    run = {**{k: raw.get(k) for k in ("engine", "context", "kv", "options", "results", "memory", "seconds", "load_s", "lab")},
           "cards": cards, "at": at if isinstance(at, (int, float)) else time.time(), "model": raw["model"][:200],
           "file": str(raw.get("file") or "")[:300], "status": "done", "simulated": bool(raw.get("simulated")),
           "origin": "imported"}
    run["machine"] = cards_line(run)
    if raw["results"] and not headlines(raw["results"]) and not any("problem" in v for v in raw["results"].values()):
        raise ValueError("none of that run's results can be read by this version")
    return run


CSV = ("run", "date", "model", "file", "cards", "engine", "context", "kv", "conversation tok/s", "code tok/s",
       "story tok/s", "first word s", "read tok/s", "exam right", "exam asked", "recall found", "recall asked",
       "tools right", "tools asked", "best tok/s together", "benchmarks", "peak card GiB", "experts in RAM GiB", "simulated")


def _safe(value):
    """A spreadsheet runs text that starts like a formula, and a run can come from someone else."""
    return "'" + value if isinstance(value, str) and value[:1] in "=+-@\t\r" else value


def rows(runs: list[dict]) -> list[list]:
    out = []
    for run in runs:
        h, m = run["headlines"], run.get("memory") or {}
        kinds = run["results"].get("speed", {}).get("kinds", {})
        write = [((kinds.get(k) or {}).get("write") or {}).get("mid") for k in ("conversation", "code", "story")]
        out.append([_safe(v) for v in (
            run["id"], time.strftime("%Y-%m-%d", time.localtime(run["at"])), run["model"], run["file"], cards_line(run),
            run.get("engine"), run.get("context"), run.get("kv"), *write, h.get("speed", {}).get("first_s"),
            h.get("speed", {}).get("read"), h.get("exam", {}).get("right"), h.get("exam", {}).get("asked"),
            h.get("recall", {}).get("found"), h.get("recall", {}).get("asked"), h.get("tools", {}).get("right"),
            h.get("tools", {}).get("asked"), h.get("together", {}).get("best"),
            "; ".join(f"{b['name']} {b['right']}/{b['asked']}" for b in h.get("benchmarks", {}).values()),
            max((c["peak"] for c in m.get("cards") or [] if c.get("peak")), default=None), m.get("ram_experts"),
            "yes" if run["simulated"] else "")])
    return out


def export(runs: list[dict], kind: str) -> tuple[str, str]:
    """(the text, its type) as json, csv or md."""
    if kind == "json":
        return json.dumps([shared(r) for r in runs], indent=1), "application/json"
    if kind == "csv":
        text = io.StringIO()
        writer = csv.writer(text)
        writer.writerows([CSV, *rows(runs)])
        return text.getvalue(), "text/csv"
    if kind != "md":
        raise ValueError("export as json, csv or md")

    def cell(value) -> str:
        return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")

    lines = [f"Measured with GPU Lab {__version__}.", "", "| " + " | ".join(CSV) + " |", "|" + " --- |" * len(CSV)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows(runs)]
    return "\n".join(lines) + "\n", "text/markdown"
