"""The practice shop: an MCP server that comes with the lab, so models can be tried with tools before you connect any of your
own. It's a made-up bike shop. Everything it knows is in data/shop.json, and a hold it places is forgotten when it stops.

`python -m gpulab.practice` speaks MCP over its standard streams, the newer way (28 July 2026) and the older one.
"""

from __future__ import annotations

import json
import sys
from importlib.resources import files

from . import __version__

VERSIONS = ("2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
INFO = {"name": "gpulab-practice", "title": "Practice shop", "version": __version__}


def _tool(name: str, what: str, reads: bool = True, /, **fields) -> dict:
    kinds = {k: {"type": t, "description": d} for k, (t, d, _) in fields.items()}
    return {"name": name, "description": what, "annotations": {"readOnlyHint": reads, "destructiveHint": False, "openWorldHint": False},
            "inputSchema": {"type": "object", "properties": kinds, "required": [k for k, (_, _, need) in fields.items() if need],
                            "additionalProperties": False}}


TOOLS = [
    _tool("find_products", "Products whose name or kind has these words, with their numbers and prices. Leave it empty for all.",
          words=("string", "Words to look for, such as helmet", False)),
    _tool("check_stock", "How many of a product are on the shelf, by color.", product=("integer", "The product's number", True)),
    _tool("list_orders", "Orders, as numbers and dates only. Ask for one with get_order to see what's in it.",
          month=("string", "Only this month, such as 2026-11", False), customer=("integer", "Only this customer's number", False)),
    _tool("get_order", "Everything about one order: its lines, whether it's paid and sent, and its note.",
          order=("integer", "The order's number", True)),
    _tool("find_customer", "Customers whose name has these words, with their numbers.", name=("string", "Part of their name", True)),
    _tool("hold_product", "Put some of a product aside for an order. This changes the stock.", False,
          order=("integer", "The order's number", True), product=("integer", "The product's number", True),
          color=("string", "Which color", True), count=("integer", "How many", True)),
]


class Shop:
    def __init__(self) -> None:
        raw = json.loads(files("gpulab").joinpath("data/shop.json").read_text("utf-8"))
        self.products = {p["product"]: p for p in raw["products"]}
        self.orders = {o["order"]: o for o in raw["orders"]}
        self.customers = {c["customer"]: c for c in raw["customers"]}

    def do(self, name: str, given: dict):
        """What a tool answers, or LookupError saying why it can't."""
        def one(kept: dict, field: str, what: str) -> dict:
            if given.get(field) not in kept:
                raise LookupError(f"There's no {what} {given.get(field)}")
            return kept[given[field]]
        if name == "find_products":
            words = str(given.get("words") or "").casefold().split()
            found = [{k: p[k] for k in ("product", "name", "kind", "price")} for p in self.products.values()
                     if any(w.rstrip("s") in f"{p['name']} {p['kind']}".casefold() for w in words) or not words]
            return found or "Nothing by that name."
        if name == "check_stock":
            p = one(self.products, "product", "product")
            return {"product": p["product"], "name": p["name"], "on_the_shelf": p["stock"]}
        if name == "list_orders":
            found = [{"order": o["order"], "date": o["date"]} for o in self.orders.values()
                     if o["date"].startswith(str(given.get("month") or "")) and given.get("customer") in (None, o["customer"])]
            return found or "No orders."
        if name == "get_order":
            o = one(self.orders, "order", "order")
            return o | {"customer": self.customers[o["customer"]]["name"]}
        if name == "find_customer":
            words = str(given.get("name") or "").casefold()
            return [c for c in self.customers.values() if words and words in c["name"].casefold()] or "Nobody by that name."
        if name == "hold_product":
            p, count, color = one(self.products, "product", "product"), given.get("count"), str(given.get("color") or "").casefold()
            one(self.orders, "order", "order")
            if color not in p["stock"]:
                raise LookupError(f"It doesn't come in {color or 'no color'}: {', '.join(p['stock'])}")
            if not isinstance(count, int) or not 0 < count <= p["stock"][color]:
                raise LookupError(f"There are {p['stock'][color]} {color} on the shelf, so {count} can't be held")
            p["stock"][color] -= count
            return f"{count} {color} {p['name']} held for order {given['order']}. {p['stock'][color]} left."
        raise KeyError(name)


def answer(shop: Shop, message: dict) -> dict | None:
    """The reply to one message, or None for a notification."""
    method, params, id = message.get("method"), message.get("params") or {}, message.get("id")
    if id is None:
        return None
    meta = params.get("_meta") or {}
    asked = meta.get("io.modelcontextprotocol/protocolVersion")

    def reply(result: dict) -> dict:
        extra = {"resultType": "complete", "_meta": {"io.modelcontextprotocol/serverInfo": INFO}} if asked else {}
        return {"jsonrpc": "2.0", "id": id, "result": {**result, **extra}}

    def refuse(code: int, text: str, data: dict | None = None) -> dict:
        return {"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": text, **({"data": data} if data else {})}}
    if asked and asked != VERSIONS[0]:
        return refuse(-32022, "Unsupported protocol version", {"supported": list(VERSIONS), "requested": asked})
    if method == "server/discover":
        return reply({"supportedVersions": list(VERSIONS), "capabilities": {"tools": {}}, "ttlMs": 3_600_000, "cacheScope": "public"})
    if method == "initialize":
        wants = params.get("protocolVersion")
        return reply({"protocolVersion": wants if wants in VERSIONS[1:] else VERSIONS[1], "capabilities": {"tools": {}}, "serverInfo": INFO})
    if method == "ping":
        return reply({})
    if method == "tools/list":
        return reply({"tools": TOOLS, **({"ttlMs": 3_600_000, "cacheScope": "public"} if asked else {})})
    if method == "tools/call":
        try:
            got, failed = shop.do(str(params.get("name")), params.get("arguments") or {}), False
        except LookupError as err:
            if isinstance(err, KeyError):
                return refuse(-32602, f"Unknown tool: {params.get('name')}")
            got, failed = str(err), True
        return reply({"content": [{"type": "text", "text": got if isinstance(got, str) else json.dumps(got)}], "isError": failed})
    return refuse(-32601, "Method not found")


def main() -> None:
    shop = Shop()
    for line in sys.stdin.buffer:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = answer(shop, message) if isinstance(message, dict) else None
        if reply:
            sys.stdout.buffer.write(json.dumps(reply).encode() + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
