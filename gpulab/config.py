"""Where the lab keeps its things: ~/.gpulab (or $GPULAB_HOME). machines.json holds the machines, readable by its owner
only, since it can hold a key, and so is hub.json, the results hub if there is one (hub.py); lab.db holds the runs.
Nothing is sent anywhere but to that hub."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import urllib.parse
from pathlib import Path

HOST = re.compile(r"^(?!-)[A-Za-z0-9._@-]{1,128}$")  # an SSH name or user@host: never an option
FIELDS = {"name": str, "url": str, "key": str, "ssh": str, "key_path": str, "config_path": str, "models_path": str,
          "may_load": bool, "simulated": bool}


def home() -> Path:
    path = Path(os.environ.get("GPULAB_HOME") or Path.home() / ".gpulab").expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


class ConfigError(ValueError):
    pass


def check_machine(raw: dict, old: dict | None = None) -> dict:
    """A machine as it's saved. A key left out keeps the one already saved; an empty one removes it."""
    if not isinstance(raw, dict):
        raise ConfigError("a machine is an object")
    machine: dict = {"id": (old or {}).get("id") or secrets.token_hex(4), "may_load": False, "simulated": False,
                     "packs": {}, "cards": []}
    for field, kind in FIELDS.items():
        value = raw.get(field, (old or {}).get(field, kind()))
        if not isinstance(value, kind):
            raise ConfigError(f"{field} should be {'text' if kind is str else 'yes or no'}")
        machine[field] = value.strip() if kind is str else value
    if not machine["name"] or len(machine["name"]) > 60:
        raise ConfigError("Give the machine a name, up to 60 characters")
    url = urllib.parse.urlsplit(machine["url"])
    try:
        port_ok = url.port is None or 0 < url.port < 65536
    except ValueError:
        port_ok = False
    if url.scheme not in ("http", "https") or not url.hostname or not port_ok or url.username or url.query:
        raise ConfigError("Give the server's address, like http://127.0.0.1:8080")
    machine["url"] = re.sub(r"/v1$", "", machine["url"].rstrip("/"))
    if machine["ssh"] and not HOST.match(machine["ssh"]):
        raise ConfigError("The SSH name should be a host, user@host, or a name from your SSH settings")
    for field in ("key_path", "config_path", "models_path"):
        if any(ord(c) < 32 for c in machine[field]) or machine[field].startswith("-"):
            raise ConfigError(f"{field} isn't a path")
    packs = raw.get("packs", (old or {}).get("packs", {}))
    if not isinstance(packs, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in packs.items()):
        raise ConfigError("packs pairs a model's name with its file")
    machine["packs"] = {k: v.strip() for k, v in packs.items() if v.strip()}
    cards = raw.get("cards", (old or {}).get("cards", []))
    try:
        machine["cards"] = [{"name": str(c["name"])[:80], "gib": round(float(c["gib"]), 2)} for c in cards]
    except (TypeError, KeyError, ValueError):
        raise ConfigError("cards lists each card's name and its memory in GiB") from None
    if any(not 1 <= c["gib"] <= 1024 for c in machine["cards"]):
        raise ConfigError("A card's memory is between 1 and 1024 GiB")
    return machine


class Machines:
    def __init__(self, folder: Path) -> None:
        self.path = folder / "machines.json"
        self.items: dict[str, dict] = {}
        if self.path.exists():
            try:
                self.items = {m["id"]: m for m in json.loads(self.path.read_text("utf-8"))["machines"]}
            except (ValueError, KeyError, TypeError):
                aside = self.path.with_suffix(".unreadable.json")
                shutil.copy(self.path, aside)
                aside.chmod(0o600)
                print(f"gpulab: {self.path} couldn't be read, so it was set aside as {aside.name}")

    def save(self) -> None:
        partial = self.path.with_suffix(".partial")
        handle = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump({"machines": list(self.items.values())}, f, indent=1)
        os.replace(partial, self.path)

    def put(self, raw: dict) -> dict:
        machine = check_machine(raw, self.items.get(str(raw.get("id") or "")))
        self.items[machine["id"]] = machine
        self.save()
        return machine

    def remove(self, id: str) -> None:
        if self.items.pop(id, None) is not None:
            self.save()


def public(machine: dict) -> dict:
    """A machine as the page sees it: whether there's a key, never the key."""
    return {**{k: v for k, v in machine.items() if k != "key"}, "has_key": bool(machine.get("key"))}
