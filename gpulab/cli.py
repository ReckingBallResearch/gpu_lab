"""The `gpulab` command."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import ipaddress
import json
import socket
import subprocess
import sys
import webbrowser
from collections.abc import Callable
from pathlib import Path

import aiohttp
from aiohttp import web

from . import __version__, fit, voices, window
from .config import home
from .packs import PackError, from_hugging_face, read_file, scan
from .server import Lab, build
from .store import Store, export

PORT = 8710


def loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


async def serve(folder: Path, host: str, port: int, token: str, hosts: tuple[str, ...], demo: bool,
                opened: Callable[[str], None], closing: asyncio.Event | None = None, back: str = "") -> None:
    """Run the lab until `closing` (or for good), telling `opened` its address."""
    sims, lab = [], Lab(folder, token, (host, *hosts))
    here, beside = "", {}
    lab.back = back

    async def pretend_lab() -> str:
        """The demo, as a lab of its own beside this one: an app opened from its icon has no command to ask for it with."""
        if not beside or beside["task"].done():
            (folder / "demo").mkdir(exist_ok=True)
            address, end = asyncio.get_running_loop().create_future(), asyncio.Event()
            task = asyncio.create_task(serve(folder / "demo", host, 0, "", (), True, address.set_result, end, here))
            beside.update(task=task, address=address, end=end)
            await asyncio.wait({task, address}, return_when=asyncio.FIRST_COMPLETED)
            if task.done():
                task.result()
        return await beside["address"]
    if demo:
        from .sim import DEMOS, Sim
        from .sim import serve as pretend
        for name, cards, files, loaded, own in DEMOS:
            runner, url = await pretend(Sim(cards, files, loaded, pace=0.12, own=own, find=lab.benchmarks.find))
            sims.append(runner)
            old = next((m["id"] for m in lab.machines_file.items.values() if m["name"] == name), None)
            lab.machines_file.put({"id": old, "name": name, "url": url, "may_load": True, "simulated": True, "packs": files})
        if not lab.store.saved("voice"):
            example = voices.example()
            lab.store.keep("voice", example["name"], example)
    runner = web.AppRunner(build(lab), access_log=None, shutdown_timeout=2)
    await runner.setup()
    try:
        site = web.TCPSite(runner, host, port)
        try:
            await site.start()
        except OSError:
            raise OSError(f"port {port} is taken. Pick another with --port") from None
        here = f"http://{'127.0.0.1' if loopback(host) else host}:{site._server.sockets[0].getsockname()[1]}/"
        if not demo and not token and loopback(host):
            lab.demo = pretend_lab
        opened(here)
        await (closing or asyncio.Event()).wait()
    finally:
        if beside:
            beside["end"].set()
            await asyncio.gather(beside["task"], return_exceptions=True)
        await runner.cleanup()
        for sim in sims:
            await sim.cleanup()


def open_lab(args: argparse.Namespace) -> int:
    demo, port = args.command == "demo", args.port
    folder = home() / "demo" if demo else home()
    folder.mkdir(parents=True, exist_ok=True)
    host, token, hosts = getattr(args, "host", "127.0.0.1"), "", tuple(getattr(args, "name", []))
    if getattr(args, "token_file", None):
        token = args.token_file.read_text("utf-8").strip()
    if not loopback(host) and len(token) < 16:
        raise OSError("to listen beyond this computer, give --token-file a file holding a token of 16 characters or more")
    if args.command != "serve" and not args.browser:
        if window.available():
            if not demo and window.already_open(port):
                window.show(f"http://127.0.0.1:{port}/")
                return 0
            free = 0 if demo or not port_free(port) else port
            return window.run(lambda opened, closing: serve(folder, host, free, token, hosts, demo, opened, closing))
        print("The app's own window isn't available here, so this opens in your browser. On Linux, install gpulab[window].")

    def opened(url: str) -> None:
        print(f"GPU Lab {__version__} is at {url}" + ("  (demo: pretend machines, invented numbers)" if demo else ""))
        print("Press Ctrl+C to stop it.", flush=True)
        if args.command != "serve":
            webbrowser.open(url)

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve(folder, host, port, token, hosts, demo, opened))
    return 0


def port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


async def inspect(where: str, card: float, context: int, kv: str) -> int:
    path = Path(where).expanduser()
    if path.is_dir():
        found, problems = scan(path)
    elif path.is_file():
        found, problems = [read_file(path)], []
    else:
        async with aiohttp.ClientSession(headers={"User-Agent": f"gpulab/{__version__}"}) as session:
            found, problems = await from_hugging_face(session, where)
    print(f"On a {card:g} GiB card with {context:,} tokens of context ({kv}):\n")
    for pack in found:
        laid = fit.fit(fit.split(pack.file, pack.sections, pack.bytes), card, context, kv)
        said = {"fits": f"fits, {laid['free']:.1f} GiB free", "no": f"doesn't fit: needs about {laid['need']:.1f} GiB",
                "spills": f"fits with {laid['spill']:.1f} GiB of experts in system RAM"}[laid["verdict"]]
        rough = " (rough: no figures for this model)" if laid["sure"] == "rough" else ""
        print(f"{pack.file}  {pack.bytes / fit.GIB:.1f} GiB\n  {said}{rough}")
        for name, size in sorted(pack.sections.items(), key=lambda s: -s[1])[:6]:
            print(f"    {name:<20} {size / fit.GIB:7.2f} GiB")
    for problem in problems:
        print(f"  {problem}", file=sys.stderr)
    return 0 if found else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gpulab", description="Find out which build of a language model is best on the "
                                                                "graphics card you own.")
    parser.add_argument("--version", action="version", version=f"gpulab {__version__}")
    parser.add_argument("--port", type=int, default=PORT, help=argparse.SUPPRESS)
    parser.add_argument("--browser", action="store_true", help="open the page in your browser, not the app's window")
    commands = parser.add_subparsers(dest="command", title="without a command, GPU Lab opens; the commands are")
    demo = commands.add_parser("demo", help="open the lab with pretend machines and invented numbers, to look around")
    demo.add_argument("--port", type=int, default=PORT)
    demo.add_argument("--browser", action="store_true", help="open in your browser, not the app's window")
    commands.add_parser("install", help="put GPU Lab among this computer's apps, to open with a click")
    sub = commands.add_parser("serve", help="only the lab's server, with no window: for a computer without a screen")
    sub.add_argument("--port", type=int, default=PORT)
    sub.add_argument("--host", default="127.0.0.1", help="listen elsewhere than this computer (needs --token-file)")
    sub.add_argument("--token-file", type=Path, help="a file with the token the page asks for")
    sub.add_argument("--name", action="append", default=[], help="another name this computer is reached by")
    sub = commands.add_parser("inspect", help="what's in a model file, and whether it fits a card")
    sub.add_argument("where", help="a file, a folder, or a Hugging Face repository (owner/name)")
    sub.add_argument("--card", type=float, default=16, help="the card's memory in GiB (16)")
    sub.add_argument("--context", type=int, default=32768, help="tokens of context (32768)")
    sub.add_argument("--kv", choices=fit.KV, default="int8")
    sub = commands.add_parser("export", help="print every run")
    sub.add_argument("--as", dest="kind", choices=("json", "csv", "md"), default="md")
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            return asyncio.run(inspect(args.where, args.card, args.context, args.kv))
        if args.command == "export":
            store = Store(home() / "lab.db")
            print(export(store.all(), args.kind)[0])
            return 0
        if args.command == "install":
            print(f"GPU Lab is in {window.install(home())}.")
            return 0
        return open_lab(args)
    except (PackError, OSError, json.JSONDecodeError, aiohttp.ClientError, subprocess.SubprocessError) as err:
        print(f"gpulab: {err}", file=sys.stderr)
        return 1
