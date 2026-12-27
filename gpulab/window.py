"""The lab in a window of its own, and its place among the computer's apps.

The window is the system's own web view (WebKit on a Mac, WebView2 on Windows, Qt on Linux), through pywebview: no
browser, no tabs, no address bar. The lab's server runs beside it in this same program and ends when the window closes,
after stopping any test and putting the machines back as they were.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import platform
import plistlib
import shlex
import shutil
import struct
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Awaitable, Callable
from importlib.resources import files
from pathlib import Path

from . import __version__

NAME = "GPU Lab"
MAC_ID = "com.reckingballresearch.gpulab"


def available() -> bool:
    """Whether this computer can show the window: the libraries are there, and not only Windows' old Internet Explorer."""
    if sys.platform not in ("darwin", "win32") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    logging.getLogger("pywebview").setLevel(logging.CRITICAL)  # it prints a traceback for each toolkit it tries
    try:
        from webview.guilib import initialize  # by name: `webview.guilib` itself is hidden by a variable
        return getattr(initialize(), "renderer", None) != "mshtml"
    except Exception:  # noqa: BLE001  # each system fails in its own way, and all of them mean no
        return False


def already_open(port: int) -> bool:
    """Whether a lab is answering on this port, so a second start shows that one instead of a rival."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as r:
            return "machines" in json.load(r)
    except (OSError, ValueError):
        return False


def roomy(width: int, height: int) -> bool:
    """Whether a window this size, its edges and the taskbar all fit on the main screen."""
    import webview
    try:
        import ctypes
        scale = ctypes.windll.user32.GetDpiForSystem() / 96 if os.name == "nt" else 1  # Windows gives a screen in real pixels
        screen = webview.screens[0]
        return width * scale <= screen.width and (height + 80) * scale <= screen.height
    except Exception:  # noqa: BLE001  # each system fails in its own way, and the size is only a nicety
        return True


def show(url: str) -> None:
    """Open the window and stay until it's closed. On the main thread, as every system asks."""
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True  # saving results asks where, as any app does
    webview.create_window(NAME, url, width=1440, height=940, min_size=(420, 560), background_color="#150F10", text_select=True,
                          maximized=not roomy(1440, 940))
    # Windows would show Python's icon: it takes the program's own, and that's Python
    webview.start(**({"icon": str(files("gpulab").joinpath("data/icon.ico"))} if os.name == "nt" else {}))


def run(server: Callable[[Callable[[str], None], asyncio.Event], Awaitable[None]]) -> int:
    """Run `server(opened, closing)` beside the window: it calls `opened` with its address, and ends once `closing` is set."""
    address: list[str] = []
    ready, trouble, loop_of = threading.Event(), [], {}

    def opened(url: str) -> None:
        address.append(url)
        ready.set()

    async def beside() -> None:
        loop_of["loop"], loop_of["closing"] = asyncio.get_running_loop(), asyncio.Event()
        await server(opened, loop_of["closing"])

    def work() -> None:
        try:
            asyncio.run(beside())
        except BaseException as err:  # noqa: BLE001  # whatever it was, the window mustn't wait for it
            trouble.append(err)
        finally:
            ready.set()

    thread = threading.Thread(target=work, name="lab")
    thread.start()
    ready.wait()
    try:
        if address:
            show(address[0])
    finally:
        if thread.is_alive():
            with contextlib.suppress(RuntimeError):  # it ended by itself this very moment
                loop_of["loop"].call_soon_threadsafe(loop_of["closing"].set)
        thread.join()
    if trouble:
        raise trouble[0]
    return 0


# ---------- among the computer's apps ----------
def icon() -> bytes:
    return files("gpulab").joinpath("data/icon.png").read_bytes()  # 512 x 512


def _icns(png: bytes) -> bytes:
    body = b"ic09" + struct.pack(">I", len(png) + 8) + png
    return b"icns" + struct.pack(">I", len(body) + 8) + body


def mac_app(folder: Path, program: str) -> Path:
    app = folder / f"{NAME}.app"
    for part in ("MacOS", "Resources"):
        (app / "Contents" / part).mkdir(parents=True, exist_ok=True)
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": NAME, "CFBundleDisplayName": NAME, "CFBundleIdentifier": MAC_ID,
        "CFBundleVersion": __version__, "CFBundleShortVersionString": __version__, "CFBundlePackageType": "APPL",
        "CFBundleExecutable": "gpulab", "CFBundleIconFile": "icon", "NSHighResolutionCapable": True,
        # The app starts from a script, which names no chip, and macOS runs those as Intel programs through Rosetta unless
        # told otherwise: slowly, or not at all where Rosetta isn't installed.
        "LSArchitecturePriority": [platform.machine()], "LSRequiresNativeExecution": True}))
    (app / "Contents" / "Resources" / "icon.icns").write_bytes(_icns(icon()))
    start = app / "Contents" / "MacOS" / "gpulab"
    start.write_text(f"#!/bin/sh\nexec {shlex.quote(program)}\n", "utf-8")
    start.chmod(0o755)
    return app


def _tell_mac(app: Path) -> None:
    """macOS keeps what it knew of an app installed before, so it's told to read this one again. It works without, later."""
    tool = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run([tool, "-f", str(app)], check=False, timeout=30, capture_output=True)


def linux_entry(folder: Path, program: str) -> Path:
    share = folder / "gpulab.png"
    folder.mkdir(parents=True, exist_ok=True)
    share.write_bytes(icon())
    quoted = '"' + program.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%") + '"'
    entry = folder / "gpulab.desktop"
    entry.write_text(f"[Desktop Entry]\nType=Application\nName={NAME}\nComment=Test language models on your graphics cards\n"
                     f"Exec={quoted}\nIcon={share}\nTerminal=false\nCategories=Development;\n", "utf-8")
    return entry


def windows_shortcuts(folder: Path, program: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    picture = folder / "gpulab.ico"
    picture.write_bytes(files("gpulab").joinpath("data/icon.ico").read_bytes())
    script = ("$shell = New-Object -ComObject WScript.Shell; foreach ($place in 'Programs', 'Desktop') {"
              " $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($place)) 'GPU Lab.lnk'));"
              " $link.TargetPath = $env:GPULAB_PROGRAM; $link.IconLocation = $env:GPULAB_ICON; $link.Save() }")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True,
                   env={**os.environ, "GPULAB_PROGRAM": program, "GPULAB_ICON": str(picture)})
    return picture


def install(home: Path) -> str:
    """Put GPU Lab among this computer's apps, so it opens with a click. Returns where, in words."""
    beside = Path(sys.argv[0]).resolve().with_name("gpulab-app" + (".exe" if os.name == "nt" else ""))
    program = str(beside) if beside.exists() else shutil.which("gpulab-app")
    if not program:
        raise OSError("gpulab-app isn't installed beside gpulab. Install GPU Lab again, then try once more")
    if sys.platform == "darwin":
        app = mac_app(Path.home() / "Applications", program)
        _tell_mac(app)
        return f"{app}. Find it in Spotlight, or drag it to the Dock"
    if os.name == "nt":
        windows_shortcuts(home, program)
        return "the Start menu and the Desktop"
    return str(linux_entry(Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications", program))
