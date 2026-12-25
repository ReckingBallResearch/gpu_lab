"""Exam: questions with one right answer, made fresh by rule rather than taken from a published test.

Published benchmarks end up in training data, and a model that has seen the answers says little about how much a smaller
build lost. These are generated from a seed, so every model gets the same ones, nobody has seen them, and each answer is
worked out here rather than looked up. Three levels of each kind, so a strong model isn't all right and a weak one isn't
all wrong: it's in between that builds can be told apart.
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import random
import re

from . import Bench

NAME = "Exam"
WHAT = "Questions with one right answer, the same for every model"
SIZES = {"quick": 2, "standard": 5, "long": 12}
"""Questions of each kind and level: 60, 150 or 360 in all."""
SEED = 1
ROOM = {"off": 900, "as it comes": 6000, "low": 3000, "high": 12000}
PEOPLE = ("Ana", "Bo", "Cleo", "Dev", "Esme", "Finn", "Gita", "Hugo", "Iris", "Jon")
COLORS = ("red", "blue", "green", "white", "black", "orange", "purple", "brown", "pink", "gray")
CITIES = ("Oslo", "Lima", "Cairo", "Perth", "Quito")
GOODS = ("bolts", "lamps", "ropes", "tiles", "gears")
LONG = ("lantern", "granite", "marmalade", "parallel", "tomorrow", "necessary", "raspberry", "millennium", "committee",
        "bookkeeper", "sleeplessness", "refrigerator", "possessions", "mississippi", "strawberries")
SHORT = ("stone", "river", "candle", "pepper", "letter", "bottle", "winter", "garden", "copper", "pillow", "needle", "engine")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def running_total(rng: random.Random, level: int):
    total = rng.randint(5, 20 * level)
    said = [f"Start with {total}."]
    for i in range(1 + 2 * level):
        do = "times" if i % 3 == 1 else rng.choice(("add", "take"))
        n = rng.randint(2, 4 + 3 * level) if do == "times" else rng.randint(3, 60 * level)
        total = total * n if do == "times" else total + n if do == "add" else total - n
        said.append({"times": f"Multiply by {n}.", "add": f"Add {n}.", "take": f"Subtract {n}."}[do])
    return " ".join(said) + " What number do you end with?", total


def letters(rng: random.Random, level: int):
    text = " ".join(rng.sample(SHORT if level == 1 else LONG, 1 if level < 3 else 3))
    repeated = sorted({c for c in text if c != " " and text.count(c) > 1}) or [text[0]]
    letter = rng.choice(repeated)
    return f'How many times does the letter "{letter}" appear in "{text}"?', text.count(letter)


def ranking(rng: random.Random, level: int):
    numbers = rng.sample(range(100, 1000), (6, 12, 20)[level - 1])
    k = rng.randint(2, len(numbers) // 2)
    which = {2: "2nd", 3: "3rd"}.get(k, f"{k}th")
    return f"Here are some numbers: {', '.join(map(str, numbers))}. Which is the {which} smallest?", sorted(numbers)[k - 1]


def heights(rng: random.Random, level: int):
    order = rng.sample(PEOPLE, (4, 6, 8)[level - 1])  # tallest first
    clues = [f"{a} is taller than {b}." if rng.random() < 0.5 else f"{b} is shorter than {a}."
             for a, b in itertools.pairwise(order)]
    rng.shuffle(clues)
    k = rng.randint(1, len(order) - 2)
    which = {1: "2nd", 2: "3rd"}.get(k, f"{k + 1}th")
    return f"{' '.join(clues)} Who is the {which} tallest? Answer with the name.", order[k]


def swaps(rng: random.Random, level: int):
    people = rng.sample(PEOPLE, 3 + level)
    has = dict(zip(people, rng.sample(COLORS, len(people))))
    said = [f"{p} has the {c} ball." for p, c in has.items()]
    for _ in range((3, 7, 12)[level - 1]):
        a, b = rng.sample(people, 2)
        has[a], has[b] = has[b], has[a]
        said.append(f"{a} and {b} swap balls.")
    who = rng.choice(people)
    return f"{' '.join(said)} What color ball does {who} have now?", has[who]


def trace(rng: random.Random, level: int):
    x, p, b, c = rng.randint(5, 30), rng.randint(2, 4), rng.randint(3, 9), rng.randint(2, 5)
    turns = (3, 6, 10)[level - 1]
    code = (f"x = {x}\nfor i in range({turns}):\n    if x % {p} == 0:\n        x = x // {p} + {b}\n"
            f"    else:\n        x = x + {c} * i + 1\nprint(x)")
    for i in range(turns):
        x = x // p + b if x % p == 0 else x + c * i + 1
    return f"What does this Python program print?\n```python\n{code}\n```", x


def table(rng: random.Random, level: int):
    rows = [(rng.choice(CITIES), rng.choice(GOODS), rng.randint(2, 40 * level)) for _ in range((5, 10, 18)[level - 1])]
    city, goods, _ = rng.choice(rows)
    text = "\n".join(["city | goods | crates", *(f"{c} | {g} | {n}" for c, g, n in rows)])
    if level < 3:
        return f"{text}\n\nHow many crates went to {city} in all?", sum(n for c, _, n in rows if c == city)
    return (f"{text}\n\nHow many crates went to {city} in all, not counting {goods}?",
            sum(n for c, g, n in rows if c == city and g != goods))


def dates(rng: random.Random, level: int):
    if level == 1:
        day, n = rng.randrange(7), rng.randint(8, 60)
        return f"Today is {DAYS[day]}. What day of the week will it be in {n} days?", DAYS[(day + n) % 7]
    start = dt.date(rng.randint(2001, 2023), rng.randint(1, 12), rng.randint(1, 28))
    n = rng.randint(20, 90) if level == 2 else rng.randint(120, 400)
    end = start + dt.timedelta(days=n)
    if level == 2:
        return f"How many days after {start.isoformat()} is {end.isoformat()}?", n
    return f"What date is {n} days after {start.isoformat()}? Answer as YYYY-MM-DD.", end.isoformat()


def extract(rng: random.Random, level: int):
    who, city, n = rng.choice(PEOPLE), rng.choice(CITIES), rng.randint(12, 90)
    goods = rng.sample(GOODS, 2 + (level > 1))
    want: dict = {"name": who, "city": city, "age": n}
    said = f"{who}, who turned {n} last week, runs a shop in {city}"
    ask = '"name", "city" and "age" (a number)'
    if level > 1:
        said += f" that sells {', '.join(goods[:-1])} and {goods[-1]}"
        want["sells"] = goods
        ask = '"name", "city", "age" (a number) and "sells" (a list, in the order given)'
    if level > 2:
        opened, closes = rng.randint(1970, 2015), rng.randint(5, 11)
        said += f". It opened in {opened} and shuts at {closes} in the evening"
        want["shop"] = {"opened": opened, "closes": f"{closes + 12}:00"}
        ask += ', and "shop": an object with "opened" (a number) and "closes" (24-hour time, like "20:00")'
    return f"{said}.\n\nGive this as JSON on one line, with exactly these keys: {ask}.", want


def rules(rng: random.Random, level: int):
    words = rng.sample(SHORT + LONG, 5 + level)
    out, steps = list(reversed(words)), ["put them in reverse order"]
    if level > 1:
        out = [w.upper() if i % 2 else w for i, w in enumerate(out)]
        steps.append("then write every second word (the 2nd, the 4th and so on) in capitals")
    if level > 2:
        out = [w for w in out if "a" not in w.lower()]
        steps.append('then leave out every word that contains the letter "a"')
    return (f"Take these words: {', '.join(words)}. First {', '.join(steps)}. "
            "Answer with the words separated by commas.", ", ".join(out) or "none")


KINDS = {"running total": running_total, "letters": letters, "ranking": ranking, "heights": heights, "swaps": swaps,
         "code": trace, "table": table, "dates": dates, "JSON": extract, "rules": rules}
CASED = ("rules",)


def questions(each: int, seed: int = SEED) -> list[dict]:
    """The same for the same seed; a longer exam holds all of a shorter one's."""
    out = []
    for n in range(each):
        for level in (1, 2, 3):
            for kind, make in KINDS.items():
                text, answer = make(random.Random(f"{seed}/{kind}/{level}/{n}"), level)
                out.append({"id": f"{kind}/{level}/{n + 1}", "kind": kind, "level": level, "answer": answer,
                            "prompt": f"{text}\n\nWork it out as briefly as you can, then end with a line that says "
                                      "ANSWER: and your answer, nothing after it."})
    return out


def given(text: str) -> str | None:
    """What follows the last ANSWER:, without the decoration models put around it."""
    found = re.findall(r"ANSWER\W{0,6}?:\s*(.+)", text, re.IGNORECASE)
    return found[-1].strip().strip("*`").strip() if found else None


def right(question: dict, text: str) -> bool:
    said, want = given(text), question["answer"]
    if said is None:
        return False
    if isinstance(want, dict):
        try:
            return json.loads(said[said.index("{"):said.rindex("}") + 1]) == want
        except ValueError:
            return False
    if isinstance(want, int):
        number = re.fullmatch(r"[^\d-]*(-?\d[\d,]*)(?:\.0+)?\D*", said.replace("\u2212", "-"))
        return bool(number) and int(number[1].replace(",", "")) == want
    plain = re.sub(r"\s*,\s*", ", ", said).strip(" .\"'")
    return plain == want if question["kind"] in CASED else plain.lower() == want.lower()


def plan(options: dict, context: int | None = None) -> int:
    return SIZES[options.get("size", "standard")] * 3 * len(KINDS)


async def run(bench: Bench, options: dict) -> dict:
    asked = questions(SIZES[options.get("size", "standard")])
    answers = []
    for i, q in enumerate(asked):
        bench.say(f"Question {i + 1} of {len(asked)}, {q['kind']}")
        reply = await bench.ask(q["prompt"], max_tokens=ROOM[bench.thinking], seed=1)
        answers.append({"id": q["id"], "right": right(q, reply.text), "said": (given(reply.text) or "")[:200],
                        "cut": reply.finish == "length", "tokens": reply.reply_tokens})
        bench.step()
    return {"seed": SEED, "answers": answers}


def headline(result: dict) -> dict:
    answers = result["answers"]
    return {"right": sum(a["right"] for a in answers), "asked": len(answers),
            "pct": round(100 * sum(a["right"] for a in answers) / len(answers), 1) if answers else None,
            "cut": sum(a["cut"] for a in answers)}
