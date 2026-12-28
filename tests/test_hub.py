"""The results hub (gpulab/hub.py): what's sent to it, what never is, and what happens while it's out of reach."""

import json
import os
import stat

import pytest
from aiohttp import web
from test_lab import a_run

from gpulab.config import ConfigError
from gpulab.hub import AGAIN, FORMAT, Hub, address
from gpulab.store import Store

MACHINES = {"a1": {"name": "Bench box", "simulated": False}, "b2": {"name": "Laptop", "simulated": False},
            "c3": {"name": "Pretend", "simulated": True}}


@pytest.fixture
async def place():
    """A hub that keeps what it's sent, and answers with `status`."""
    class Place:
        status, got, keys = 200, [], []

        async def take(self, request):
            self.keys.append(request.headers.get("Authorization"))
            self.got.append(await request.json())
            return web.json_response({"kept": 1}, status=self.status) if self.status == 200 else web.Response(
                text="that isn't a run", status=self.status)
    made = Place()
    made.got, made.keys = [], []
    app = web.Application()
    app.router.add_post("/api/results", made.take)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    made.url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    yield made
    await runner.cleanup()


@pytest.fixture
def store(tmp_path):
    made = Store(tmp_path / "lab.db")
    yield made
    made.close()


def ran(store: Store, at: float = 1000.0, machine: str = "Bench box", **more) -> int:
    return store.add(a_run(at=at, machine=machine, **more))


def runs_of(place) -> list[dict]:
    return [r for sent in place.got for r in sent["runs"]]


async def test_only_finished_real_runs_of_the_picked_machines_go_and_only_once(tmp_path, store, session, place):
    hub = Hub(tmp_path, store)
    second, first = ran(store, 2000.0), ran(store, 1000.0)
    for more in ({"machine": "Laptop"}, {"status": "stopped"}, {"simulated": True}, {"origin": "imported"},
                 {"machine": "Pretend"}):
        ran(store, **more)
    assert not await hub.send(session, MACHINES) and not place.got  # off until it's set
    hub.put({"url": place.url, "key": "s3cret", "machines": ["a1", "c3"]})
    assert await hub.send(session, MACHINES)
    assert [r["id"] for r in runs_of(place)] == [f"{first}-1000000", f"{second}-2000000"]  # oldest first
    sent = place.got[0]
    assert sent["format"] == FORMAT and len(sent["from"]) == 16 and set(place.keys) == {"Bearer s3cret"}
    assert sent["runs"][0]["machine"] == "Bench box" and sent["runs"][0]["headlines"]["tools"] == {"right": 1, "asked": 1}
    assert "private" not in json.dumps(place.got) and "s3cret" not in json.dumps(hub.public(MACHINES))
    assert not await hub.send(session, MACHINES) and len(place.got) == 2
    assert hub.public(MACHINES) | {"url": ""} == {"url": "", "has_key": True, "machines": ["a1", "c3"], "problem": "",
                                                 "waiting": 0, "sent": 2, "refused": 0}


async def test_runs_wait_while_the_hub_is_out_of_reach_and_go_once_it_answers(tmp_path, store, session, place):
    hub = Hub(tmp_path, store)
    hub.put({"url": "http://127.0.0.1:9", "machines": ["a1"]})
    ran(store)
    assert await hub.send(session, MACHINES) and "isn't answering" in hub.problem and hub.public(MACHINES)["waiting"] == 1
    assert not await hub.send(session, MACHINES)  # not again right away
    hub.put({"url": place.url})
    for status, words in ((401, "wants a key"), (404, "Nothing takes runs"), (500, "HTTP 500"), (302, "HTTP 302")):
        place.status, hub.next = status, 0.0
        await hub.send(session, MACHINES)
        assert words in hub.problem and hub.public(MACHINES)["waiting"] == 1
    place.status, hub.next = 200, hub.next - AGAIN
    assert await hub.send(session, MACHINES) and not hub.problem and hub.public(MACHINES)["sent"] == 1


async def test_a_run_it_will_never_take_doesnt_hold_up_the_rest(tmp_path, store, session, place):
    hub = Hub(tmp_path, store)
    hub.put({"url": place.url, "machines": ["a1"]})
    ran(store)
    place.status = 400
    await hub.send(session, MACHINES)
    place.status = 200
    ran(store, 3000.0)
    await hub.send(session, MACHINES)
    now = hub.public(MACHINES)
    assert (now["sent"], now["refused"], now["waiting"], now["problem"]) == (1, 1, 0, "")


async def test_setting_it_tries_it_and_a_deleted_run_s_number_can_be_used_again(tmp_path, store, session, place):
    hub = Hub(tmp_path, store)
    hub.put({"url": place.url, "machines": ["a1"]})
    await hub.send(session, MACHINES, check=True)
    assert place.got[0]["runs"] == [] and not hub.problem
    id = ran(store)
    await hub.send(session, MACHINES)
    store.delete(id)
    assert ran(store, 5000.0) == id
    await hub.send(session, MACHINES)
    assert [r["id"] for r in runs_of(place)] == [f"{id}-1000000", f"{id}-5000000"]


def test_its_settings_are_the_owner_s_alone_and_a_key_never_moves_to_another_hub(tmp_path, store):
    hub = Hub(tmp_path, store)
    hub.put({"url": "http://192.168.1.20:8700", "key": "k", "machines": ["a1"]})
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "hub.json").stat().st_mode) == 0o600
    again = Hub(tmp_path, store)
    assert again.saved == hub.saved and again.saved["url"] == "http://192.168.1.20:8700/api/results"
    again.put({"url": "http://192.168.1.20:8700", "machines": []})
    assert again.saved["key"] == "k"
    again.put({"url": "http://192.168.1.21:8700"})
    assert again.saved["key"] == "" and again.saved["from"] == hub.saved["from"]
    (tmp_path / "hub.json").write_text("[1")
    assert Hub(tmp_path, store).saved["url"] == ""
    assert address("192.168.1.20:8700") == "http://192.168.1.20:8700/api/results" and address("https://h/keep") == "https://h/keep"
    for bad in ("ftp://h", "http://", "http://u:p@h", "http://h:99999", "http://h/?a=1"):
        with pytest.raises(ConfigError):
            address(bad)
    with pytest.raises(ConfigError):
        again.put({"key": "two\nlines"})
