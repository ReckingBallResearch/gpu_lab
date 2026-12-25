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
    out = []

    def ok(results: dict, test: str) -> dict | None:
        return results.get(test) if "problem" not in results.get(test, {}) else None

    for run in others:
        a, b = reference["results"], run["results"]
        fast, was = (((r["headlines"].get("speed") or {}).get("write")) for r in (run, reference))
        out.append({"id": run["id"], "exam": exam(ok(a, "exam"), ok(b, "exam"), bar),
                    "drift": drift(ok(a, "drift"), ok(b, "drift")),
                    "faster": round(fast / was, 2) if fast and was else None})
    return out
