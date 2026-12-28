"""A results hub: one place on your own network where every lab's finished runs are kept together. Off until you give an
address.

The runs stay here as always; a copy goes to the hub. Which ones still have to go is worked out, not queued: those that
finished on a machine picked for it and that this hub hasn't had. So the runs from before it was switched on go too, and
those from while it was out of reach. Never sent: a simulated run, one brought in from a file, and what `shared` leaves out
of any run that leaves this computer. The machine's name does go with it, unlike in an export: it's how a hub tells yours
apart. What's sent is in docs/api.md, so anybody can write a hub.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
import urllib.parse
from pathlib import Path

import aiohttp

from .config import ConfigError
from .store import Store, shared

FORMAT = "gpulab-results/1"
PATH = "/api/results"  # where a hub takes them, when its address names no path of its own
WAIT = aiohttp.ClientTimeout(total=20)
AGAIN = 60.0
"""Seconds before a hub that didn't take a run is asked again."""
REFUSED = (400, 413, 415, 422)
"""What a hub answers to a run it will never take. Anything else is tried again."""


def address(url: str) -> str:
    """Where to send, from what was typed."""
    url = url.strip()
    parts = urllib.parse.urlsplit(url if "://" in url else f"http://{url}")
    try:
        fine = parts.scheme in ("http", "https") and parts.hostname and (parts.port is None or parts.port > 0)
    except ValueError:
        fine = False
    if not fine or parts.username or parts.query or parts.fragment:
        raise ConfigError("Give the hub's address, like http://192.168.1.20:8700")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path if parts.path.strip("/") else PATH, "", ""))


class Hub:
    def __init__(self, folder: Path, store: Store) -> None:
        self.path, self.store = folder / "hub.json", store
        self.saved = {"url": "", "key": "", "machines": [], "from": secrets.token_hex(8)}
        """`from` tells this lab's runs from another's; `machines` are the ids of those whose runs go."""
        if self.path.exists():
            try:
                self.saved |= json.loads(self.path.read_text("utf-8"))
            except (ValueError, TypeError):
                print(f"gpulab: {self.path} couldn't be read, so no runs are sent until the hub is set again")
        self.problem, self.next = "", 0.0
        self._one = asyncio.Lock()

    def put(self, raw: dict) -> None:
        """Change it. A key left out stays as it was, an empty one goes, and no address switches it off."""
        machines = raw.get("machines", self.saved["machines"])
        if not isinstance(machines, list) or not all(isinstance(m, str) for m in machines):
            raise ConfigError("machines lists the ids of the machines whose runs go to the hub")
        url, key = str(raw.get("url", self.saved["url"]) or "").strip(), raw.get("key")
        new = {"url": address(url) if url else "", "machines": machines, "from": self.saved["from"],
               "key": self.saved["key"] if key is None else str(key).strip()}
        if key is None and urllib.parse.urlsplit(new["url"]).netloc != urllib.parse.urlsplit(self.saved["url"]).netloc:
            new["key"] = ""  # one hub's key is never sent to another
        if any(ord(c) < 33 or ord(c) > 126 for c in new["key"]):
            raise ConfigError("That key has something in it that no key has")
        partial = self.path.with_suffix(".partial")
        with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(new, f, indent=1)
        os.replace(partial, self.path)
        self.saved, self.problem, self.next = new, "", 0.0

    def _names(self, machines: dict[str, dict]) -> list[str]:
        """The picked machines, as runs name them. `machines` are the lab's, by id."""
        return [m["name"] for id, m in machines.items() if id in self.saved["machines"] and not m["simulated"]]

    def public(self, machines: dict[str, dict]) -> dict:
        """As the page sees it: whether there's a key, never the key."""
        url = self.saved["url"]
        counted = self.store.sent(url) if url else {"sent": 0, "refused": 0}
        return {"url": url, "has_key": bool(self.saved["key"]), "machines": self.saved["machines"], "problem": self.problem,
                "waiting": len(self.store.unsent(url, self._names(machines))) if url else 0, **counted}

    async def _post(self, session: aiohttp.ClientSession, runs: list[dict]) -> tuple[int, str]:
        headers = {"Authorization": f"Bearer {self.saved['key']}"} if self.saved["key"] else {}
        async with session.post(self.saved["url"], json={"format": FORMAT, "from": self.saved["from"], "runs": runs},
                                headers=headers, timeout=WAIT, allow_redirects=False) as answer:
            return answer.status, (await answer.content.read(400)).decode("utf-8", "replace").strip()

    async def send(self, session: aiohttp.ClientSession, machines: dict[str, dict], check: bool = False) -> bool:
        """Send what the hub hasn't had, oldest first. Whether anything changed. `check` asks it even when nothing waits."""
        async with self._one:
            url = self.saved["url"]
            if not url or not check and time.monotonic() < self.next:
                return False
            waiting, changed = self.store.unsent(url, self._names(machines)), False
            if not waiting and not check and not self.problem:
                return False
            said, was = "", self.problem
            for id in waiting or [None]:
                run = self.store.get(id) if id else None
                runs = [{"id": f"{id}-{int(run['at'] * 1000)}", "machine": run["machine"],
                         "headlines": {k: v for k, v in run["headlines"].items() if k != "custom"}, "run": shared(run)}] if run else []
                try:
                    status, words = await self._post(session, runs)
                except (aiohttp.ClientError, TimeoutError, OSError) as err:
                    said = f"The hub isn't answering ({str(err) or type(err).__name__})"
                    break
                if url != self.saved["url"]:  # changed meanwhile
                    return True
                if run and (status == 200 or status in REFUSED):
                    self.store.mark_sent(id, url, "" if status == 200 else words or f"HTTP {status}")
                    changed = True
                elif status != 200:
                    said = "The hub wants a key, or another one" if status in (401, 403) else \
                        f"Nothing takes runs at {url}" if status in (404, 405) else f"The hub answered HTTP {status}"
                    break
            self.problem, self.next = said, time.monotonic() + AGAIN if said else 0.0
            return changed or said != was
