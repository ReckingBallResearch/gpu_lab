import struct

import pytest

from gpulab import fit
from gpulab.packs import ENTRY, HEADER, HEADER_BYTES, MAGIC, PART, PackError, hugging_face, parse_header, scan


def header(sections: dict[str, int], version=2, part=0, extra=(), size=10_000) -> bytes:
    head = HEADER.pack(MAGIC, version, len(sections), size, part, len(extra), b"", b"id")
    head += b"".join(ENTRY.pack(n.encode(), 0, b, b"", 0, b"") for n, b in sections.items())
    head += b"".join(PART.pack(b, b"id") for b in extra)
    return head.ljust(HEADER_BYTES, b"\0")


def test_a_pack_s_sections_are_read_from_its_header():
    pack = parse_header(header({"experts": 7 << 30, "dense": 1 << 30}), "a.basalt")
    assert pack.sections == {"experts": 7 << 30, "dense": 1 << 30} and pack.bytes == 10_000 and pack.parts == 1


def test_a_pack_in_parts_counts_them_all():
    pack = parse_header(header({"experts": 1}, version=3, extra=(500, 700)), "a-01.basalt")
    assert pack.bytes == 11_200 and pack.parts == 3


@pytest.mark.parametrize("head, why", [
    (b"GGUF" + bytes(HEADER_BYTES), "isn't a .basalt"), (b"", "isn't a .basalt"),
    (header({}, version=9), "version 9"), (header({}, version=3, part=1), "later part"),
    (HEADER.pack(MAGIC, 2, 4_000_000, 1, 0, 0, b"", b""), "damaged")])
def test_a_file_that_can_t_be_read_says_why(head, why):
    with pytest.raises(PackError, match=why):
        parse_header(head, "x.basalt")


def test_a_folder_is_scanned_without_later_parts_or_other_files(tmp_path):
    (tmp_path / "m-01.basalt").write_bytes(header({"experts": 5}, version=3, extra=(9,)))
    (tmp_path / "m-02.basalt").write_bytes(b"later")
    (tmp_path / "w.gguf").write_bytes(b"x" * 100)
    (tmp_path / "bad.basalt").write_bytes(b"nope")
    (tmp_path / "notes.txt").write_text("hello")
    found, problems = scan(tmp_path)
    assert [(p.file, p.bytes) for p in found] == [("m-01.basalt", 10_009), ("w.gguf", 100)] and len(problems) == 1


@pytest.mark.parametrize("where, want", [
    ("owner/name", ("owner/name", "")), ("https://huggingface.co/o/n", ("o/n", "")),
    ("https://huggingface.co/o/n/blob/main/a.basalt", ("o/n", "a.basalt")),
    ("https://huggingface.co/o/n/resolve/main/sub/a%20b.gguf", ("o/n", "sub/a b.gguf"))])
def test_hugging_face_addresses(where, want):
    assert hugging_face(where) == want


@pytest.mark.parametrize("where", ["http://huggingface.co/o/n", "https://evil.example/o/n", "https://huggingface.co@evil.example/o/n",
                                   "file:///etc/passwd", "o", "https://huggingface.co/datasets/o/n", ""])
def test_nothing_but_hugging_face_is_fetched(where):
    with pytest.raises(PackError):
        hugging_face(where)


def test_the_header_layout_is_basalt_s():
    assert (HEADER.size, ENTRY.size, PART.size) == (64, 128, 40) and struct.calcsize("<8sIIQBB6s32s") == 64


# ---------- what fits ----------
def laid(file, card, context=32768, kv="int8"):
    return fit.fit(fit.split(file, {}, 0), card, context, kv)


def test_every_part_of_a_pack_is_somewhere():
    for pack in fit.catalog()["packs"]:
        for card in (6, 8, 12, 16, 24, 48):
            f = laid(pack["file"], card)
            assert f["cut"] + f["spill"] == pytest.approx(pack["cut_bytes"] / fit.GIB, abs=0.02)
            if f["verdict"] != "no":
                assert f["fixed"] + f["context"] + f["cut"] + f["free"] == pytest.approx(card, abs=0.05)


def test_experts_spill_into_ram_and_dense_weights_don_t_run():
    assert laid("Qwen4-35B-A3B-STQ-4.000bpw-24GB.basalt", 24)["verdict"] == "fits"
    assert laid("Qwen4-35B-A3B-STQ-4.000bpw-24GB.basalt", 12)["verdict"] == "spills"
    assert laid("Muse-Glimmer-1.5-30B-STQ-3.50bpw-Attn4.00.basalt", 12)["verdict"] == "no"
    assert laid("Qwen4-35B-A3B-STQ-2.000bpw-6GB-8GB.basalt", 4)["verdict"] == "no"


def test_a_longer_context_takes_room_from_the_model():
    short, long = (laid("Qwen4-35B-A3B-STQ-3.000bpw-16GB.basalt", 16, c) for c in (8192, 262144))
    assert long["context"] > short["context"] and long["spill"] > short["spill"]


def test_an_unknown_pack_is_only_roughly_placed():
    parts = fit.split("New-Model.basalt", {"experts": 10 << 30, "dense": 2 << 30, "vision/mmproj": 9 << 30}, 21 << 30)
    assert parts["sure"] == "rough" and parts["fixed"] == 3.0 and parts["cut"] == 10.0
    assert fit.longest(parts, 24, "int8") is None


def test_the_longest_context_fits_and_a_bit_more_doesn_t():
    parts = fit.split("Qwen4-35B-A3B-STQ-3.000bpw-16GB.basalt", {}, 0)
    most = fit.longest(parts, 17, "int8")
    assert fit.fit(parts, 17, most, "int8")["verdict"] == "fits"
    assert fit.fit(parts, 17, most + 4096, "int8")["verdict"] == "spills"
