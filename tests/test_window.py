"""The app's own window. No real window opens here: what's tested is everything around it."""

import asyncio
import os
import platform
import plistlib
import shlex
import struct
import sys
import threading
import types
import urllib.request
from importlib.resources import files

import pytest

from gpulab import cli, window


def test_the_mac_app_starts_the_program(tmp_path):
    app = window.mac_app(tmp_path, "/some where/bin/it's gpulab-app")
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["LSArchitecturePriority"] == [platform.machine()] and info["LSRequiresNativeExecution"]  # not Rosetta
    start = app / "Contents/MacOS" / info["CFBundleExecutable"]
    if os.name == "posix":
        assert start.stat().st_mode & 0o111
    assert shlex.split(start.read_text().splitlines()[1]) == ["exec", "/some where/bin/it's gpulab-app"]
    icon = (app / "Contents/Resources/icon.icns").read_bytes()
    assert icon[:4] == b"icns" and struct.unpack(">I", icon[4:8])[0] == len(icon) and icon[8:12] == b"ic09"


def test_the_linux_entry_quotes_its_program(tmp_path):
    text = window.linux_entry(tmp_path / "applications", '/home/a b/$x/100%/gpulab-app').read_text()
    assert 'Exec="/home/a b/\\$x/100%%/gpulab-app"' in text and "Terminal=false" in text
    assert (tmp_path / "applications/gpulab.png").exists()


def test_the_windows_icon_has_every_size_windows_asks_for():
    ico = files("gpulab").joinpath("data/icon.ico").read_bytes()
    kind, count = struct.unpack("<HH", ico[2:6])
    entries = [struct.unpack("<BBBBHHII", ico[6 + 16 * n:22 + 16 * n]) for n in range(count)]
    assert kind == 1 and {e[0] or 256 for e in entries} >= {16, 32, 48, 256} and max(e[6] + e[7] for e in entries) == len(ico)


def test_nothing_is_open_where_nothing_answers():
    assert not window.already_open(1)


def test_closing_the_window_ends_the_lab_beside_it(monkeypatch):
    seen = {}

    def show(url):
        seen["thread"] = threading.current_thread() is threading.main_thread()
        with urllib.request.urlopen(url + "api/state") as r:
            seen["status"] = r.status
        port = int(url.rstrip("/").rsplit(":", 1)[1])
        seen["open"] = window.already_open(port), port
    monkeypatch.setattr(window, "show", show)
    monkeypatch.setattr(window, "available", lambda: True)
    assert cli.main(["demo"]) == 0
    assert seen["thread"] and seen["status"] == 200 and seen["open"][0]
    assert not window.already_open(seen["open"][1])
    assert not [t for t in threading.enumerate() if t.name == "lab"]


def test_a_lab_that_cant_start_says_why_and_opens_nothing(monkeypatch):
    monkeypatch.setattr(window, "show", lambda url: pytest.fail("a window opened"))

    async def broken(opened, closing):
        await asyncio.sleep(0)
        raise OSError("port taken")
    with pytest.raises(OSError, match="port taken"):
        window.run(broken)


@pytest.mark.parametrize(("renderer", "works"), [("edgechromium", True), ("qtwebengine", True), ("mshtml", False), (None, False)])
def test_a_window_needs_a_modern_web_view(monkeypatch, renderer, works):
    def initialize():
        if renderer is None:
            raise RuntimeError("no toolkit")
        return types.SimpleNamespace(renderer=renderer)  # webview.renderer is only set once a window starts
    fake, inner = types.ModuleType("webview"), types.ModuleType("webview.guilib")
    fake.renderer, fake.guilib, fake.__path__, inner.initialize = None, None, [], initialize
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setitem(sys.modules, "webview.guilib", inner)
    monkeypatch.setenv("DISPLAY", ":0")
    assert window.available() is works
