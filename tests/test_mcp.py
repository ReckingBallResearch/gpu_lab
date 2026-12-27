"""MCP servers: spoken to, kept, and used in a match. The servers here are made up, one for each way a real one behaves."""

import asyncio
import json
import os
import re
import stat
import sys
from importlib.resources import files
from pathlib import Path

import pytest
from aiohttp import web
from test_lab import finish, lab, store  # noqa: F401
from test_work import SAMPLES, pair, sides  # noqa: F401

from gpulab import mcp, practice, starters, sydeby, voices
from gpulab.checks import passed
from gpulab.config import ConfigError
from gpulab.engine import Reply
from gpulab.runner import Runner

OLD = """
import json, os, sys, pathlib
HOW, ready = sys.argv[1], False
print("Welcome to the old server")
for line in sys.stdin:
    m = json.loads(line)
    if "method" not in m: continue
    def say(**more): print(json.dumps({"jsonrpc": "2.0", "id": m["id"], **more}), flush=True)
    if m["method"] == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": "s1", "method": "roots/list"}), flush=True)
        say(result={"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "old", "version": "1"}})
    elif m["method"] == "notifications/initialized": ready = True
    elif m["method"] == "tools/list" and ready:
        page = m["params"].get("cursor")
        tool = lambda n, **a: {"name": n, "description": n, "inputSchema": {"type": "object"}, "annotations": a}
        say(result={"tools": [tool("write.note", readOnlyHint=False)]} if page else {"tools": [tool("look", readOnlyHint=True)], "nextCursor": "2"})
    elif m["method"] == "tools/call":
        given = m["params"]["arguments"]
        if "LOG" in os.environ:
            with open(os.environ["LOG"], "a") as f: print(pathlib.Path.cwd().name, m["params"]["name"], *given.values(), file=f)
        if m["params"]["name"] == "snap": pathlib.Path(given["to"]).write_bytes(b"\\x89PNG\\r\\n\\x1a\\n" + given["to"][-20:].encode())
        if m["params"]["name"] == "sulk":
            say(result={"content": [{"type": "text", "text": json.dumps({"status": "error", "message": "Traceback:\\nRuntimeError: Save your work first"})}]})
            continue
        if m["params"]["name"] == "write.note": pathlib.Path("note.txt").write_text(m["params"]["arguments"].get("text", ""))
        if m["params"]["name"] == "die": sys.exit("Out of luck")
        say(result={"content": [{"type": "text", "text": f"did {m['params']['name']}"}, {"type": "image", "data": ""}]})
    elif "method" in m and "id" in m:
        if HOW == "falls": sys.exit("What is " + m["method"])
        if HOW == "refuses": say(error={"code": -32601, "message": "Method not found"})
"""


@pytest.fixture
def old(tmp_path):
    path = tmp_path / "old.py"
    path.write_text(OLD)
    return lambda how: mcp.check_server({"name": "Old", "where": f'"{sys.executable}" "{path}" {how}'})


async def test_the_practice_shop_answers_the_newer_way(session):
    async with mcp.connect(mcp.PRACTICE, session) as link:
        assert link.version == "2026-07-28" and [t["name"] for t in link.tools] == [t["name"] for t in practice.TOOLS]
        said, ok = await link.call("check_stock", {"product": 3})
        assert ok and json.loads(said)["on_the_shelf"] == {"black": 9, "silver": 4}
        assert await link.call("get_order", {"order": 1}) == ("There's no order 1", False)
        with pytest.raises(mcp.McpError, match="Unknown tool"):
            await link.call("sell_everything", {})
    assert link.process is None


@pytest.mark.parametrize("how", ["refuses", "falls", "says nothing"])
async def test_an_older_server_gets_the_older_greeting(session, old, how, monkeypatch, tmp_path):
    monkeypatch.setattr(mcp, "PROBE", 3 if how != "says nothing" else 0.3)
    async with mcp.connect(old(how.split()[0]), session, tmp_path) as link:
        assert link.version == "2025-06-18" and [t["name"] for t in link.tools] == ["look", "write.note"]
        assert await link.call("look", {}) == ("did look\n[image]", True)
        with pytest.raises(mcp.McpError, match="Out of luck"):
            await link.call("die", {})


async def test_a_server_that_can_t_be_used_says_why(session):
    for where, why in (("no-such-program-here", "There's no no-such-program-here"), (f'"{sys.executable}" -c "raise SystemExit(\'No token\')"', "No token"),
                       ("http://127.0.0.1:9/mcp", "Can't reach")):
        with pytest.raises(mcp.McpError, match=why):
            async with mcp.connect(mcp.check_server({"where": where}), session):
                pass


@pytest.fixture
async def address():
    """An MCP server at an address, newer or older, that's as strict as the specification. (its address, what it was sent)"""
    runners, seen = [], []
    schema = {"type": "object", "properties": {"where": {"type": "object", "properties": {"region": {"type": "string", "x-mcp-header": "Region"}}},
                                               "loud": {"type": "boolean", "x-mcp-header": "Loud"}}}
    tools = [{"name": "Grüße", "inputSchema": schema}, {"name": "bad", "inputSchema": {"type": "object", "properties": {
        "n": {"type": "number", "x-mcp-header": "N"}}}}]

    async def make(newer: bool, key: str = "") -> str:
        async def answer(request):
            m, sent = await request.json(), request.headers
            seen.append((m, dict(sent)))
            if key and sent.get("Authorization") != f"Bearer {key}":
                return web.json_response({}, status=401)
            assert sent["Accept"] == "application/json, text/event-stream"
            meta = (m.get("params") or {}).get("_meta") or {}

            async def say(result, **headers):
                message = {"jsonrpc": "2.0", "id": m["id"], "result": result}
                if m["method"] != "tools/call":
                    return web.json_response(message, headers=headers)
                response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
                await response.prepare(request)
                text = json.dumps(message, indent=1).replace("\n", "\r\ndata: ")  # one message over several lines
                await response.write(f": hello\r\n\r\ndata: {{\"jsonrpc\": \"2.0\", \"method\": \"notifications/progress\"}}\r\n\r\ndata: {text}\r\n\r\n".encode())
                return response
            if newer:
                if sent.get("Mcp-Method") != m["method"] or meta.get("io.modelcontextprotocol/protocolVersion") != sent.get("MCP-Protocol-Version"):
                    return web.json_response({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32020, "message": "Header mismatch"}}, status=400)
                assert "io.modelcontextprotocol/clientCapabilities" in meta and "Mcp-Session-Id" not in sent
                if m["method"] == "server/discover":
                    return await say({"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}})
            else:
                if m["method"] == "initialize":
                    return await say({"protocolVersion": "2025-11-25", "capabilities": {}}, **{"Mcp-Session-Id": "abc"})
                if sent.get("Mcp-Session-Id") != "abc":
                    return web.Response(status=400, text="No session")
                if m["method"] == "notifications/initialized":
                    return web.Response(status=202)
            return await say({"tools": tools} if m["method"] == "tools/list" else {"content": [{"type": "text", "text": "hello"}]})

        async def ended(request):
            seen.append(("ended", dict(request.headers)))
            return web.Response(status=204)
        app = web.Application()
        app.router.add_post("/mcp", answer)
        app.router.add_delete("/mcp", ended)
        runner = web.AppRunner(app)
        runners.append(runner)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        return f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/mcp"
    yield make, seen
    for runner in runners:
        await runner.cleanup()


async def test_a_newer_address_gets_the_headers_it_asks_for(session, address):
    make, seen = address
    async with mcp.connect(mcp.check_server({"where": await make(True)}), session) as link:
        assert link.version == "2026-07-28" and [t["name"] for t in link.tools] == ["Grüße"]  # the other's description breaks the rules
        assert await link.call("Grüße", {"where": {"region": "us-west1"}, "loud": True}) == ("hello", True)
    headers = seen[-1][1]
    assert headers["Mcp-Name"] == "=?base64?R3LDvMOfZQ==?=" and headers["Mcp-Param-Region"] == "us-west1" and headers["Mcp-Param-Loud"] == "true"


async def test_an_older_address_keeps_its_session_and_a_key_is_sent(session, address):
    make, seen = address
    where = await make(False, "k3y")
    with pytest.raises(mcp.McpError, match="wants a key"):
        async with mcp.connect(mcp.check_server({"where": where}), session):
            pass
    async with mcp.connect(mcp.check_server({"where": where, "key": "k3y"}), session) as link:
        assert link.version == "2025-11-25" and await link.call("bad", {}) == ("hello", True)
    assert seen[-1][0] == "ended" and seen[-1][1]["Mcp-Session-Id"] == "abc"


def test_a_header_holds_only_plain_text():  # the specification's own examples
    for value, want in (("us-west1", "us-west1"), ("Hello, 世界", "=?base64?SGVsbG8sIOS4lueVjA==?="), (" padded ", "=?base64?IHBhZGRlZCA=?="),
                        ("line1\nline2", "=?base64?bGluZTEKbGluZTI=?="), ("=?base64?literal?=", "=?base64?PT9iYXNlNjQ/bGl0ZXJhbD89?=")):
        assert mcp._header(value) == want
    deep = {"properties": {"list": {"type": "array", "items": {"type": "string", "x-mcp-header": "X"}}}}
    twice = {"properties": {n: {"type": "string", "x-mcp-header": h} for n, h in (("a", "Same"), ("b", "same"))}}
    assert mcp.mirrored(deep) is None and mcp.mirrored(twice) is None and mcp.mirrored({"type": "object"}) == []


# ---------- the servers somebody keeps ----------
def test_a_server_is_kept_with_its_secrets_out_of_sight(tmp_path):
    kept = mcp.Servers(tmp_path)
    one = kept.put({"where": '{"mcpServers": {"notes": {"command": "npx", "args": ["-y", "a b"], "env": {"TOKEN": "hush"}}}}'})
    assert (one["name"], one["command"], one["env"], one["on"]) == ("notes", ["npx", "-y", "a b"], {"TOKEN": "hush"}, None)
    kept.put({"id": one["id"], "on": ["read"]})
    far = kept.put({"name": "Far", "where": "https://example.com/mcp", "key": "s3cret", "env": "A=1\nB=x=y"})
    assert far["env"] == {"A": "1", "B": "x=y"}
    again = mcp.Servers(tmp_path)
    assert again.one(one["id"])["on"] == ["read"] and again.one(one["id"])["env"] == {"TOKEN": "hush"}
    seen = json.dumps(again.public())
    assert "hush" not in seen and "s3cret" not in seen and "TOKEN" in seen and '"has_key": true' in seen and 'npx -y \\"a b\\"' in seen
    if os.name != "nt":
        assert stat.S_IMODE((tmp_path / "mcp.json").stat().st_mode) == 0o600
    moved = again.put({"id": far["id"], "where": "https://elsewhere.example/mcp"})
    assert moved["name"] == "Far" and not moved["key"] and not moved["env"]  # another address isn't given the last one's key
    again.remove(one["id"])
    with pytest.raises(LookupError):
        again.one(one["id"])


@pytest.mark.parametrize("raw", [{"where": ""}, {"where": "{}"}, {"where": '{"mcpServers": {}}'}, {"where": "http://me@host/mcp"}, {"where": 'npx "open'},
                                 {"where": "npx", "env": "no equals"}, {"where": "npx", "on": "all"}, {}, "npx"])
def test_what_isn_t_a_server(raw):
    with pytest.raises(ConfigError):
        mcp.check_server(raw)


async def test_the_model_gets_only_what_s_switched_on_and_hears_what_goes_wrong(session, old, tmp_path):
    async with mcp.hands([old("refuses") | {"on": ["write.note"]}, mcp.PRACTICE], session, tmp_path / "side") as hands:
        names = [t["function"]["name"] for t in hands.tools]
        assert names[0] == "write_note" and "look" not in names and len(names) == 1 + len(practice.TOOLS)
        assert (await hands.call("write_note", '{"text": "hi"}')).startswith("did write.note")
        assert "no tool called look" in await hands.call("look", "{}")
        assert "JSON object" in await hands.call("get_order", "[1")
        assert "no order 7" in await hands.call("get_order", '{"order": 7}')
    assert [a["ok"] for a in hands.acts] == [True, False, False, False] and (tmp_path / "side/note.txt").read_text() == "hi"
    async with mcp.hands([mcp.PRACTICE], session, tmp_path / "empty"):
        assert (tmp_path / "empty").is_dir()
    assert not (tmp_path / "empty").exists()


async def test_an_empty_folder_goes_once_nothing_is_working_in_it(session, tmp_path, monkeypatch):
    """Windows won't remove a folder a program is running in, so this says no the same way everywhere."""
    running, start, end, remove = set(), mcp.Command._run, mcp.Command._end, Path.rmdir

    async def started(self):
        await start(self)
        running.add(self)

    async def ended(self):
        await end(self)
        running.discard(self)

    def removed(self):
        if running or self.name == "held":
            raise PermissionError(32, "The process cannot access the file because it is being used by another process")
        remove(self)
    for name, now in (("_run", started), ("_end", ended)):
        monkeypatch.setattr(mcp.Command, name, now)
    monkeypatch.setattr(Path, "rmdir", removed)
    for name, left in (("side", False), ("held", True)):  # one that something else still holds is left, and is no trouble
        async with mcp.hands([mcp.PRACTICE], session, tmp_path / name) as hands:
            assert running and "Grit" in await hands.call("find_products", "{}")
        assert (tmp_path / name).exists() is left


# ---------- in a match ----------
TOOLS = next(one for one in sydeby.built_in() if one["name"] == "Using tools")


async def test_the_shop_s_answers_are_worked_out(session):
    """Each question's steps, really taken: the last thing the shop says has what the worked answer rests on."""
    for r in TOOLS["rungs"]:
        s = SAMPLES[r["name"]]
        async with mcp.hands([mcp.PRACTICE], session, None) as hands:
            for c in (c for step in s["steps"] for c in step):
                await hands.call(c["name"], json.dumps(c["arguments"]))
            assert all(a["ok"] for a in hands.acts), r["name"]
        used = [a["tool"] for a in hands.acts]
        assert all(passed(c, s["texts"][0], used) for c in r["checks"]), r["name"]
    shop = practice.Shop()
    unpaid = [o for o in shop.orders.values() if o["date"].startswith("2026-11") and not o["paid"]]
    assert [o["order"] for o in unpaid] == [1043, 1045, 1047]
    assert sum(shop.products[line["product"]]["price"] * line["count"] for o in unpaid for line in o["lines"]) == 258
    wanted = {o["order"]: line["count"] for o in shop.orders.values() for line in o["lines"] if line["product"] == 3 and not o["paid"]}
    assert wanted == {1043: 3, 1048: 2} and shop.products[3]["stock"]["silver"] == 4


async def test_both_sides_get_the_tools_and_a_blind_match_hides_them(pair, store, tmp_path):  # noqa: F811
    runner = Runner(store, lambda id: pair, servers=mcp.Servers(tmp_path))
    job = runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), TOOLS, {"room": 400, "blind": True, "servers": ["practice"]})
    assert await finish(runner) and job["state"] == "done", job
    match = store.match(job["match"])
    for r in match["rungs"]:
        assert all(a["acts"] and a["used"] == [x["tool"] for x in a["acts"]] for a in r["answers"]), r["name"]
        assert r["answers"][0]["acts"][0]["said"] == r["answers"][1]["acts"][0]["said"]
    held = match["rungs"][7]["answers"]
    assert all("1 left" in a["acts"][-1]["said"] for a in held)  # each had a shop of its own
    assert all(set(a) <= {"text", "passed", "cut", "problem"} for r in sydeby.view(match)["rungs"] for a in r["answers"])
    match["revealed"] = True
    page = sydeby.page(match)
    assert "find_products" in page and "Practice shop" not in page and "Loft light" not in page and str(tmp_path) not in page


async def test_a_voice_s_tools_are_played_beside_real_ones(session):
    voice, asked = voices.example(), []

    class Fake:
        async def ask(self, model, messages, *, tools, **how):
            asked.append((messages, [t["function"]["name"] for t in tools]))
            calls = [{"name": n, "arguments": a} for n, a in ((played, "{}"), ("check_stock", '{"product": 3}'))]
            return Reply(text="" if len(asked) == 1 else "Done", calls=calls if len(asked) == 1 else [])
    played = voice["tools"][0]["function"]["name"]
    async with mcp.hands([mcp.PRACTICE], session, None) as hands:
        reply, used = await voices.converse(Fake(), "m", [{"role": "user", "content": "Hi"}], voice, hands=hands)
    said = [m["content"] for m in asked[1][0] if m["role"] == "tool"]
    assert reply.text == "Done" and not reply.calls_left and used == [played, "check_stock"] and [a["tool"] for a in hands.acts] == ["check_stock"]
    assert said[0] == (voice["results"].get(played) or "Done.") and "on_the_shelf" in said[1] and {played, "check_stock"} <= set(asked[0][1])


async def test_a_side_s_files_are_its_own_and_go_with_the_match(session, old, lab):  # noqa: F811
    one = lab.servers.put({"name": "Old", "where": mcp.joined(old("refuses")["command"]), "on": ["write.note"]})
    async with lab.runner._hands(7, 0, 0, next(iter(lab.machines.values())), [one]) as first, \
            lab.runner._hands(7, 0, 1, next(iter(lab.machines.values())), [one]) as second:
        await asyncio.gather(first.call("write_note", '{"text": "a"}'), second.call("write_note", '{"text": "b"}'))
    folder = lab.runner.folder(7)
    assert [(folder / side / "note.txt").read_text() for side in ("1-first", "1-second")] == ["a", "b"]
    id = lab.store.add_match(sydeby.new([{"model": "a"}, {"model": "b"}], sydeby.ladder({"rungs": [{"task": "x"}]}), {"blind": False}, None)
                             | {"status": "done", "simulated": True, "problem": ""})
    mine = lab.runner.folder(id)
    mine.mkdir(parents=True)
    (mine / "kept.txt").write_text("x")
    async with session.delete(f"{lab.url}/api/sydeby/{id}", json={}) as r:
        assert r.status == 200 and not mine.exists() and folder.exists()


async def test_a_match_says_what_stopped_it(pair, store, tmp_path):  # noqa: F811
    servers = mcp.Servers(tmp_path)
    broken = servers.put({"name": "Broken", "where": "no-such-program-here"})
    runner, ladder = Runner(store, lambda id: pair, servers=servers), {"rungs": [{"task": "Hello"}]}
    with pytest.raises(ValueError, match="at least one"):
        runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), ladder, {"servers": [broken["id"]]})
    servers.put({"id": broken["id"], "on": ["x"]})
    job = runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), ladder, {"servers": [broken["id"]]})
    await finish(runner)
    assert job["state"] == "failed" and "no-such-program-here" in store.match(job["match"])["problem"]


def test_a_ladder_from_a_file_can_t_bring_a_server():
    one = sydeby.ladder({"rungs": [{"task": "x"}], "servers": ["evil"], "practice": "yes", "room": 4000})
    assert "servers" not in one and "practice" not in one and one["room"] == 4000


async def test_servers_through_the_api(lab, session, old):  # noqa: F811
    async def send(path, body, method="POST"):
        async with session.request(method, lab.url + path, json=body) as r:
            return r.status, await r.json()
    async with session.get(lab.url + "/api/mcp") as r:
        assert [s["name"] for s in (await r.json())["servers"]] == ["Practice shop"]
    where = mcp.joined(old("refuses")["command"])
    status, got = await send("/api/mcp", {"name": "Old", "where": where})
    mine = got["servers"][1]
    assert status == 200 and not got["problem"] and mine["on"] == ["look"] and [t["reads"] for t in mine["tools"]] == [True, False]
    status, got = await send("/api/mcp", {"id": mine["id"], "on": ["look", "write.note"]})
    assert got["servers"][1]["on"] == ["look", "write.note"]
    status, got = await send("/api/mcp", {"where": "no-such-program-here"})
    assert status == 200 and "There's no no-such-program-here" in got["problem"]
    assert (await send(f"/api/mcp/{mine['id']}", {}, "DELETE"))[1]["servers"][1]["name"] == "no-such-program-here"
    lab.token = "a-long-enough-token"
    session.headers["Authorization"] = f"Bearer {lab.token}"
    status, got = await send("/api/mcp", {"where": where})
    assert status == 400 and "this computer alone" in got["error"]  # from elsewhere, nobody gets to run a command here


async def test_a_slow_vote_doesn_t_undo_what_came_meanwhile(session, lab):  # noqa: F811
    match = sydeby.new([{"model": "a"}, {"model": "b"}], sydeby.ladder({"rungs": [{"task": "x"}, {"task": "y"}]}), {"blind": False}, None)
    for r in match["rungs"]:
        r["answers"] = [{"text": "x", "passed": [], "seconds": 1}] * 2
    id = lab.store.add_match(match | {"status": "done", "simulated": True, "problem": ""})

    async def slowly():
        yield b'{"rung": 0, '
        await asyncio.sleep(0.1)
        async with session.post(f"{lab.url}/api/sydeby/{id}/vote", json={"rung": 1, "pick": "tie"}) as r:
            assert r.status == 200
        yield b'"pick": "tie"}'
    async with session.post(f"{lab.url}/api/sydeby/{id}/vote", data=slowly(), headers={"Content-Type": "application/json"}) as r:
        assert r.status == 200 and [one["vote"] for one in (await r.json())["rungs"]] == ["tie", "tie"]


def test_a_command_reads_back_as_it_was_typed():
    for parts in (["npx", "-y", "a b"], ["x", ""], ["x", 'say "hi"'], ["x", "it's"], ["x", r"C:\Users\me"], ["x", r"C:\My files\{folder}"]):
        assert mcp.split(mcp.joined(parts)) == parts


# ---------- one program between two models, and the ones to add with a click ----------
def program(old, tmp_path, before="write.note", after="snap"):
    return old("refuses") | {"id": "app", "name": "App", "on": ["look"], "shared": True, "env": {"LOG": str(tmp_path / "log")},
                             "before": {"tool": before, "arguments": {"text": "clean"}}, "after": {"tool": after, "arguments": {"to": "{folder}/picture.png"}}}


async def test_two_models_take_turns_in_one_program(pair, store, old, tmp_path):  # noqa: F811
    servers, together = mcp.Servers(tmp_path), []
    servers.items["app"] = program(old, tmp_path)
    runner = Runner(store, lambda id: pair, lambda: together.append(sum(pair.sim.running.values())), servers=servers)
    job = runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), {"rungs": [{"task": "One"}, {"task": "Two"}]}, {"room": 30, "blind": True, "servers": ["app"]})
    assert await finish(runner) and job["state"] == "done", job
    match, folder = store.match(job["match"]), runner.folder(job["match"])
    done = [line.split()[:2] for line in (tmp_path / "log").read_text().splitlines()]
    assert done == [[side, tool] for side in ("1-first", "1-second", "2-second", "2-first") for tool in ("write.note", "snap")] and max(together[-8:]) <= 1
    seen = sydeby.view(match)
    assert match["mode"] == "turns" and seen["shared"] and all(set(a) <= {"text", "passed", "cut", "problem", "picture"} and a["picture"] for r in seen["rungs"] for a in r["answers"])
    match["rungs"][0]["flip"], match["revealed"] = True, True
    assert b"1-second" in sydeby.picture_at(match, 0, 0, folder) and b"1-first" in sydeby.picture_at(match, 0, 1, folder)
    page = sydeby.page(match, folder)
    assert page.count('"picture": "data:image/png;base64,') == 4 and str(tmp_path) not in page and "same program" in page
    assert '"picture"' not in sydeby.page(match).split("replay(document")[1]


async def test_a_program_that_isn_t_ready_or_keeps_nothing_says_so(pair, store, old, tmp_path):  # noqa: F811
    servers = mcp.Servers(tmp_path)
    runner, ladder = Runner(store, lambda id: pair, servers=servers), {"rungs": [{"task": "One"}]}
    servers.items["app"] = program(old, tmp_path, before="sulk")
    job = runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), ladder, {"room": 30, "servers": ["app"]})
    await finish(runner)
    assert job["state"] == "failed" and store.match(job["match"])["problem"] == "App isn't ready: Save your work first"
    servers.items["app"] = program(old, tmp_path, after="sulk")
    job = runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), ladder, {"room": 30, "servers": ["app"]})
    await finish(runner)
    answers = store.match(job["match"])["rungs"][0]["answers"]
    assert job["state"] == "done" and all("Save your work first" in a["unkept"] and "picture" not in a and a["text"] for a in answers)


def test_a_picture_is_a_picture(tmp_path):
    assert sydeby.picture(tmp_path) is None
    (tmp_path / "picture.png").write_text("<svg onload=alert(1)>")
    assert sydeby.picture(tmp_path) is None


def test_the_starters_hold_together():
    for s in starters.STARTERS:
        one = mcp.check_server({"where": mcp.joined(s["command"]), **{k: s[k] for k in ("on", "shared", "before", "after") if k in s}})
        assert one["command"] == s["command"] and one["on"] and s["about"] and s["needs"] and not s["about"].endswith("."), s["id"]
        assert re.search(r"@\d+\.\d+\.\d+|@[0-9a-f]{40}", " ".join(s["command"])), "say exactly which version"
    for code in (starters.BLENDER_BEFORE, starters.BLENDER_AFTER, *(c["arguments"]["code"] for s in SAMPLES.values() for k in ("steps", "others") for step in s.get(k, [])
                                                                    for c in step if c["name"] == "execute_blender_code")):
        compile(code, "blender", "exec")
    rules = json.loads(files("gpulab").joinpath("data/browser.json").read_text("utf-8"))["browser"]["launchOptions"]["args"][0]
    assert all(f"MAP {name} ~NOTFOUND" in rules for name in ("localhost", "127.*", "192.168.*", "10.*", "172.16.*", "172.31.*", "[::*", "*.local"))


async def test_adding_a_starter(lab, session, old, monkeypatch):  # noqa: F811
    monkeypatch.setattr(starters, "STARTERS", [{"id": "old", "name": "Old", "about": "An old one", "needs": "Nothing", "from": "here", "shared": True,
                                                "command": old("refuses")["command"], "on": ["write.note"], "before": {"tool": "look", "arguments": {}}}])

    async def send(body):
        async with session.post(lab.url + "/api/mcp", json=body) as r:
            return r.status, await r.json()
    async with session.get(lab.url + "/api/mcp") as r:
        assert (await r.json())["starters"] == [{"id": "old", "name": "Old", "about": "An old one", "needs": "Nothing", "from": "here"}]
    status, got = await send({"starter": "old"})
    mine = got["servers"][1]
    assert status == 200 and not got["problem"] and (mine["id"], mine["on"], mine["shared"], mine["before"], mine["after"]) == ("old", ["write.note"], True, "look", None)
    got = (await send({"id": "old", "on": ["look"], "after": 'write.note {"text": "kept"}'}))[1]["servers"][1]
    assert (got["on"], got["shared"], got["before"], got["after"]) == (["look"], True, "look", "write.note")
    assert (await send({"id": "old", "before": "look {nope"}))[0] == 400 and (await send({"starter": "nothing"}))[0] == 404
    lab.token = "a-long-enough-token"
    session.headers["Authorization"] = f"Bearer {lab.token}"
    assert (await send({"starter": "old"}))[0] == 400


def test_a_ladder_says_which_starter_it_s_about():
    assert sydeby.ladder({"rungs": [{"task": "x"}], "starter": "blender"})["starter"] == "blender"
    assert "starter" not in sydeby.ladder({"rungs": [{"task": "x"}], "starter": "something else"})


@pytest.mark.skipif(os.name == "nt", reason="Windows tells every app the same places")
def test_an_app_opened_from_its_icon_still_finds_npx(monkeypatch, tmp_path):
    (tmp_path / ".local/bin").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert mcp.paths().startswith("/usr/bin:/bin") and str(tmp_path / ".local/bin") in mcp.paths().split(":")


def test_only_plain_settings_reach_a_command():
    assert not re.search("KEY|TOKEN|SECRET|PASS", " ".join(mcp.PASSED_ON).replace("PASSED", ""))
