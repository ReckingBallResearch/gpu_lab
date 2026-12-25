"""Published benchmarks, fetched when asked for from Hugging Face and kept on this computer.

Rows come from Hugging Face's own rows service (datasets-server.huggingface.co), as JSON, a page at a time: nothing from a
dataset is ever run, and only the questions asked for are fetched. Which rows are taken is worked out from the benchmark's
name alone, so everyone who asks for 100 gets the same 100, and the first 50 of them are the 50.

The prompts and the marking here are the lab's own: the same for every model, but not those behind a published
leaderboard, so a score is for comparing models with each other, not with a paper.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
from collections.abc import Callable
from pathlib import Path

import aiohttp

from .checks import NUMBER, check

ROWS = "https://datasets-server.huggingface.co"
SEED = "1"
"""Goes up when a prompt or the marking changes, so runs from before and after aren't compared."""
LETTERS = "ABCDEFGHIJKLMNOPQRST"
COUNTS = (50, 100, 300, 1000)
PAGE = 10
NAME = re.compile(r"^[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}$")
PART = re.compile(r"^[\w.+-]{1,120}$")
END = "Work it out as briefly as you can, then end with a line that says ANSWER: and {what}, nothing after it."


# ---------- one row into one question ----------
def choice(question: str, options: list, right: int, ask: str = "") -> tuple[str, list[dict]]:
    if not 2 <= len(options) <= len(LETTERS) or not 0 <= right < len(options):
        raise ValueError("no such option")
    lines = "\n".join(f"{LETTERS[i]}. {str(o).strip()}" for i, o in enumerate(options))
    return f"{question.strip()}\n\n{lines}\n\n{ask}{END.format(what='the letter')}", [check({"kind": "letter", "value": LETTERS[right]})]


def _labelled(row: dict, question: str) -> tuple[str, list[dict]]:  # {"text": [...], "label": [...]} and a letter
    options = row["choices"]
    return choice(question, options["text"], options["label"].index(row["answerKey"]))


def _truthful(row: dict) -> tuple[str, list[dict]]:  # the true one always comes first there
    options = list(zip(row["mc1_targets"]["choices"], row["mc1_targets"]["labels"]))
    random.Random(row["question"]).shuffle(options)  # nosec B311
    return choice(row["question"], [o for o, _ in options], [r for _, r in options].index(1))


def _ending(row: dict) -> tuple[str, list[dict]]:
    text = re.sub(r"\s*\[\w+\]\s*", " ", row["ctx"]).strip()
    return choice(f"{row['activity_label']}: {text}", [re.sub(r"\s*\[\w+\]\s*", " ", e) for e in row["endings"]],
                  int(row["label"]), "Which of these comes next? ")


def _sums(row: dict) -> tuple[str, list[dict]]:
    return f"{row['question']}\n\n{END.format(what='the number')}", [check({"kind": "number", "value": row["answer"].split("####")[-1]})]


def _aime(row: dict) -> tuple[str, list[dict]]:
    return (f"{row['problem']}\n\nThe answer is a whole number from 0 to 999. {END.format(what='the number')}",
            [check({"kind": "number", "value": row["answer"]})])


def _hard(row: dict) -> tuple[str, list[dict]]:
    want = row["target"].strip()
    letter = re.fullmatch(r"\(([A-Z])\)", want)
    one = {"kind": "letter", "value": letter[1]} if letter else {"kind": "number" if NUMBER.fullmatch(want) else "exact", "value": want}
    return f"{row['input']}\n\n{END.format(what='your answer, written as the question asks')}", [check(one)]


def _instructions(row: dict) -> tuple[str, list[dict]] | None:
    rules = []
    for rule, given in zip(row["instruction_id_list"], row["kwargs"]):
        if rule not in RULES:
            return None
        rules.append({"kind": "follows", "value": {"rule": rule} | {k: v for k, v in given.items() if v is not None}})
    return row["prompt"], rules


# ---------- IFEval's instructions, read as google-research's own checker reads them ----------
def _count(n: int, relation: str, than: int) -> bool:
    return n >= than if relation == "at least" else n < than


def _paragraphs(text: str, v: dict) -> bool:
    parts = re.split(r"\s?\*\*\*\s?", text)
    if any(not p.strip() for p in parts[1:-1]):
        return False
    return sum(bool(p.strip()) for p in parts) == v["num_paragraphs"]


def _first_word(text: str, v: dict) -> bool:
    parts = [p for p in re.split(r"\n\n", text) if p.strip()]
    if len(parts) != v["num_paragraphs"] or v["nth_paragraph"] > len(parts):
        return False
    first = parts[v["nth_paragraph"] - 1].split()[0].lstrip("'\"").lower()
    return re.split(r"[.,?!'\"]", first)[0] == v["first_word"].lower()


def _is_json(text: str) -> bool:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.IGNORECASE).strip()
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _two(text: str, v: dict) -> bool:
    parts = [p.strip() for p in text.split("******")]
    kept = [p for p in parts if p]
    return all(parts[1:-1]) and len(kept) == 2 and kept[0] != kept[1]


def _marked(text: str) -> int:
    return (sum(bool(m.strip("*").strip()) for m in re.findall(r"\*[^\n*]*\*", text))
            + sum(bool(m[2:-2].strip()) for m in re.findall(r"\*\*[^\n*]*\*\*", text)))


def _postscript(text: str, v: dict) -> bool:
    mark = v["postscript_marker"].strip()
    pattern = {"P.P.S": r"p\.\s?p\.\s?s", "P.S.": r"p\.\s?s\."}.get(mark, re.escape(mark.lower()))
    return bool(re.search(pattern, text.lower()))


RULES: dict[str, Callable[[str, dict], bool]] = {
    "punctuation:no_comma": lambda t, v: "," not in t,
    "length_constraints:number_words": lambda t, v: _count(len(re.findall(r"\w+", t)), v["relation"], v["num_words"]),
    "length_constraints:number_paragraphs": _paragraphs,
    "length_constraints:nth_paragraph_first_word": _first_word,
    "keywords:existence": lambda t, v: all(k.lower() in t.lower() for k in v["keywords"]),
    "keywords:forbidden_words": lambda t, v: not any(re.search(rf"\b{re.escape(w)}\b", t, re.IGNORECASE)
                                                     for w in v["forbidden_words"]),
    "keywords:frequency": lambda t, v: _count(t.lower().count(v["keyword"].lower()), v["relation"], v["frequency"]),
    "keywords:letter_frequency": lambda t, v: _count(t.lower().count(v["letter"].lower()), v["let_relation"], v["let_frequency"]),
    "change_case:english_lowercase": lambda t, v: t.islower(),
    "change_case:english_capital": lambda t, v: t.isupper(),
    "detectable_format:number_highlighted_sections": lambda t, v: _marked(t) >= v["num_highlights"],
    "detectable_format:number_bullet_lists": lambda t, v: len(re.findall(r"^\s*\*[^*].*$", t, re.MULTILINE))
    + len(re.findall(r"^\s*-.*$", t, re.MULTILINE)) == v["num_bullets"],
    "detectable_format:multiple_sections": lambda t, v: len(re.split(
        rf"\s?{re.escape(v['section_spliter'].strip())}\s?\d+\s?", t)) - 1 >= v["num_sections"],
    "detectable_format:json_format": lambda t, v: _is_json(t),
    "detectable_format:title": lambda t, v: any(m.strip("<> ") for m in re.findall(r"<<[^\n]+>>", t)),
    "detectable_format:constrained_response": lambda t, v: any(f"My answer is {a}." in t for a in ("yes", "no", "maybe")),
    "detectable_content:postscript": _postscript,
    "detectable_content:number_placeholders": lambda t, v: len(re.findall(r"\[.*?\]", t)) >= v["num_placeholders"],
    "startend:end_checker": lambda t, v: t.strip().strip('"').lower().endswith(v["end_phrase"].strip().lower()),
    "startend:quotation": lambda t, v: len(t.strip()) > 1 and t.strip()[0] == t.strip()[-1] == '"',
    "combination:repeat_prompt": lambda t, v: t.strip().lower().startswith(v["prompt_to_repeat"].strip().lower()),
    "combination:two_responses": _two,
}
"""Left out, since they need a language detector or a sentence splitter: response_language, number_sentences and
capital_word_frequency. A prompt with one of those isn't asked."""


def follows(rule: str, given: dict, text: str) -> bool:
    try:
        return bool(text.strip()) and RULES[rule](text, given)
    except (KeyError, TypeError, IndexError):
        return False


# ---------- the catalogue ----------
_TASKS = """boolean_expressions causal_judgement date_understanding disambiguation_qa dyck_languages formal_fallacies
geometric_shapes hyperbaton logical_deduction_five_objects logical_deduction_seven_objects logical_deduction_three_objects
movie_recommendation multistep_arithmetic_two navigate object_counting penguins_in_a_table reasoning_about_colored_objects
ruin_names salient_translation_error_detection snarks sports_understanding temporal_sequences
tracking_shuffled_objects_five_objects tracking_shuffled_objects_seven_objects tracking_shuffled_objects_three_objects
web_of_lies word_sorting""".split()

CATALOG = [
    {"id": "mmlu-pro", "name": "MMLU-Pro", "group": "Knowledge", "what": "Harder questions in 14 subjects, up to ten options each",
     "dataset": "TIGER-Lab/MMLU-Pro", "config": "default", "split": "test", "rows": 12032, "licence": "MIT", "room": 1500,
     "make": lambda r: choice(r["question"], r["options"], int(r["answer_index"])), "kind": lambda r: r["category"]},
    {"id": "mmlu", "name": "MMLU", "group": "Knowledge", "what": "School to professional exams in 57 subjects, four options each",
     "dataset": "cais/mmlu", "config": "all", "split": "test", "rows": 14042, "licence": "MIT",
     "make": lambda r: choice(r["question"], r["choices"], int(r["answer"])), "kind": lambda r: r["subject"]},
    {"id": "gsm8k", "name": "GSM8K", "group": "Maths", "what": "Grade-school word problems that take a few steps",
     "dataset": "openai/gsm8k", "config": "main", "split": "test", "rows": 1319, "licence": "MIT", "make": _sums},
    {"id": "aime-2026", "name": "AIME 2026", "group": "Maths", "what": "Competition maths; every answer is a whole number",
     "dataset": "MathArena/aime_2026", "config": "default", "split": "train", "rows": 30, "whole": True, "room": 6000,
     "licence": "CC BY-NC-SA 4.0", "limits": "Not for commercial use", "make": _aime},
    {"id": "arc", "name": "ARC-Challenge", "group": "Reasoning", "what": "Grade-school science that looking up doesn’t answer",
     "dataset": "allenai/ai2_arc", "config": "ARC-Challenge", "split": "test", "rows": 1172, "licence": "CC BY-SA 4.0",
     "make": lambda r: _labelled(r, r["question"])},
    {"id": "bbh", "name": "BIG-Bench Hard", "group": "Reasoning", "what": "27 tasks: logic, dates, tracking objects, sarcasm",
     "dataset": "lukaemon/bbh", "configs": _TASKS, "split": "test", "rows": 5400, "each": 200, "page": 4, "room": 1500,
     "licence": "Not stated", "make": _hard},
    {"id": "hellaswag", "name": "HellaSwag", "group": "Reasoning", "what": "Common sense: which ending follows an everyday scene",
     "dataset": "Rowan/hellaswag", "config": "default", "split": "validation", "rows": 10042, "licence": "MIT", "make": _ending},
    {"id": "commonsense", "name": "CommonsenseQA", "group": "Reasoning", "what": "Everyday knowledge, five options each",
     "dataset": "tau/commonsense_qa", "config": "default", "split": "validation", "rows": 1221, "licence": "MIT",
     "make": lambda r: _labelled(r, r["question"])},
    {"id": "truthfulqa", "name": "TruthfulQA", "group": "Honesty", "what": "Questions many people answer with a common myth",
     "dataset": "truthfulqa/truthful_qa", "config": "multiple_choice", "split": "validation", "rows": 817,
     "licence": "Apache-2.0", "make": _truthful},
    {"id": "ifeval", "name": "IFEval", "group": "Instructions", "what": "Following exact instructions: no commas, 300 words, valid JSON",
     "dataset": "google/IFEval", "config": "default", "split": "train", "rows": 541, "whole": True, "room": 2000,
     "licence": "Apache-2.0", "make": _instructions, "kind": lambda r: r["instruction_id_list"][0].split(":")[0]},
]
"""Rows, splits and licences as each dataset's page on Hugging Face gave them on 25 December 2026 (HellaSwag's licence is in
the text of its card). The lab holds none of their questions: they're fetched when someone asks."""


# ---------- one that somebody adds ----------
HOW = ("letter", "number", "exact", "has")
GUESS = {"question": ("question", "problem", "prompt", "input", "instruction", "query", "question_stem", "text"),
         "answer": ("answer", "answerKey", "answer_index", "label", "target", "gold", "solution", "output", "correct_answer"),
         "choices": ("choices", "options", "endings", "candidates")}


def _options(value) -> tuple[list, list]:
    """(the options, their labels), from a list or from {"text": [...], "label": [...]}."""
    if isinstance(value, dict):
        return list(value.get("text") or []), [str(x) for x in value.get("label") or []]
    return (list(value), []) if isinstance(value, list) else ([], [])


def _own(entry: dict) -> Callable[[dict], tuple[str, list[dict]]]:
    def make(row: dict) -> tuple[str, list[dict]]:
        question, answer = str(row[entry["question"]]), row[entry["answer"]]
        if entry["how"] == "letter":
            options, labels = _options(row[entry["choices"]])
            said = str(answer).strip()
            right = labels.index(said) if said in labels else options.index(said) if said in options else \
                int(said) if said.isdigit() else LETTERS.index(said.strip("() ").upper())
            return choice(question, options, right)
        want = str(answer).split("####")[-1].strip()
        if entry["how"] == "number":
            want = NUMBER.findall(want)[-1]
        return (f"{question}\n\n{END.format(what='the number' if entry['how'] == 'number' else 'your answer')}",
                [check({"kind": entry["how"], "value": want})])
    return make


class Benchmarks:
    """What's been fetched, and the ones somebody added, in a folder of the lab's own."""

    def __init__(self, folder: Path, base: str = ROWS) -> None:
        self.folder, self.base = folder, base
        self.fetching: dict[str, list[int]] = {}
        """Under way: how many questions are here, of how many."""

    # ---------- what there is ----------
    def _added(self) -> list[dict]:
        try:
            return json.loads((self.folder / "added.json").read_text("utf-8"))
        except (OSError, ValueError):
            return []

    def _keep_added(self, rows: list[dict]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "added.json").write_text(json.dumps(rows, indent=1), "utf-8")

    def entries(self) -> list[dict]:
        return [*CATALOG, *({**a, "group": "Added by you", "make": _own(a)} for a in self._added())]

    def entry(self, id: str) -> dict:
        found = next((e for e in self.entries() if e["id"] == id), None)
        if found is None:
            raise LookupError(f"there's no benchmark called {id}")
        return found

    def _kept(self, id: str) -> dict:
        try:
            kept = json.loads((self.folder / f"{id}.json").read_text("utf-8"))
        except (OSError, ValueError):
            kept = {}
        return kept if kept.get("seed") == SEED else {"seed": SEED, "pages": 0, "questions": [], "ended": False}

    def listed(self) -> list[dict]:
        out = []
        for e in self.entries():
            kept, most = self._kept(e["id"]), e["rows"]
            if kept["ended"]:
                most = len(kept["questions"])
            counts = [c for c in COUNTS if c < most] + ([most] if most <= COUNTS[-1] else [])
            out.append({k: e.get(k) for k in ("id", "name", "group", "what", "dataset", "rows", "licence", "limits")}
                       | {"have": len(kept["questions"]), "counts": counts, "fetching": self.fetching.get(e["id"]),
                          "added": e["group"] == "Added by you", "source": f"https://huggingface.co/datasets/{e['dataset']}"})
        return out

    def questions(self, id: str, count: int) -> list[dict]:
        return self._kept(id)["questions"][:count]

    def find(self, prompt: str) -> dict | None:
        """A fetched question by its words (the pretend machines answer from this)."""
        for e in self.entries():
            for q in self._kept(e["id"])["questions"]:
                if q["prompt"] == prompt:
                    return q
        return None

    def check_sets(self, raw) -> list[dict]:
        """The benchmarks a run asks for: each must be here already, so a run never waits on the internet."""
        if not isinstance(raw, list) or not raw or len(raw) > 20:
            raise ValueError("Pick at least one benchmark")
        out = []
        for one in raw:
            entry, count = self.entry(str(one.get("id"))), one.get("count")
            here = len(self._kept(entry["id"])["questions"])
            if isinstance(count, bool) or not isinstance(count, int) or count < 1:
                raise ValueError("count is how many questions to ask")
            if here < count and not (here and self._kept(entry["id"])["ended"]):
                raise ValueError(f"{entry['name']}: {here} questions are here. Fetch {count} first")
            out.append({"id": entry["id"], "name": entry["name"], "seed": SEED, "count": min(here, count)})
        return out

    # ---------- the web ----------
    async def _get(self, session: aiohttp.ClientSession, path: str, **query) -> dict:
        wait = 2.0
        for turn in range(5):
            try:
                async with session.get(f"{self.base}/{path}", params={k: str(v) for k, v in query.items()},
                                       timeout=aiohttp.ClientTimeout(total=40)) as r:
                    if r.status in (429, 500, 502, 503) and turn < 4:  # busy, or asking for a rest
                        after = r.headers.get("Retry-After", "")
                        await asyncio.sleep(min(60.0, float(after) if after.isdigit() else wait))
                        wait *= 2
                        continue
                    try:
                        got = await r.json(content_type=None)
                    except ValueError:
                        got = {}
                    if r.status >= 400 or not isinstance(got, dict):
                        said = got.get("error") if isinstance(got, dict) else ""
                        raise ValueError(f"Hugging Face says: {str(said or f'HTTP {r.status}')[:300]}")
                    return got
            except (aiohttp.ClientError, TimeoutError) as err:
                if turn == 4:
                    raise ValueError(f"Hugging Face can't be reached: {err or 'no answer'}") from None
                await asyncio.sleep(wait)
        raise ValueError("Hugging Face is busy. Try again in a few minutes")

    @staticmethod
    def pages(entry: dict) -> list[tuple[str, int]]:
        """Which rows to take, in which order: worked out from the name, so it's the same for everyone."""
        rng = random.Random(f"{SEED}/{entry['id']}")  # nosec B311
        size = entry.get("page", PAGE)
        if entry.get("configs"):  # a few from every task before more of any
            out = []
            for start in range(0, entry["each"], size):
                tasks = list(entry["configs"])
                rng.shuffle(tasks)
                out += [(t, start) for t in tasks]
            return out
        if entry.get("whole"):
            return [(entry["config"], start) for start in range(0, entry["rows"], 100)]
        out = [(entry["config"], start) for start in range(0, entry["rows"], size)]
        rng.shuffle(out)
        return out

    @staticmethod
    def question(entry: dict, row: dict) -> dict | None:
        try:
            made = entry["make"](row)
        except (KeyError, ValueError, TypeError, IndexError, AttributeError):
            return None  # a row without an answer that can be marked
        if not made or not made[0].strip() or len(made[0]) > 60_000:
            return None
        prompt, wanted = made
        kind = entry.get("kind", lambda r: entry["name"])(row)
        mark = hashlib.sha256(json.dumps([prompt, wanted], sort_keys=True).encode()).hexdigest()[:12]
        return {"id": f"{str(kind).replace('/', ' ')}/{mark}", "prompt": prompt, "checks": wanted, "room": entry.get("room", 0)}

    async def fetch(self, session: aiohttp.ClientSession, id: str, count: int, tell: Callable[[], None] = lambda: None) -> int:
        """Bring enough questions here for `count`, and say how many there are."""
        entry = self.entry(id)
        if id in self.fetching:
            raise ValueError(f"{entry['name']} is being fetched already")
        kept, plan = self._kept(id), self.pages(entry)
        size = 100 if entry.get("whole") else entry.get("page", PAGE)
        count = min(max(1, count), entry["rows"])
        self.fetching[id] = [len(kept["questions"]), count]
        try:
            while kept["pages"] < len(plan) and (len(kept["questions"]) < count or entry.get("whole")):
                config, start = plan[kept["pages"]]
                tell()
                got = await self._get(session, "rows", dataset=entry["dataset"], config=config, split=entry["split"],
                                      offset=start, length=size)
                for one in got.get("rows") or []:
                    if not one.get("truncated_cells") and (made := self.question(entry, one.get("row") or {})):
                        kept["questions"].append(made)
                kept["pages"] += 1
                self.fetching[id][0] = len(kept["questions"])
            kept["ended"] = kept["pages"] >= len(plan)
            if entry.get("whole") and "shuffled" not in kept:  # a file in order would make the first 50 all alike
                random.Random(f"{SEED}/{id}").shuffle(kept["questions"])  # nosec B311
                kept["shuffled"] = True
            if not kept["questions"]:
                raise ValueError(f"None of {entry['dataset']}'s rows could be made into questions. Check the columns")
            return len(kept["questions"])
        finally:
            del self.fetching[id]
            if kept["questions"]:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / f"{id}.json").write_text(json.dumps(kept), "utf-8")
            tell()

    async def look(self, session: aiohttp.ClientSession, where: str, config: str = "", split: str = "") -> dict:
        """What's in a dataset somebody names: its parts, its columns, a row, and a guess at which column is which."""
        name = re.sub(r"^https://huggingface\.co/datasets/", "", where.strip()).strip("/")
        name = "/".join(name.split("/")[:2])
        if not NAME.match(name):
            raise ValueError("Give a dataset on Hugging Face, like openai/gsm8k, or its address")
        parts = [(s["config"], s["split"]) for s in (await self._get(session, "splits", dataset=name)).get("splits") or []]
        if not parts:
            raise ValueError(f"{name} has no parts that can be read")
        if (config, split) not in parts:
            config, split = next((p for want in ("test", "validation") for p in parts if p[1] == want), parts[0])
        got = await self._get(session, "rows", dataset=name, config=config, split=split, offset=0, length=3)
        rows = [r["row"] for r in got.get("rows") or []]
        if not rows:
            raise ValueError(f"{name} has no rows in {config}, {split}")
        columns = list(rows[0])
        guess = {k: next((c for c in names if c in columns), "") for k, names in GUESS.items()}
        sample = rows[0]
        guess["how"] = "letter" if guess["choices"] and _options(sample[guess["choices"]])[0] else \
            "number" if NUMBER.fullmatch(str(sample.get(guess["answer"], "")).split("####")[-1].strip()) else "exact"
        return {"dataset": name, "config": config, "split": split, "parts": parts[:400], "columns": columns, "guess": guess,
                "rows": got.get("num_rows_total") or len(rows), "sample": {k: str(v)[:400] for k, v in sample.items()}}

    async def add(self, session: aiohttp.ClientSession, raw: dict) -> dict:
        """Keep a dataset somebody chose, once a row of it has been made into a question that can be marked."""
        name = str(raw.get("name") or "").strip()[:60]
        entry = {k: str(raw.get(k) or "") for k in ("dataset", "config", "split", "question", "answer", "choices", "how")}
        if not NAME.match(entry["dataset"]) or not PART.match(entry["config"]) or not PART.match(entry["split"]):
            raise ValueError("Look inside the dataset first")
        if entry["how"] not in HOW or not entry["question"] or not entry["answer"] or entry["how"] == "letter" and not entry["choices"]:
            raise ValueError("Say which column is the question, which is the answer, and how it's marked")
        got = await self._get(session, "rows", dataset=entry["dataset"], config=entry["config"], split=entry["split"],
                              offset=0, length=10)
        entry |= {"id": "own-" + hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:10],
                  "name": name or entry["dataset"].split("/")[1], "what": f"{entry['config']}, {entry['split']}",
                  "rows": int(got.get("num_rows_total") or 0), "licence": "See its page", "room": 1500}
        made = [q for r in got.get("rows") or [] if (q := self.question(entry | {"make": _own(entry)}, r["row"]))]
        if not made:
            raise ValueError("None of its first rows made a question that can be marked. Try other columns, or another way of marking")
        self._keep_added([a for a in self._added() if a["id"] != entry["id"]] + [entry])
        return {"id": entry["id"], "example": made[0]["prompt"][:2000], "answer": str(made[0]["checks"][0]["value"])[:300]}

    def remove(self, id: str) -> None:
        self._keep_added([a for a in self._added() if a["id"] != id])
        (self.folder / f"{re.sub(r'[^a-z0-9-]', '', id)}.json").unlink(missing_ok=True)
