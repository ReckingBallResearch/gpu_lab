import asyncio
import json
import os
import stat

import aiohttp
import pytest
from aiohttp import web
from conftest import FILES, config

from gpulab.config import ConfigError, Machines, check_machine, public
from gpulab.engine import EngineError
from gpulab.machines import Machine, MachineError, config_packs, read_cards, read_metrics
from gpulab.runner import Runner, check_options
from gpulab.server import Lab, build
from gpulab.store import Store, accept, export, shared


@pytest.fixture
def store(tmp_path):
    made = Store(tmp_path / "lab.db")
    yield made
    made.close()


async def finish(runner: Runner) -> dict:
    await asyncio.wait([runner.task])
    return runner.job


# ---------- running ----------
async def test_models_are_tested_in_turn_and_the_first_one_put_back(machine, sim, store):
    runner = Runner(store, lambda id: machine)
    runner.start([{"machine": "m1", "model": m} for m in ("small", "big", "small")], ["exam", "drift"], {"size": "quick"})
    job = await finish(runner)
    assert job["state"] == "done" and [e["state"] for e in job["entries"]] == ["done"] * 3 and sim.loaded == "big"
    runs = store.all()
    assert len(runs) == 3 and all(r["simulated"] and r["status"] == "done" and r["file"] for r in runs)
    assert runs[0]["memory"]["cards"][0]["peak"] > 1 and runs[0]["headlines"]["exam"]["asked"] == 60


async def test_stopping_ends_it_there_and_puts_the_model_back(machine, sim, store):
    sim.pace = 0.05
    runner = Runner(store, lambda id: machine)
    runner.start([{"machine": "m1", "model": "small"}, {"machine": "m1", "model": "big"}], ["exam"], {})
    while runner.job["done"] < 2:
        await asyncio.sleep(0.02)
    with pytest.raises(ValueError, match="running already"):
        runner.start([{"machine": "m1", "model": "big"}], ["exam"], {})
    await runner.stop()
    assert runner.job["state"] == "stopped" and not runner.busy and sim.loaded == "big"
    assert next(m["state"] for m in machine.state["models"] if m["name"] == "big") == "loaded"  # and the page knows it
    assert [r["status"] for r in store.all()] == ["stopped"]


async def test_pressing_stop_twice_still_puts_the_model_back(machine, sim, store):
    sim.pace = 0.05
    runner = Runner(store, lambda id: machine)
    runner.start([{"machine": "m1", "model": "small"}], ["exam"], {})
    while runner.job["done"] < 2:
        await asyncio.sleep(0.02)
    first = asyncio.create_task(runner.stop())
    while sim.loaded == "small" and not runner.job["note"].startswith("Loading"):
        await asyncio.sleep(0)
    await runner.stop()
    await first
    assert sim.loaded == "big" and runner.job["state"] == "stopped" and not runner.job["problem"]


async def test_a_load_waits_while_the_server_is_busy(machine, sim):
    machine_engine, tries = await machine.engine(), []
    real = machine_engine.post

    async def busy_once(path, body, **more):
        tries.append(path)
        if len(tries) == 1:
            raise EngineError("busy", 409)
        return await real(path, body, **more)
    machine_engine.post = busy_once
    machine.engine = lambda: asyncio.sleep(0, machine_engine)
    await machine.load("small")
    assert sim.loaded == "small" and tries == ["/v1/load", "/v1/load"]


async def test_a_machine_that_may_not_load_is_never_made_to(sim, session, store):
    fixed = Machine(config(sim.url, may_load=False), session)
    await fixed.look()
    runner = Runner(store, lambda id: fixed)
    with pytest.raises(ValueError, match="test only what it already has loaded"):
        runner.start([{"machine": "m1", "model": "small"}], ["exam"], {})
    with pytest.raises(MachineError):
        await fixed.load("small")
    sim.loaded = "small"  # changed behind the lab's back, since it last looked: a request would swap it
    runner.start([{"machine": "m1", "model": "big"}], ["exam"], {})
    job = await finish(runner)
    assert job["entries"][0]["state"] == "failed" and sim.loaded == "small" and not sim.asked


async def test_a_server_that_dies_fails_the_run_and_says_so(machine, sim, store):
    runner = Runner(store, lambda id: machine)
    machine.config = {**machine.config, "may_load": False}
    await machine.close()
    machine.config["url"] = "http://127.0.0.1:9"
    runner.start([{"machine": "m1", "model": "big"}], ["exam"], {})
    job = await finish(runner)
    assert job["entries"][0]["state"] == "failed" and "Can't reach" in job["entries"][0]["problem"]


@pytest.mark.parametrize("raw", [{"thinking": "very"}, {"size": "huge"}, {"reps": 0}, {"reps": "3"}, {"sizes": [1]}, {"sizes": "8k"}])
def test_odd_settings_are_refused(raw):
    with pytest.raises(ValueError):
        check_options(raw)


# ---------- machines ----------
def test_a_key_is_kept_private(tmp_path):
    machines = Machines(tmp_path)
    saved = machines.put({"name": "Box", "url": "http://127.0.0.1:8080/v1", "key": "secret"})
    assert saved["url"] == "http://127.0.0.1:8080" and saved["may_load"] is False
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "machines.json").stat().st_mode) == 0o600
    assert "secret" not in json.dumps(public(saved)) and public(saved)["has_key"]
    assert machines.put({"id": saved["id"], "name": "Box 2", "url": saved["url"]})["key"] == "secret"
    assert machines.put({"id": saved["id"], "key": ""})["key"] == ""
    assert Machines(tmp_path).items[saved["id"]]["name"] == "Box 2"


@pytest.mark.parametrize("raw", [
    {"name": "", "url": "http://a"}, {"name": "x", "url": "ftp://a"}, {"name": "x", "url": "a:8080"},
    {"name": "x", "url": "http://a:99999"}, {"name": "x", "url": "http://a", "ssh": "-oProxyCommand=x"},
    {"name": "x", "url": "http://a", "ssh": "a b"}, {"name": "x", "url": "http://a", "key_path": "a\nb"},
    {"name": "x", "url": "http://a", "may_load": "yes"}, {"name": "x", "url": "http://a", "cards": [{"name": "c"}]}])
def test_a_machine_that_makes_no_sense_is_refused(raw):
    with pytest.raises(ConfigError):
        check_machine(raw)


def test_a_broken_machines_file_is_set_aside_not_overwritten(tmp_path):
    (tmp_path / "machines.json").write_text("{oops")
    assert Machines(tmp_path).items == {} and (tmp_path / "machines.unreadable.json").read_text() == "{oops"


def test_nvidia_smi_s_lines():
    text = "0, NVIDIA GeForce RTX 3090, 9216, 16303, 97, 251.33, 61\n1, NVIDIA GeForce RTX 3090, 10, 16303, 0, [N/A], 38\n"
    cards = read_cards(text)
    assert cards[0]["name"] == "RTX 3090" and cards[0]["used"] == 9.0 and cards[1]["power"] is None


def test_basalt_s_metrics():
    text = ('# HELP x\nbasalt_gpu_memory_used_bytes{gpu="0",name="NVIDIA GeForce RTX 3090"} 1.0737e+10\n'
            'basalt_gpu_memory_total_bytes{gpu="0",name="NVIDIA GeForce RTX 3090"} 17094934528\n'
            'basalt_gpu_memory_part_bytes{gpu="0",part="kv"} 1073741824\nbasalt_ram_experts_bytes{model_name="q"} 2147483648\n')
    got = read_metrics(text)
    assert got["cards"][0]["context"] == 1.0 and got["ram_experts"] == 2.0 and got["cards"][0]["name"] == "RTX 3090"


def test_which_file_a_model_is_comes_from_the_server_s_config():
    text = ('{ // the models\n "models": [{"alias": "qwen4", "model": "C:\\\\Models\\\\A.basalt"}, {"model": "/srv/m/B.basalt"}],'
            '\n "server": {"host": "http://x"} }')
    assert config_packs(text) == {"qwen4": "A.basalt", "B.basalt": "B.basalt"}


@pytest.mark.skipif(os.name == "nt", reason="the stand-in for ssh is a Unix script")
async def test_ssh_carries_the_requests_and_reads_the_key(sim, session, tmp_path, monkeypatch):
    """A stand-in `ssh` that runs commands here and forwards the port, so the whole path is walked."""
    fake = tmp_path / "ssh"
    fake.write_text(f"""#!{os.sys.executable}
import socket, subprocess, sys, threading
args = sys.argv[1:]
if "-N" not in args:
    sys.exit(subprocess.run(["sh", "-c", args[-1]]).returncode)
_, here, host, port = args[args.index("-L") + 1].split(":")
server = socket.create_server(("127.0.0.1", int(here)))
def pipe(a, b):
    while data := a.recv(65536): b.sendall(data)
    b.close()
while True:
    a, _ = server.accept()
    try: b = socket.create_connection((host, int(port)))
    except OSError:
        print("channel 2: open failed: connect failed: Connection refused", file=sys.stderr, flush=True); a.close(); continue
    threading.Thread(target=pipe, args=(a, b), daemon=True).start(); threading.Thread(target=pipe, args=(b, a), daemon=True).start()
""")
    fake.chmod(0o755)
    (tmp_path / "the key").write_text("abc123\n")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "it's.gguf").write_bytes(b"x" * 10)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    machine = Machine(config(sim.url, ssh="box", key_path=str(tmp_path / "the key"), models_path=str(tmp_path / "models")), session)
    try:
        state = await machine.look()
        assert state["ok"], state
        engine = await machine.engine()
        assert engine.headers == {"Authorization": "Bearer abc123"} and engine.url != sim.url
        assert [(p.file, p.bytes) for p in (await machine.packs())[0]] == [("it's.gguf", 10)]
        machine._tunnel.kill()  # the laptop slept
        await machine._tunnel.wait()
        assert (await machine.look())["ok"]
    finally:
        await machine.close()
    astray = Machine(config("http://127.0.0.1:9", ssh="box"), session)  # nothing listens there
    try:
        said = (await astray.look())["error"]
        assert "SSH to box works, but nothing answers at 127.0.0.1:9 on that machine" in said, said
    finally:
        await astray.close()


async def test_a_refused_key_says_which_key_it_was(session, tmp_path):
    async def refuse(request):
        return web.json_response({"error": {"message": "missing or wrong API key"}}, status=401)
    app = web.Application()
    app.router.add_get("/v1/models", refuse)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    (tmp_path / "key").write_text("stale9\n")
    try:
        for more, words in (({}, "none is set"), ({"key": "typed", "key_path": "/a/file"}, "the key saved here"),
                            ({"key_path": str(tmp_path / "key")}, f"what {tmp_path / 'key'} holds")):
            said = (await Machine(config(url, **more), session).look())["error"]
            assert words in said and "typed" not in said and "stale9" not in said, said
    finally:
        await runner.cleanup()


# ---------- what's kept and shared ----------
def a_run(**more) -> dict:
    return {"machine": "Secret box", "model": "m", "file": "f.basalt", "status": "done", "simulated": False, "note": "private",
            "cards": [{"name": "RTX 3090", "total": 24.0}] * 2, "results": {"tools": {"rows": [{"right": True}]}}, **more}


def test_a_shared_run_leaves_out_the_machine_and_the_notes(store):
    store.add(a_run())
    for kind in ("json", "csv", "md"):
        text = export(store.all(), kind)[0]
        assert "Secret box" not in text and "private" not in text and "RTX 3090" in text


def test_a_run_comes_back_in_as_it_went_out(store):
    first = store.get(store.add(a_run()))
    second = store.get(store.add(accept(json.loads(json.dumps(shared(first))))))
    assert second["results"] == first["results"] and second["origin"] == "imported" and second["machine"] == "2 x RTX 3090"


@pytest.mark.parametrize("raw", [{}, [], {"format": "gpulab-run/1", "model": 3, "results": {}},
                                 {"format": "gpulab-run/1", "model": "m", "results": {"exam": 5}},
                                 {"format": "gpulab-run/1", "model": "m", "results": {"exam": {"answers": "x"}}}])
def test_something_else_isn_t_taken_for_a_run(raw):
    with pytest.raises(ValueError):
        accept(raw)


def test_a_spreadsheet_never_runs_an_imported_name(store):
    store.add(a_run(model="=HYPERLINK(1)"))
    assert "'=HYPERLINK" in export(store.all(), "csv")[0]


def test_a_run_cut_off_by_a_crash_reads_as_stopped(tmp_path):
    first = Store(tmp_path / "x.db")
    first.add(a_run(status="running"))
    first.close()
    second = Store(tmp_path / "x.db")
    assert second.all()[0]["status"] == "stopped"
    second.close()


# ---------- the page's server ----------
@pytest.fixture
async def lab(tmp_path, sim, session):
    made = Lab(tmp_path)
    made.machines_file.put({"name": "Bench box", "url": sim.url, "may_load": True, "packs": FILES, "simulated": True})
    runner = web.AppRunner(build(made), shutdown_timeout=1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    made.url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    await next(iter(made.machines.values())).look()
    yield made
    await runner.cleanup()


async def test_a_whole_visit(lab, session):
    async with session.get(lab.url + "/api/state") as r:
        state = await r.json()
    box = state["machines"][0]
    assert box["now"]["ok"] and "key" not in box
    entries = [{"machine": box["id"], "model": m} for m in ("big", "small")]
    async with session.post(lab.url + "/api/bench/start", json={"entries": entries, "tests": ["exam", "speed", "drift"],
                                                               "options": {"size": "long", "reps": 1}}) as r:
        assert r.status == 200, await r.text()
    async with session.post(lab.url + "/api/machines", json={"id": box["id"], "name": "Renamed"}) as r:
        assert r.status == 400  # not while it's being tested
    await finish(lab.runner)
    async with session.get(lab.url + "/api/compare?ids=1,2") as r:
        got = await r.json()
    assert got["against"][0]["exam"]["verdict"] == "worse" and got["against"][0]["drift"]["until"] < 200
    async with session.get(lab.url + "/api/packs?card=12&context=131072&kv=nvfp4") as r:
        packs = await r.json()
    assert len(packs["packs"]) >= 10 and all(p["fit"]["verdict"] in ("fits", "spills", "no") for p in packs["packs"])
    async with session.get(lab.url + "/api/events") as r:
        assert (await r.content.readline()).startswith(b"data: {")
    for path, status in (("/", 200), ("/web/app.js", 200), ("/web/../config.py", 404), ("/web/nothing.js", 404), ("/api/runs/99", 404)):
        async with session.get(aiohttp.client.URL(lab.url + path, encoded=True)) as r:
            assert r.status == status, path


async def test_another_page_can_t_use_the_lab(lab, session):
    async def tried(headers, **kwargs):
        async with session.post(lab.url + "/api/bench/stop", headers=headers, **kwargs) as r:
            return r.status
    assert await tried({"Origin": "https://evil.example"}, json={}) == 403
    assert await tried({"Host": "evil.example"}, json={}) == 403  # DNS rebinding
    assert await tried({"Content-Type": "text/plain"}, data="{}") == 415
    assert await tried({"Origin": lab.url}, json={}) == 200


async def test_with_a_token_nothing_answers_without_it(lab, session):
    lab.token = "a-long-enough-token"
    for headers, want in (({}, 401), ({"Authorization": "Bearer nope"}, 401), ({"Authorization": f"Bearer {lab.token}"}, 200)):
        async with session.get(lab.url + "/api/state", headers=headers) as r:
            assert r.status == want
