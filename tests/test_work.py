"""Benchmarks from the web, prompts of your own, voices and SydeBy."""

import asyncio
import json
import re
import shutil
import subprocess
from importlib.resources import files

import pytest
from aiohttp import web
from conftest import FILES, config
from test_lab import finish, lab, store  # noqa: F401

from gpulab import custom, sydeby, voices
from gpulab.benchmarks import CATALOG, RULES, Benchmarks, follows
from gpulab.checks import KINDS, check, checks, passed
from gpulab.engine import Engine
from gpulab.machines import Machine, config_gpus
from gpulab.runner import Runner
from gpulab.sim import DEMOS, Sim, serve
from gpulab.store import accept, export, shared

SAMPLES = {s["name"]: s for s in json.loads(files("gpulab").joinpath("data/samples.json").read_text("utf-8"))["samples"]}


# ---------- checks ----------
@pytest.mark.parametrize("kind, value, yes, no", [
    ("has", "Blue", "a blue door", "a green door"), ("any", "can't, cannot", "I can\u2019t do that", "Done"),
    ("lacks", "#", "no tags", "#tag"), ("lacks", "Sure", "Measured.", "Sure, done"), ("exact", "Mia", "Thinking.\nANSWER: **Mia**.", "ANSWER: Pia"),
    ("exact", "] )", "ANSWER: ] )", "ANSWER: ) ]"), ("number", "1,200", "So: ANSWER: $1200.00", "ANSWER: 120"),
    ("letter", "C", "ANSWER: (C) because", "ANSWER: Can't say"), ("json", "who, what", '```json\n[{"who": 1, "what": 2}]\n```', '[{"who": 1}]'),
    ("least", 3, "one two three", "one two"), ("most", 3, "one two three", "one two three four"),
    ("sentences", 1, "It's 3.5 degrees.", "Yes. It is."),
])
def test_what_a_check_lets_through(kind, value, yes, no):
    one = check({"kind": kind, "value": value})
    assert passed(one, yes) and not passed(one, no)


def test_checks_on_tools_and_checks_that_aren_t():
    assert passed(check({"kind": "calls", "value": "lights, music"}), "", ["music"]) and passed(check({"kind": "alone"}), "Hi", [])
    assert not passed(check({"kind": "alone"}), "Hi", ["music"])
    for raw in ({"kind": "regex", "value": "(a+)+$"}, {"kind": "follows", "value": {"rule": "x"}}, {"kind": "has", "value": " "},
                {"kind": "most", "value": "many"}, {"kind": "number", "value": "seven"}, {"kind": "letter", "value": "AB"}, "has"):
        with pytest.raises(ValueError):
            check(raw)
    with pytest.raises(ValueError, match="12"):
        checks([{"kind": "has", "value": "x"}] * 13)


def test_the_page_knows_every_kind_of_check():
    script = files("gpulab").joinpath("web/replay.js").read_text("utf-8")
    for name in ("CHECKS", "SAID"):
        said = re.search(rf"const {name} = \{{(.*)\}};", script)[1]
        assert set(re.findall(r"(\w+): [\"(]", said)) >= set(KINDS), name


# ---------- ladders and the example voice ----------
def test_every_built_in_prompt_has_an_answer_that_passes():
    ladders = sydeby.built_in()
    assert len(ladders) == 7 and all(6 <= len(one["rungs"]) <= 10 for one in ladders)
    for r in (r for one in ladders for r in one["rungs"]):
        used = [c["name"] for step in SAMPLES[r["name"]].get("steps", []) for c in step]
        assert r["checks"] and all(passed(c, SAMPLES[r["name"]]["texts"][0], used) for c in r["checks"]), r["name"]
    for q in voices.example()["questions"]:
        s = SAMPLES[q["name"]]
        assert all(passed(c, s["texts"][0], (s["call"] or "").split(", ") if s["call"] else []) for c in q["checks"]), q["name"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node to run JavaScript")
def test_the_worked_functions_pass_their_own_tests():
    script = """const same = (a, b) => JSON.stringify(a) === JSON.stringify(b), bad = [];
for (const { code, fn, tests } of JSON.parse(require("fs").readFileSync(0))) {
  const made = new Function(`${code}\\nreturn ${fn};`)();
  for (const t of tests) { let got, threw = false; try { got = made(...structuredClone(t.args)); } catch { threw = true; }
    if (t.throws ? !threw : threw || !same(got, t.want)) bad.push([fn, t.args, threw || got]); } }
console.log(JSON.stringify(bad));"""
    rungs = [r for one in sydeby.built_in() for r in one["rungs"] if r.get("build") == "js"]
    asked = [{"code": re.search(r"```\w+\n(.*?)```", SAMPLES[r["name"]]["texts"][0], re.DOTALL)[1], "fn": r["fn"], "tests": r["tests"]} for r in rungs]
    done = subprocess.run(["node", "-e", script], check=False, input=json.dumps(asked), capture_output=True, text=True, timeout=30)
    assert len(rungs) == 8 and done.stdout.strip() == "[]", done.stdout + done.stderr


def test_what_a_coding_task_can_be():
    good = {"task": "Add", "build": "js", "fn": "add", "tests": [{"args": [1, 2], "want": 3}, {"args": [], "throws": True, "note": "x"}]}
    made = custom.part(good)
    assert made["tests"] == [{"args": [1, 2], "want": 3}, {"args": [], "throws": True}] and "tests" not in custom.part({"task": "x", "build": "page", "tests": [1]})
    assert "build" not in custom.part({"task": "x"}) and custom.mark(custom.test(good)) != custom.mark(custom.test({**good, "fn": "sum"}))
    for change in ({"build": "python"}, {"fn": "a; steal()"}, {"fn": ""}, {"tests": []}, {"tests": [{"args": 1, "want": 1}]}, {"tests": [{"args": []}]},
                   {"tests": [{"args": [], "want": 1, "throws": True}]}, {"tests": [{"args": [], "want": 1}] * 41}):
        with pytest.raises(ValueError):
            custom.part({**good, **change})


async def test_the_page_s_test_results_are_kept_on_the_right_side(pair, store):  # noqa: F811
    runner, ladder = Runner(store, lambda id: pair), {"rungs": [{"task": "Add", "build": "js", "fn": "add", "tests": [{"args": [1], "want": 1}] * 2}]}
    job = runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), ladder, {"room": 30, "blind": True})
    await finish(runner)
    match = store.match(job["match"])
    match["rungs"][0]["flip"] = True
    sydeby.tested(match, 0, 0, [{"ok": True, "got": "1"}, {"ok": 1, "got": "2" * 999}])
    assert [("tested" in a) for a in match["rungs"][0]["answers"]] == [False, True] and "tested" in sydeby.view(match)["rungs"][0]["answers"][0]
    assert [t["ok"] for t in match["rungs"][0]["answers"][1]["tested"]] == [True, False] and len(match["rungs"][0]["answers"][1]["tested"][1]["got"]) == 300
    match["revealed"] = True
    assert sydeby.view(match)["tally"]["worked"] == [0, 1] and sydeby.view(match)["tally"]["tested"] == [0, 2]
    for rung, place, results in ((1, 0, []), (0, 2, []), (0, 0, [{"ok": True}]), (0, 0, "x"), (0, True, [{}, {}])):
        with pytest.raises(ValueError):
            sydeby.tested(match, rung, place, results)


async def test_a_model_s_code_is_sealed_off(lab, session):  # noqa: F811
    async with session.get(lab.url + "/web/sealed.html") as r:
        rules = r.headers["Content-Security-Policy"]
    assert "sandbox allow-scripts;" in rules and "allow-same-origin" not in rules and "default-src 'none'" in rules and "connect-src" not in rules
    async with session.get(lab.url + "/") as r:
        assert "frame-src 'self'" in r.headers["Content-Security-Policy"] and "unsafe-inline' blob" not in r.headers["Content-Security-Policy"]
    script = files("gpulab").joinpath("web/replay.js").read_text("utf-8")
    assert script.count('el("iframe"') == 1 and 'sandbox: "allow-scripts"' in script


def test_the_sums_in_the_ladders():
    from itertools import product
    assert sum(1 for t in product((1, 2, 3), repeat=4) if sum(t) == 8) == 19
    assert sum((n % 3 == 0) != (n % 5 == 0) for n in range(1, 201)) == 80
    want = {r["name"]: r["checks"][0]["value"] for one in sydeby.built_in() for r in one["rungs"]}
    assert want["Balls in boxes"] == "19" and want["Threes or fives"] == "80" and float(want["Add up the travel"]) == 212 + 34.5 + 425
    assert float(want["What's wrong with this invoice"]) == 291 - (40 * 1.5 + 12 * 7 + 5 * 18)


def test_a_ladder_that_won_t_do():
    good = {"task": "Say hello"}
    assert sydeby.ladder({"rungs": [good]})["rungs"][0]["name"] == "Say hello"
    for raw in ({}, {"rungs": []}, {"rungs": [good] * 13}, {"rungs": [good, {"task": " "}]}):
        with pytest.raises(ValueError):
            sydeby.ladder(raw)
    with pytest.raises(ValueError, match="Prompt 2"):
        sydeby.ladder({"rungs": [good, {"task": ""}]})


# ---------- voices ----------
def test_a_voice_file_is_checked():
    one = voices.example()
    assert len(one["tools"]) == 4 and voices.voice(one) == one
    for change in ({"name": ""}, {"system": " "}, {"tools": [{"name": "x"}]}, {"format": "other/1"}, {"questions": [{"name": "x"}]}):
        with pytest.raises(ValueError):
            voices.voice(one | change)


async def test_a_voice_gets_stand_in_results_and_never_runs_a_tool(sim, session):
    one = voices.example()
    reply, used = await voices.converse(Engine(session, sim.url), "big", [{"role": "user", "content": "Turn off the lights in the hall."}],
                                        one, max_tokens=200, seed=1)
    assert used == ["set_lights"] and reply.text in SAMPLES["Lights out"]["texts"]
    first, then = sim.asked[-2:]
    assert first["messages"][0] == {"role": "system", "content": one["system"]} and first["messages"][1]["content"].startswith("[Kitchen")
    assert then["messages"][-1]["role"] == "tool" and then["messages"][-1]["content"] == "Done."


async def test_a_model_that_never_stops_calling_tools_is_ended(aiohttp_server_factory, session):
    async def always(body):
        return 200, [{"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"name": "set_lights", "arguments": "{}"}}]}}]}]
    url = await aiohttp_server_factory(always)
    reply, used = await voices.converse(Engine(session, url), "x", [{"role": "user", "content": "Hi"}], voices.example(), max_tokens=20)
    assert len(used) == voices.TURNS and reply.text == ""


# ---------- a prompt of your own ----------
async def test_a_prompt_of_your_own_goes_to_each_model(machine, store):  # noqa: F811
    runner = Runner(store, lambda id: machine)
    voice = store.keep("voice", "Marlow", voices.example())
    test = {"task": "Lock the front door, would you?", "checks": [{"kind": "alone"}], "tries": 2, "voice": voice}
    runner.start([{"machine": "m1", "model": m} for m in FILES], ["custom"], {"custom": test})
    job = await finish(runner)
    assert job["state"] == "done" and job["kind"] == "custom", job
    run = store.all()[0]
    kept = run["results"]["custom"]
    assert len(kept["answers"]) == 2 and kept["answers"][0]["passed"] == [True] and kept["voice"] == "Marlow"
    assert kept["mark"] == store.all()[1]["results"]["custom"]["mark"]
    gone = shared(run)
    assert "custom" not in gone["results"] and "Lock the front door" not in json.dumps(gone) and "Lock the front" not in export([run], "json")[0]


def test_what_s_sent_is_what_was_written():
    one = custom.test({"role": "You are terse.", "task": "Sum it up.", "source": "Long text", "shape": "One line."})
    assert custom.messages(one) == [{"role": "system", "content": "You are terse."},
                                    {"role": "user", "content": "Sum it up.\n\nWork from this:\n\nLong text\n\nOne line."}]
    assert custom.mark(one) != custom.mark(one | {"temperature": 0.5}) and custom.mark(one) == custom.mark(one | {"name": "Other"})
    for raw in ({"task": ""}, {"task": "x", "tries": 11}, {"task": "x", "room": 5}, {"task": "x", "thinking": "lots"}, {"task": "x", "voice": "1"}):
        with pytest.raises(ValueError):
            custom.test(raw)


# ---------- benchmarks ----------
@pytest.fixture
async def hugging_face():
    """A stand-in for Hugging Face's rows, that asks for a rest once."""
    seen = []

    async def rows(request):
        q = request.query
        seen.append(dict(q))
        if len(seen) == 1:
            return web.json_response({"error": "slow down"}, status=429, headers={"Retry-After": "0"})
        start, length = int(q["offset"]), int(q["length"])
        made = [{"row": {"question": f"What is {i} + 1?", "answer": f"Add one.\n#### {i + 1}"}} for i in range(start, min(40, start + length))]
        return web.json_response({"rows": made, "num_rows_total": 40})

    async def splits(request):
        return web.json_response({"splits": [{"config": "main", "split": "train"}, {"config": "main", "split": "test"}]})
    app = web.Application()
    app.add_routes([web.get("/rows", rows), web.get("/splits", splits)])
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    yield f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}", seen
    await runner.cleanup()


async def test_a_benchmark_is_fetched_once_and_compared(tmp_path, hugging_face, session, machine, sim, store):  # noqa: F811
    url, seen = hugging_face
    bench = Benchmarks(tmp_path, url)
    with pytest.raises(ValueError, match="Fetch"):
        bench.check_sets([{"id": "gsm8k", "count": 30}])
    look = await bench.look(session, "https://huggingface.co/datasets/someone/sums")
    assert look["split"] == "test" and look["guess"]["question"] == "question" and look["guess"]["how"] == "number"
    added = await bench.add(session, {**{k: look[k] for k in ("dataset", "config", "split")}, "question": "question", "answer": "answer", "how": "number"})
    assert added["answer"] == "1" and "What is 0 + 1?" in added["example"]
    assert await bench.fetch(session, added["id"], 20) >= 20
    first, asked = [q["id"] for q in bench.questions(added["id"], 20)], len(seen)
    assert await bench.fetch(session, added["id"], 20) >= 20 and len(seen) == asked  # nothing asked for twice
    await bench.fetch(session, added["id"], 40)
    assert [q["id"] for q in bench.questions(added["id"], 20)] == first  # a longer one starts with the shorter one's

    sim.find = bench.find
    runner = Runner(store, lambda id: machine, benchmarks=bench)
    runner.start([{"machine": "m1", "model": m} for m in ("big", "small")], ["benchmarks"], {"benchmarks": [{"id": added["id"], "count": 40}]})
    job = await finish(runner)
    assert job["state"] == "done" and job["kind"] == "standard", job
    run = store.all()[0]
    said = run["headlines"]["benchmarks"][added["id"]]
    assert said["asked"] == 40 and 0 < said["right"] < 40
    away = shared(run)
    assert all("text" not in a for a in away["results"]["benchmarks"]["sets"][added["id"]]["answers"]) and accept(away)
    bench.remove(added["id"])
    assert added["id"] not in [b["id"] for b in bench.listed()]


def test_each_benchmark_says_where_it_s_from(tmp_path):
    for b in Benchmarks(tmp_path).listed():
        assert b["source"].startswith("https://huggingface.co/datasets/") and b["licence"] and b["counts"], b["id"]
    assert len({b["id"] for b in CATALOG}) == len(CATALOG)


@pytest.mark.parametrize("rule, given, yes, no", [
    ("punctuation:no_comma", {}, "No commas here", "One, two"),
    ("change_case:english_lowercase", {}, "all small", "Not All"),
    ("detectable_format:number_bullet_lists", {"num_bullets": 2}, "* a\n* b", "* a"),
    ("startend:quotation", {}, '"Said"', "Said"),
    ("nothing:like_it", {}, None, "text"),
])
def test_ifeval_s_rules(rule, given, yes, no):
    assert not follows(rule, given, no) and (yes is None or follows(rule, given, yes))
    assert len(RULES) >= 20


# ---------- SydeBy ----------
def test_which_card_a_model_is_set_to():
    text = '{"defaults": {"gpu": "1"}, "models": [{"model": "/m/a.basalt", "alias": "a", "gpu": "0"}, {"model": "/m/b.basalt"}, {"model": "/m/c.basalt", "gpu": "0,1"}, {"model": "/m/d.basalt", "gpu": "all"}]}'
    assert config_gpus(text) == {"a": [0], "b.basalt": [1], "c.basalt": [0, 1]}


@pytest.fixture
async def pair(session):
    """Two cards, with a model loaded on each."""
    _, cards, held, loaded, own = DEMOS[1]
    sim = Sim(cards, held, loaded, own=own)
    runner, sim.url = await serve(sim)
    made = Machine(config(sim.url, packs=held), session)
    await made.look()
    made.sim = sim
    yield made
    await made.close()
    await runner.cleanup()


def sides(*models):
    return [{"machine": "m1", "model": m} for m in models]


async def test_two_cards_answer_at_the_same_moment(pair, store):  # noqa: F811
    pair.sim.pace, together = 0.02, []
    runner = Runner(store, lambda id: pair, lambda: together.append(sum(pair.sim.running.values())))
    job = runner.start_match(sides("glimmer-3.00", "qwen4-3.00"), sydeby.built_in()[0], {"room": 400})
    assert await finish(runner) and job["state"] == "done", job
    match = sydeby.view(store.match(job["match"]))
    assert match["mode"] == "together" and max(together) == 2 and len(match["rungs"]) == 8
    assert all(a["text"] and a["beat"][-1][1] == len(a["text"]) and a["write"] for r in match["rungs"] for a in r["answers"])
    assert [s["model"] for s in match["sides"]] == ["glimmer-3.00", "qwen4-3.00"] and match["tally"]["asked"] == [8, 8]
    assert all(len(s["cards"]) == 1 for s in match["sides"])
    assert pair.sim.loaded == "qwen4-nvfp4 glimmer-3.50"  # both cards have what they had


async def test_one_card_takes_turns_and_the_loaded_one_goes_first(machine, sim, store):  # noqa: F811
    runner = Runner(store, lambda id: machine)
    job = runner.start_match(sides("small", "big"), {"rungs": [{"task": "One"}, {"task": "Two"}]}, {"room": 30})
    await finish(runner)
    match = sydeby.view(store.match(job["match"]))
    assert job["state"] == "done" and match["mode"] == "turns" and sim.loaded == "big"
    order = [b["model"] for b in sim.asked if b["messages"][-1]["content"] in ("One", "Two")]
    assert order in (["big", "big", "small", "small"], ["small", "small", "big", "big"]) and all(all(r["answers"]) for r in match["rungs"])


async def test_a_blind_match_tells_nothing_until_it_s_judged(pair, store):  # noqa: F811
    runner = Runner(store, lambda id: pair)
    job = runner.start_match(sides("qwen4-nvfp4", "glimmer-3.50"), sydeby.built_in()[1], {"room": 400, "blind": True})
    assert job["live"] is None
    await finish(runner)
    kept = store.match(job["match"])
    seen = sydeby.view(kept)
    assert seen["tally"] is None and {s["model"] for s in seen["sides"]} == {"glimmer-3.50", "qwen4-nvfp4"} and all(set(s) == {"model"} for s in seen["sides"])
    for r in seen["rungs"]:
        assert r["order"] is None and all(set(a) <= {"text", "passed", "cut", "problem", "tested"} for a in r["answers"])
    with pytest.raises(ValueError):
        sydeby.vote(kept, 0, "best")
    for i, r in enumerate(kept["rungs"]):  # vote for the second model each time, wherever it was put
        sydeby.vote(kept, i, "left" if r["flip"] else "right")
    assert sydeby.view(kept)["rungs"][0]["vote"] in ("left", "right") and sydeby.view(kept)["tally"] is None
    kept["revealed"] = True
    done = sydeby.view(kept)
    assert done["tally"]["votes"] == [0, 8] and done["tally"]["called"] == 1 and done["tally"]["chance"] < 0.05
    with pytest.raises(ValueError, match="closed"):
        sydeby.vote(kept, 0, "tie")


def test_the_sides_are_shuffled_and_a_close_one_isn_t_called():
    rungs = [{"task": str(i)} for i in range(12)]
    made = [sydeby.new([{"model": "a"}, {"model": "b"}], sydeby.ladder({"rungs": rungs}), {"blind": True}, None) for _ in range(20)]
    flips = [r["flip"] for m in made for r in m["rungs"]]
    assert 60 < sum(flips) < 180
    match = made[0]
    for i, r in enumerate(match["rungs"]):
        r["answers"], r["vote"] = [{"text": "x", "passed": [], "seconds": 1}] * 2, int(i < 7)
    assert sydeby.tally(match)["votes"] == [5, 7] and sydeby.tally(match)["called"] is None


async def test_what_a_match_can_t_be(pair, store):  # noqa: F811
    runner, ladder = Runner(store, lambda id: pair), sydeby.built_in()[0]
    for who, one in ((sides("glimmer-3.00"), ladder), (sides("glimmer-3.00", "glimmer-3.00"), ladder), (sides("glimmer-3.00", "none"), ladder),
                     (sides("glimmer-3.00", "qwen4-3.00"), {"rungs": []}), (None, ladder)):
        with pytest.raises(ValueError):
            runner.start_match(who, one, {})
    assert not store.matches()


async def test_stopping_a_match_keeps_what_was_answered(pair, store):  # noqa: F811
    pair.sim.pace = 0.05
    runner = Runner(store, lambda id: pair)
    job = runner.start_match(sides("glimmer-3.00", "qwen4-3.00"), sydeby.built_in()[1], {"room": 400})
    while job["rung"] < 2:
        await asyncio.sleep(0.01)
    await runner.stop()
    match = store.match(job["match"])
    assert match["status"] == "stopped" and all(match["rungs"][0]["answers"]) and pair.sim.loaded == "qwen4-nvfp4 glimmer-3.50"


async def test_a_vote_during_a_match_isn_t_lost(pair, store):  # noqa: F811
    pair.sim.pace = 0.03
    runner = Runner(store, lambda id: pair)
    job = runner.start_match(sides("glimmer-3.00", "qwen4-3.00"), sydeby.built_in()[0], {"room": 400, "blind": True})
    while not all(store.match(job["match"])["rungs"][0]["answers"]):
        await asyncio.sleep(0.01)
    match = store.match(job["match"])
    sydeby.vote(match, 0, "tie")
    store.save_match(match["id"], match)
    await finish(runner)
    assert store.match(job["match"])["rungs"][0]["vote"] == "tie" and store.match(job["match"])["status"] == "done"


async def test_a_match_s_page_stands_alone_and_gives_nothing_away(pair, store):  # noqa: F811
    runner = Runner(store, lambda id: pair)
    ladder = {"name": "Mine", "rungs": [{"task": "Say </script><script>alert(1)</script>", "role": "A SECRET ROLE"}]}
    voice = store.keep("voice", "Marlow", voices.example())
    job = runner.start_match(sides("glimmer-3.00", "qwen4-3.00"), ladder, {"room": 40, "voice": voice})
    await finish(runner)
    page = sydeby.page(store.match(job["match"]))
    assert "Marlow" in page and voices.example()["system"][:40] not in page and "SECRET ROLE" not in page and "Bench box" not in page and "alert(1)</script>" not in page
    assert not re.search(r"""(?:src|href)=["']?(?!data:)|url\((?!data:)|import |@import""", re.sub(r"data:font/woff2;base64,[^)]*", "data:", page))


# ---------- the addresses ----------
async def test_a_visit_to_the_new_parts(lab, session):  # noqa: F811
    async def get(path, status=200):
        async with session.get(lab.url + path) as r:
            assert r.status == status, await r.text()
            return await (r.json() if r.content_type == "application/json" else r.text())

    async def post(path, body=None, status=200):
        async with session.post(lab.url + path, json=body or {}) as r:
            assert r.status == status, await r.text()
            return await r.json()
    box = (await get("/api/state"))["machines"][0]["id"]
    assert len((await get("/api/benchmarks"))["benchmarks"]) == 10
    voice = await post("/api/voices", voices.example())
    assert (await post("/api/voices", voices.example()))["id"] == voice["id"] and "system" not in voice
    said = await post("/api/custom/preview", {"task": "Hello", "role": "Be brief.", "voice": voice["id"]})
    assert said["messages"][0]["content"].endswith("Be brief.") and said["tools"][0] == "set_lights"
    ladders = await get("/api/ladders")
    assert ladders["voices"][0]["voice"] == voice["id"] and len(ladders["built"]) == 7
    mine = await post("/api/ladders", {"name": "Mine", "rungs": [{"task": "One"}]})
    await post("/api/ladders", {"id": mine["id"], "name": "Mine still", "rungs": [{"task": "One"}, {"task": "Two"}]})
    ladder = json.loads(await get_text(session, lab.url + f"/api/ladders/{mine['id']}/file"))
    assert ladder["name"] == "Mine still" and "id" not in ladder and (await post("/api/ladders", ladder))["id"] != mine["id"]

    two = [{"machine": box, "model": m} for m in FILES]
    job = await post("/api/sydeby/start", {"sides": two, "ladder": ladder, "options": {"blind": True, "room": 20}})
    await finish(lab.runner)
    at = f"/api/sydeby/{job['match']}"
    await get(at + "/page", 400)  # not while the names are covered
    await post(at + "/vote", {"rung": 0, "pick": "left"})
    await post(at + "/vote", {"rung": 7, "pick": "left"}, 400)
    assert (await get("/api/sydeby"))["matches"][0]["voted"] == 1
    assert (await post(at + "/reveal"))["tally"]["voted"] == 1
    assert "<!doctype html>" in await get(at + "/page")

    entries = [{"machine": box, "model": m} for m in FILES]
    await post("/api/bench/start", {"entries": entries, "tests": ["exam", "custom"], "options": {"size": "quick", "custom": {"task": "Hi"}}})
    await finish(lab.runner)
    assert (await get("/api/compare?ids=1,2"))["answers"] == [{"id": "exam", "name": "Exam"}]
    rows = (await get("/api/answers?ids=1,2&of=exam"))["answers"]
    assert len(rows) == 60 and rows[0]["differ"] and rows[0]["prompt"] and rows[0]["answers"][0]["text"] and not rows[-1]["differ"]
    for path in (f"/api/voices/{voice['id']}", f"/api/ladders/{mine['id']}", at):
        async with session.delete(lab.url + path, json={}) as r:
            assert r.status == 200, path
    assert not (await get("/api/voices"))["voices"] and not (await get("/api/sydeby"))["matches"]


async def get_text(session, url):
    async with session.get(url) as r:
        return await r.text()
