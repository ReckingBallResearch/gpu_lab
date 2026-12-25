"""Two runs side by side, and whether the difference is more than luck.

Every model gets the same exam, so runs are compared question by question: only the ones where they differ say anything.
If the two are equally good, each of those is a coin toss, and the chance of a split at least this lopsided is worked out
exactly (McNemar's test, two-sided). Under 1 in 20, the difference is called; otherwise it's too close, and the honest
answer is a longer exam. Comparing one reference with several builds makes a lucky call likelier, so the bar is divided by
how many are compared (Bonferroni).
"""

from __future__ import annotations

import math
import statistics

LINE = 0.05


def chance(a: int, b: int) -> float:
    """How often `a + b` fair coin tosses split at least as unevenly as a to b."""
    n = a + b
    if not n:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(a, b) + 1)) / 2**n
    return min(1.0, 2 * tail)


def exam(reference: dict, other: dict, bar: float = LINE) -> dict | None:
    if not reference or not other or reference.get("seed") != other.get("seed"):
        return None
    mine = {a["id"]: a["right"] for a in reference["answers"]}
    pairs = [(mine[a["id"]], a["right"]) for a in other["answers"] if a["id"] in mine]
    if not pairs:
        return None
    lost, won = sum(r and not o for r, o in pairs), sum(o and not r for r, o in pairs)
    p = chance(lost, won)
    kinds: dict[str, list[int]] = {}
    for a in other["answers"]:
        if a["id"] in mine:
            row = kinds.setdefault(a["id"].split("/")[0], [0, 0, 0])
            row[0] += mine[a["id"]]
            row[1] += a["right"]
            row[2] += 1
    return {"shared": len(pairs), "reference": sum(r for r, _ in pairs), "right": sum(o for _, o in pairs),
            "lost": lost, "won": won, "chance": round(p, 4),
            "verdict": "close" if p >= bar else "worse" if lost > won else "better", "kinds": kinds}


def drift(reference: dict, other: dict) -> dict | None:
    """How far into each answer the two stay word for word the same."""
    if not reference or not other or reference.get("unit") != other.get("unit"):
        return None
    same, shares, whole = [], [], 0
    for a, b in zip(reference["answers"], other["answers"]):
        n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        longest = max(len(a), len(b))
        whole += a == b
        same.append(n)
        shares.append(n / longest if longest else 1.0)
    if not same:
        return None
    return {"until": statistics.median(same), "share": round(100 * statistics.mean(shares), 1), "whole": whole,
            "answers": len(same), "unit": reference["unit"]}


def against(reference: dict, others: list[dict]) -> list[dict]:
    """Each other run measured from the reference."""
    bar = LINE / max(1, len(others))

    def sets(run: dict) -> dict:
        return run["results"].get("benchmarks", {}).get("sets", {})
    out = []

    def ok(results: dict, test: str) -> dict | None:
        return results.get(test) if "problem" not in results.get(test, {}) else None

    for run in others:
        a, b = reference["results"], run["results"]
        fast, was = (((r["headlines"].get("speed") or {}).get("write")) for r in (run, reference))
        both = [id for id in sets(reference) if id in sets(run)]  # each more is one more chance of a lucky call
        out.append({"id": run["id"], "benchmarks": {
            id: found | {"name": sets(run)[id]["name"]} for id in both
            if (found := exam(sets(reference)[id], sets(run)[id], bar / len(both)))}, "exam": exam(ok(a, "exam"), ok(b, "exam"), bar),
                    "drift": drift(ok(a, "drift"), ok(b, "drift")),
                    "faster": round(fast / was, 2) if fast and was else None})
    return out


def kinds_of_answer(runs: list[dict]) -> list[dict]:
    """What there is to read in these runs: the exam, each benchmark, a prompt of the owner's own."""
    out = []
    if any("answers" in r["results"].get("exam", {}) for r in runs):
        out.append({"id": "exam", "name": "Exam"})
    seen: dict[str, str] = {}
    for r in runs:
        seen |= {id: s["name"] for id, s in r["results"].get("benchmarks", {}).get("sets", {}).items()}
    return out + [{"id": id, "name": name} for id, name in seen.items()]


def answers(runs: list[dict], of: str, asked: dict[str, dict]) -> list[dict]:
    """One test's questions with what each run said, the ones they disagree on first. `asked` is each question by its id."""
    held = []
    for r in runs:
        kept = r["results"].get("exam", {}) if of == "exam" else r["results"].get("benchmarks", {}).get("sets", {}).get(of, {})
        held.append({a["id"]: a for a in kept.get("answers", [])})
    rows = []
    for id in dict.fromkeys(i for h in held for i in h):
        given = [h.get(id) for h in held]
        marks = {a["right"] for a in given if a}
        q = asked.get(id)
        rows.append({"id": id, "kind": id.split("/")[0], "prompt": q["prompt"] if q else "", "want": q["want"] if q else "",
                     "differ": len(marks) > 1, "right": marks == {True},
                     "answers": [a and {"right": a["right"], "said": a.get("said") or "", "text": a.get("text") or "",
                                        "cut": bool(a.get("cut"))} for a in given]})
    return sorted(rows, key=lambda r: (not r["differ"], r["right"]))
