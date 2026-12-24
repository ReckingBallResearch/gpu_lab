"""Model files, read without loading them.

A `.basalt` pack starts with a 64 KiB header that names every section and its size, so 64 KiB is enough to say what a
25 GB file holds: from a folder, or from Hugging Face before downloading it. The layout is Basalt's
(github.com/jesdga95/basalt, docs/model-file.md and tools/model_file.py). A `.gguf` file is only weighed.
"""

from __future__ import annotations

import re
import struct
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

import aiohttp

MAGIC = b"BASALTMF"
VERSIONS = (2, 3)
HEADER = struct.Struct("<8sIIQBB6s32s")  # magic, version, sections, file bytes, part, extra parts, -, pack id
ENTRY = struct.Struct("<64sQQ32sB15s")  # name, offset, bytes, sha256, part, -
PART = struct.Struct("<Q32s")  # part 1 only, after the section table: a later part's bytes and pack id
HEADER_BYTES = 64 << 10
LATER_PART = re.compile(r"-(?!01)\d{2}\.basalt$")
HF = "https://huggingface.co"
REPO = re.compile(r"^[\w.-]+/[\w.-]+$")


class PackError(ValueError):
    """The file can't be read as a model; the message says why in plain words."""


@dataclass
class Pack:
    file: str
    bytes: int
    kind: str = "basalt"
    version: int = 0
    parts: int = 1
    sections: dict[str, int] = field(default_factory=dict)
    source: str = ""

    def public(self) -> dict:
        return {"file": self.file, "bytes": self.bytes, "kind": self.kind, "version": self.version,
                "parts": self.parts, "sections": self.sections, "source": self.source}


def parse_header(head: bytes, file: str, source: str = "") -> Pack:
    if len(head) < HEADER.size or head[:8] != MAGIC:
        raise PackError(f"{file} isn't a .basalt file")
    _, version, count, size, part, extra, _, _ = HEADER.unpack_from(head)
    if version not in VERSIONS:
        raise PackError(f"{file} is .basalt version {version}; this reads versions 2 and 3")
    if part:
        raise PackError(f"{file} is a later part of a pack: open the one ending in -01.basalt")
    if HEADER.size + count * ENTRY.size + extra * PART.size > min(len(head), HEADER_BYTES):
        raise PackError(f"{file} is cut short or damaged: its list of sections doesn't fit its header")
    sections: dict[str, int] = {}
    for i in range(count):
        name, _, length, _, _, _ = ENTRY.unpack_from(head, HEADER.size + i * ENTRY.size)
        sections[name.rstrip(b"\0").decode("utf-8", "replace")] = length
    for i in range(extra):
        size += PART.unpack_from(head, HEADER.size + count * ENTRY.size + i * PART.size)[0]
    return Pack(file, size, "basalt", version, 1 + extra, sections, source)


def read_file(path: Path) -> Pack:
    if path.suffix == ".gguf":
        return Pack(path.name, path.stat().st_size, "gguf", source=str(path.parent))
    with path.open("rb") as f:
        return parse_header(f.read(HEADER_BYTES), path.name, str(path.parent))


def scan(folder: str | Path) -> tuple[list[Pack], list[str]]:
    """The packs in a folder, and what couldn't be read (with the reason)."""
    found, problems = [], []
    root = Path(folder).expanduser()
    if not root.is_dir():
        return [], [f"{root} isn't a folder"]
    for path in sorted(root.iterdir()):
        if path.name.startswith(".") or path.suffix not in (".basalt", ".gguf") or LATER_PART.search(path.name):
            continue
        try:
            found.append(read_file(path))
        except (OSError, PackError) as err:
            problems.append(str(err))
    return found, problems


def hugging_face(where: str) -> tuple[str, str]:
    """(repo, file or "") from `owner/repo` or a huggingface.co address. Nothing else is ever fetched."""
    where = where.strip()
    if REPO.match(where):
        return where, ""
    url = urllib.parse.urlsplit(where)
    if url.scheme != "https" or url.netloc not in ("huggingface.co", "www.huggingface.co"):
        raise PackError("give a Hugging Face repository (owner/name) or its https://huggingface.co address")
    parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
    if len(parts) < 2 or parts[0] in ("datasets", "spaces") or not REPO.match("/".join(parts[:2])):
        raise PackError("that address isn't a model repository")
    file = "/".join(parts[4:]) if len(parts) > 4 and parts[2] in ("blob", "resolve") else ""
    return "/".join(parts[:2]), file


async def _get(session: aiohttp.ClientSession, url: str, **kwargs) -> aiohttp.ClientResponse:
    response = await session.get(url, timeout=aiohttp.ClientTimeout(total=60), **kwargs)
    if response.status == 429:
        response.release()
        raise PackError("Hugging Face is limiting requests from this address. Try again in five minutes")
    if response.status in (401, 403, 404):
        response.release()
        raise PackError("Hugging Face has no such public repository or file")
    if response.status >= 400:
        response.release()
        raise PackError(f"Hugging Face answered HTTP {response.status}")
    return response


async def from_hugging_face(session: aiohttp.ClientSession, where: str) -> tuple[list[Pack], list[str]]:
    """Every pack in a repository, read from the first 64 KiB of each file."""
    repo, only = hugging_face(where)
    async with await _get(session, f"{HF}/api/models/{repo}/tree/main", params={"recursive": "true"}) as response:
        files = {f["path"]: f.get("size", 0) for f in await response.json() if f.get("type") == "file"}
    names = [n for n in files if n.endswith((".basalt", ".gguf")) and not LATER_PART.search(n)
             and (not only or n == only)]
    if not names:
        raise PackError(f"{repo} holds no .basalt or .gguf file" + (f" called {only}" if only else ""))
    found, problems = [], []
    for name in names:
        source = f"{HF}/{repo}"
        if name.endswith(".gguf"):
            found.append(Pack(name, files[name], "gguf", source=source))
            continue
        url = f"{HF}/{repo}/resolve/main/{urllib.parse.quote(name)}"
        try:
            async with await _get(session, url, headers={"Range": f"bytes=0-{HEADER_BYTES - 1}"}) as response:
                head = b""
                async for chunk in response.content.iter_chunked(HEADER_BYTES):
                    head += chunk
                    if len(head) >= HEADER_BYTES:  # a server that ignored the range isn't read further
                        break
            found.append(parse_header(head[:HEADER_BYTES], name, source))
        except PackError as err:
            problems.append(f"{name}: {err}")
    return found, problems
