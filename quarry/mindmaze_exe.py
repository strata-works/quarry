"""Decode the MindMaze castle out of ENCARTA.EXE (PE32).

The game (CMindmazeView/CMaze) stores its content in data-table arrays: char*
pointer arrays for banter + art, and a room/door table for the graph. This
module parses the PE, maps virtual addresses to file offsets, and walks those
tables — the same byte-level approach as the MINDMAZE.DB parser. Text is cp1252.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

_ENC = "cp1252"


@dataclass
class PeImage:
    data: bytes
    image_base: int
    sections: list[tuple[str, int, int, int, int]]  # (name, va, vsize, raw_ptr, raw_size)

    def va_to_off(self, va: int) -> int | None:
        rel = va - self.image_base
        for _name, va0, vsz, ptr, rsz in self.sections:
            if va0 <= rel < va0 + max(vsz, rsz):
                return ptr + (rel - va0)
        return None

    def off_to_va(self, off: int) -> int | None:
        for _name, va0, _vsz, ptr, rsz in self.sections:
            if ptr <= off < ptr + rsz:
                return self.image_base + va0 + (off - ptr)
        return None


def parse_pe(data: bytes) -> PeImage:
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\x00\x00":
        raise ValueError("not a PE image")
    coff = pe + 4
    nsec = struct.unpack_from("<H", data, coff + 2)[0]
    optsz = struct.unpack_from("<H", data, coff + 16)[0]
    opt = coff + 20
    image_base = struct.unpack_from("<I", data, opt + 28)[0]
    sect_start = opt + optsz
    sections: list[tuple[str, int, int, int, int]] = []
    for i in range(nsec):
        o = sect_start + i * 40
        name = data[o:o + 8].rstrip(b"\x00").decode("latin1")
        vsz, va, rsz, ptr = struct.unpack_from("<IIII", data, o + 8)
        sections.append((name, va, vsz, ptr, rsz))
    return PeImage(data=data, image_base=image_base, sections=sections)


def read_cstr(img: PeImage, va: int) -> str | None:
    off = img.va_to_off(va)
    if off is None or off >= len(img.data):
        return None
    end = img.data.find(b"\x00", off)
    if end < 0:
        end = off
    raw = img.data[off:end]
    if not raw or not (32 <= raw[0] < 127):
        return None
    return raw.decode(_ENC, errors="replace")


def walk_ptr_array(img: PeImage, start_off: int, *, limit: int = 4096) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    off = start_off
    n = len(img.data)
    for _ in range(limit):
        if off + 4 > n:
            break
        va = struct.unpack_from("<I", img.data, off)[0]
        s = read_cstr(img, va)
        if s is None:
            break
        out.append((off, s))
        off += 4
    return out


def extract_banter_blocks(img: PeImage, *,
                          window_start: int = 0x2E2000,
                          window_end: int = 0x2E2A00) -> list[str]:
    """Recover the ordered banter strings from the game's char* pointer arrays.

    Rather than hard-code one array start, scan the `.data` section for runs of
    consecutive dwords that each resolve to a real string, and keep the runs
    whose strings read as banter (long, sentence-like) rather than short art
    names. Anchored by recon to `.data` (file offsets ~0x2e2000-0x2e2a00).

    The scan is bounded to the documented MindMaze banter region of `.data`
    (window_start..window_end) to exclude unrelated Encarta-core pointer runs
    elsewhere in the section (e.g. encyclopedia category labels, printf
    date-format templates) that are not MindMaze banter.
    """
    data_sec = next((s for s in img.sections if s[0] == ".data"), None)
    if data_sec is None:
        return []
    _n, _va, _vsz, raw_ptr, raw_size = data_sec
    blocks: list[str] = []
    seen: set[int] = set()
    sec_end = raw_ptr + raw_size
    off = max(raw_ptr, window_start)
    end = min(sec_end, window_end)
    while off + 4 <= end:
        run = walk_ptr_array(img, off, limit=8192)
        if len(run) >= 4:
            for entry_off, s in run:
                # banter = a real sentence; skip short tokens and .DIB names
                if len(s) >= 20 and not s.upper().endswith(".DIB") and entry_off not in seen:
                    seen.add(entry_off)
                    blocks.append(s)
            off = run[-1][0] + 4
        else:
            off += 4
    return blocks
