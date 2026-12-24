import json

import pytest

from gpulab import compare
from gpulab.engine import Engine, EngineError
from gpulab.trials import Bench, exam, recall, registry, speed, tools


def test_the_exam_is_the_same_every_time_and_a_longer_one_holds_the_shorter():
    short, long = exam.questions(2), exam.questions(5)
    assert short == exam.questions(2) and len(long) == 150
    assert {q["id"]: q for q in long}.items() >= {q["id"]: q for q in short}.items()


def test_the_exam_marks_its_own_answers_right_and_others_wrong():
    for q in exam.questions(12):
        want = json.dumps(q["answer"]) if isinstance(q["answer"], dict) else q["answer"]
        assert exam.right(q, f"Let me see.\n**ANSWER:** {want}"), q
        assert not exam.right(q, "ANSWER: 123456789"), q
        assert not exam.right(q, f"It's {want}"), q


@pytest.mark.parametrize("said, ok", [("ANSWER: 1,204", True), ("answer: `1204`.", True), ("ANSWER: 1204 crates", True),
                                      ("ANSWER: 7\nANSWER: 1204", True), ("ANSWER: 1204.5", False), ("ANSWER: -1204", False),
                                      ("ANSWER: 1204 or 1205", False), ("ANSWER:", False)])
def test_a_number_is_read_the_way_people_write_it(said, ok):
    assert exam.right({"kind": "table", "answer": 1204}, said) is ok


def test_the_code_question_prints_what_it_says(capsys):
    for q in exam.questions(12):
        if q["kind"] == "code":
            exec(q["prompt"].split("```python\n")[1].split("```")[0], {})  # noqa: S102  # our own text, made in exam.trace
            assert int(capsys.readouterr().out) == q["answer"]


def test_tool_calls_are_judged_on_the_tool_and_its_arguments():
    case = {"say": "", "call": "set_timer", "args": {"minutes": 9}}
    call = lambda args, name="set_timer": [{"name": name, "arguments": args}]
    assert tools.judge(case, call('{"minutes": 9}'))[0]
    for calls in ([], call('{"minutes": 8}'), call('{"minutes": true}'), call("nine"), call('{"minutes": 9, "extra": 1}'),
                  call('{"minutes": 9}', "set_light"), call('{"minutes": 9}') * 2, call("[9]")):
        assert not tools.judge(case, calls)[0]
    assert tools.judge({"say": "", "call": None, "args": {}}, [])[0]


def test_every_tool_case_fits_its_tool_s_own_schema():
    known = {t["function"]["name"]: t["function"]["parameters"] for t in tools.TOOLS}
    for case in tools.cases():
        if case["call"]:
            assert set(known[case["call"]]["required"]) <= set(case["args"]) <= set(known[case["call"]]["properties"])


async def test_every_test_runs_and_takes_the_steps_it_planned(sim, session):
    for name, module in registry().items():
        steps = []
        bench = Bench(Engine(session, sim.url), "big", 40000, step=lambda: steps.append(1))  # noqa: B023
        options = {"size": "quick", "reps": 2}
        result = json.loads(json.dumps(await module.run(bench, options)))
        assert len(steps) == module.plan(options, 40000), name
        assert module.headline(result), name


async def test_no_two_timed_prompts_begin_alike(sim, session):
    await speed.run(Bench(Engine(session, sim.url), "big", 40000), {"reps": 3})
    starts = [str(b["messages"][0]["content"])[:14] for b in sim.asked]
    assert len(set(starts)) == len(starts)


def test_prompts_stay_inside_the_model_s_context():
    assert speed.sizes({}, 32768) == [2048, 8192] and recall.sizes({}, 32768) == [8192]


# ---------- the engine client ----------
async def test_a_server_that_refuses_the_thinking_switch_is_asked_without_it(session, aiohttp_server_factory):
    seen = []

    async def handler(body):
        seen.append(body)
        if "reasoning_effort" in body:
            return 400, {"error": {"message": "Unknown field reasoning_effort"}}
        return 200, [{"choices": [{"delta": {"content": "hi"}}]}, {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 1}}]

    engine = Engine(session, await aiohttp_server_factory(handler))
    assert (await engine.ask("m", [], max_tokens=5)).text == "hi"
    await engine.ask("m", [], max_tokens=5)
    assert engine.no_effort and [("reasoning_effort" in b) for b in seen] == [True, False, False]


async def test_a_prompt_too_long_is_an_error_and_not_asked_twice(session, aiohttp_server_factory):
    seen = []

    async def handler(body):
        seen.append(body)
        return 400, {"error": {"message": "the prompt is over the context"}}

    with pytest.raises(EngineError, match="over the context"):
        await Engine(session, await aiohttp_server_factory(handler)).ask("m", [], max_tokens=5)
    assert len(seen) == 1


async def test_without_the_server_s_timings_the_lab_times_it(session, aiohttp_server_factory):
    async def handler(body):
        words = [{"choices": [{"delta": {"content": f"w{i} "}}]} for i in range(5)]
        return 200, [*words, {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 5}}]

    reply = await Engine(session, await aiohttp_server_factory(handler, pause=0.02)).ask("m", [], max_tokens=5)
    assert reply.clock == "lab" and 20 < reply.write_tok_s < 60 and reply.first_s > 0


# ---------- comparing ----------
def exam_result(rights: list[bool]) -> dict:
    return {"seed": 1, "answers": [{"id": f"k/1/{i}", "right": r} for i, r in enumerate(rights)]}


def test_a_small_difference_is_too_close_to_call_and_a_lopsided_one_isn_t():
    base = exam_result([True] * 100)
    assert compare.exam(base, exam_result([True] * 97 + [False] * 3))["verdict"] == "close"
    worse = compare.exam(base, exam_result([True] * 88 + [False] * 12))
    assert worse["verdict"] == "worse" and worse["lost"] == 12 and worse["won"] == 0


def test_the_chance_is_mcnemar_s_exact_one():
    assert compare.chance(0, 5) == pytest.approx(0.0625) and compare.chance(4, 4) == 1.0 and compare.chance(0, 0) == 1.0


def test_only_questions_both_were_asked_count():
    assert compare.exam(exam_result([True] * 60), exam_result([True] * 150))["shared"] == 60
    assert compare.exam(exam_result([True]), {"seed": 2, "answers": []}) is None


def test_drift_counts_to_the_first_difference():
    a = {"unit": "tokens", "answers": [list("abcdef"), list("abc")]}
    b = {"unit": "tokens", "answers": [list("abcxef"), list("abc")]}
    got = compare.drift(a, b)
    assert got["until"] == 3 and got["whole"] == 1 and got["share"] == 75.0
    assert compare.drift(a, {"unit": "words", "answers": []}) is None
