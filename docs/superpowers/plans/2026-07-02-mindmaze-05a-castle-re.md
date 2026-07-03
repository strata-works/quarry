# MindMaze Phase 5a — Reverse-Engineer the Castle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **NOTE on Task 5 (the connectivity crack):** it is genuine reverse-engineering *discovery*, not transcription — the room/door byte format is unknown until cracked. Its parser code is written *during* the task once the format is confirmed from the leads given. Dispatch it to the most capable model (or crack it at the controller level), not a mechanical implementer. Every other task is deterministic decode with complete code.

**Goal:** Decode the authentic MindMaze castle (characters, banter, art mappings, and the room/door graph) out of `ENCARTA.EXE` into `encarta.sqlite` (`mm_room`/`mm_character`/`mm_door`), so Phase 5b can build the full castle from real data.

**Architecture:** A new `quarry/mindmaze_exe.py` parses the PE32 binary and walks its data-table arrays (the same byte-level technique that cracked `MINDMAZE.DB`): a PE section/VA mapper, a `char*`-array walker for banter + art, and a room/door-table decoder. `ContentStore` gains three tables; an ingest pass runs as a build step. No disassembly — data-table decoding only.

**Tech Stack:** Python stdlib (`struct`, `sqlite3`), `unittest`. Repo: `/Users/nexus/projects/experiments/strata/quarry`.

## Global Constraints

- Read-only on the binary at `~/Downloads/encarta/EE/ENCARTA/ENCARTA.EXE` (PE32 x86, image base `0x400000`, sections `.text`/`.rdata`/`.data`/`.rsrc`).
- Deterministic, byte-checkable decode; text decoded as **cp1252** (raw MS binary, like `MINDMAZE.DB`). Python stdlib only; no new deps.
- Tests use `unittest` with `:memory:` `ContentStore` + inline byte fixtures — match `tests/test_mindmaze*.py`.
- Idempotent writes: re-ingest replaces rows (`INSERT OR REPLACE` + `DELETE … WHERE …` then insert), mirroring `add_article`/`add_mindmaze_question`.
- Output schema: `mm_character(id, sprite_set, greeting, banter_json)`, `mm_room(id, area, backdrop_id, character_id, is_goal)`, `mm_door(room_id, direction, target_room_id)`.
- Reconstructed content is flagged in-repo; only the door graph may be authored, and only under the Task-5 fallback.
- Run tests from repo root: `source ../akc/.venv/bin/activate && python -m unittest -v`.

### Recon anchors (hand-verified — use these; do not re-derive from scratch)

- PE header: `u32 @ 0x3c` → PE offset; COFF `nsec @ +2`, `optsz @ +16`; optional header at `+20`; **image base at opthdr+28**; section table after the optional header (40 bytes each: name[8], vsz, va, rsz, ptr at +8).
- **Banter arrays**: contiguous `char*` (LE VA) arrays across file offsets ~`0x2e2010`–`0x2e2600`+ pointing to banter strings (guards, servant, sorceress, parrot/Polly, merchant, alchemist, king, queen, lady, duke, + win/rank lines). Distinctive test string **"Halt! Who goes there"** at file off `0x26cf30` (VA `0x66cf30`); a pointer to it sits at file off `0x2e2778`.
- **DIB arrays**: parallel `char*` arrays (e.g. `END1-6.DIB` around off `0x2e2984`+). The EXE references ~84 DIBs incl. `QUEEN.DIB`, `AWARD.DIB`.
- **Door-graph candidate**: a packed **u16-pair table** at file off `0x2e2384`–`0x2e23cc` — pairs of small indices (6–24) bracketed by `0xffff` sentinels. Score/rank tiers (10000/50000/100000…×3) sit at `0x2e23dc`–`0x2e2590`.

---

### Task 1: PE parser

**Files:**
- Create: `quarry/mindmaze_exe.py`
- Test: `tests/test_mindmaze_exe.py`

**Interfaces:**
- Produces:
  - `@dataclass PeImage(data: bytes, image_base: int, sections: list[tuple[str,int,int,int,int]])` where each section tuple is `(name, va, vsize, raw_ptr, raw_size)`.
  - `parse_pe(data: bytes) -> PeImage`
  - `PeImage.va_to_off(va: int) -> int | None` and `PeImage.off_to_va(off: int) -> int | None`

- [ ] **Step 1: Write the failing test**

`tests/test_mindmaze_exe.py`:

```python
import struct
import unittest

from quarry.mindmaze_exe import parse_pe


def _synthetic_pe():
    # Minimal PE: DOS stub with e_lfanew, "PE\0\0", COFF (1 section),
    # a 4-byte optional header carrying only image_base, then one section.
    image_base = 0x400000
    opt = b'\x00' * 28 + struct.pack('<I', image_base)  # image_base at opt+28 (real PE32 layout)
    coff = struct.pack('<HHIIIHH', 0x14c, 1, 0, 0, 0, len(opt), 0)  # machine, nsec=1, ..., optsz
    pe_off = 0x40
    sec_va, sec_vsz, sec_raw, sec_rsz = 0x1000, 0x200, 0x200, 0x200
    section = struct.pack('<8sIIIIIIHHI', b'.data', sec_vsz, sec_va, sec_rsz, sec_raw, 0, 0, 0, 0, 0)
    buf = bytearray(sec_raw + sec_rsz)
    buf[0x3c:0x40] = struct.pack('<I', pe_off)
    body = b'PE\x00\x00' + coff + opt + section
    buf[pe_off:pe_off + len(body)] = body
    return bytes(buf)


class ParsePeTests(unittest.TestCase):
    def test_image_base_and_sections(self):
        img = parse_pe(_synthetic_pe())
        self.assertEqual(img.image_base, 0x400000)
        self.assertEqual(len(img.sections), 1)
        self.assertEqual(img.sections[0][0], '.data')

    def test_va_off_roundtrip(self):
        img = parse_pe(_synthetic_pe())
        # section .data: va=0x1000 raw=0x200, so VA imagebase+0x1000 -> off 0x200
        self.assertEqual(img.va_to_off(0x400000 + 0x1000), 0x200)
        self.assertEqual(img.off_to_va(0x200), 0x400000 + 0x1000)
        self.assertIsNone(img.va_to_off(0x400000 + 0x9999))  # outside any section


if __name__ == '__main__':
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_exe -v`
Expected: FAIL — `No module named 'quarry.mindmaze_exe'`.

- [ ] **Step 3: Implement**

`quarry/mindmaze_exe.py`:

```python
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
```

Note: the real optional header is larger than the synthetic one, but `image_base` is always at `opthdr+28` and the section table always follows at `opthdr+optsz`, so `parse_pe` handles both.

- [ ] **Step 4: Run test to verify it passes**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_exe -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add quarry/mindmaze_exe.py tests/test_mindmaze_exe.py
git commit -m "feat(mindmaze-exe): PE32 parser (sections + VA<->offset mapping)"
```

---

### Task 2: `char*`-array walker + string reader

**Files:**
- Modify: `quarry/mindmaze_exe.py`
- Test: `tests/test_mindmaze_exe.py`

**Interfaces:**
- Consumes: `PeImage` (Task 1).
- Produces:
  - `read_cstr(img: PeImage, va: int) -> str | None` — decode the cp1252 C-string at VA, or None if VA is unmapped/not a string.
  - `walk_ptr_array(img: PeImage, start_off: int, *, limit: int = 4096) -> list[tuple[int, str]]` — from `start_off`, read consecutive LE `u32` VAs while each points to a decodable string; return `[(entry_off, string)]`, stopping at the first non-string dword or `limit` entries.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_mindmaze_exe.py`:

```python
from quarry.mindmaze_exe import read_cstr, walk_ptr_array


def _pe_with_strings():
    # .data section (va 0x1000 / raw 0x200): put two strings and a 2-entry
    # pointer array to them, followed by a zero terminator dword.
    image_base = 0x400000
    opt = b'\x00' * 28 + struct.pack('<I', image_base)  # image_base at opt+28 (real PE32 layout)
    coff = struct.pack('<HHIIIHH', 0x14c, 1, 0, 0, 0, len(opt), 0)
    pe_off = 0x40
    raw = 0x200
    sec = struct.pack('<8sIIIIIIHHI', b'.data', 0x400, 0x1000, 0x400, raw, 0, 0, 0, 0, 0)
    buf = bytearray(raw + 0x400)
    buf[0x3c:0x40] = struct.pack('<I', pe_off)
    body = b'PE\x00\x00' + coff + opt + sec
    buf[pe_off:pe_off + len(body)] = body
    # strings at raw+0x100 and raw+0x110
    s0_off, s1_off = raw + 0x100, raw + 0x110
    buf[s0_off:s0_off + 6] = b'Alpha\x00'
    buf[s1_off:s1_off + 5] = b'Beta\x00'
    va0 = image_base + 0x1000 + (s0_off - raw)
    va1 = image_base + 0x1000 + (s1_off - raw)
    # pointer array at raw+0x000: [va0, va1, 0]
    arr_off = raw
    buf[arr_off:arr_off + 12] = struct.pack('<III', va0, va1, 0)
    return bytes(buf), arr_off, va0


class WalkTests(unittest.TestCase):
    def test_read_cstr(self):
        data, _arr, va0 = _pe_with_strings()
        img = parse_pe(data)
        self.assertEqual(read_cstr(img, va0), 'Alpha')

    def test_walk_ptr_array_stops_at_non_string(self):
        data, arr_off, _va0 = _pe_with_strings()
        img = parse_pe(data)
        entries = walk_ptr_array(img, arr_off)
        self.assertEqual([s for _o, s in entries], ['Alpha', 'Beta'])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_exe.WalkTests -v`
Expected: FAIL — `cannot import name 'read_cstr'`.

- [ ] **Step 3: Implement**

Append to `quarry/mindmaze_exe.py`:

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_exe -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add quarry/mindmaze_exe.py tests/test_mindmaze_exe.py
git commit -m "feat(mindmaze-exe): cp1252 C-string reader + char*-array walker"
```

---

### Task 3: `ContentStore` castle tables

**Files:**
- Modify: `quarry/store.py`
- Test: `tests/test_mindmaze_castle_store.py`

**Interfaces:**
- Produces on `ContentStore`:
  - `add_mm_character(self, id: str, sprite_set: str, greeting: str, banter: list[str]) -> None`
  - `add_mm_room(self, id: str, area: int | None, backdrop_id: str, character_id: str, is_goal: bool) -> None`
  - `add_mm_door(self, room_id: str, direction: str, target_room_id: str) -> None`
  - `mm_room_count()`, `mm_character_count()`, `mm_door_count()`.

- [ ] **Step 1: Write the failing test**

`tests/test_mindmaze_castle_store.py`:

```python
import unittest

from quarry.store import ContentStore


class CastleStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = ContentStore(":memory:")

    def test_add_and_count(self):
        self.store.add_mm_character('jester', 'jester', 'Welcome!', ['nice', 'no'])
        self.store.add_mm_room('atrium', 0, 'atrium', 'jester', False)
        self.store.add_mm_room('throne', 1, 'atrium', 'duke', True)
        self.store.add_mm_door('atrium', 'right', 'throne')
        self.store.commit()
        self.assertEqual(self.store.mm_character_count(), 1)
        self.assertEqual(self.store.mm_room_count(), 2)
        self.assertEqual(self.store.mm_door_count(), 1)

    def test_reingest_is_idempotent(self):
        for _ in range(3):
            self.store.add_mm_character('jester', 'jester', 'Welcome!', ['nice'])
            self.store.add_mm_room('atrium', 0, 'atrium', 'jester', False)
            self.store.add_mm_door('atrium', 'right', 'throne')
        self.store.commit()
        self.assertEqual(self.store.mm_character_count(), 1)
        self.assertEqual(self.store.mm_room_count(), 1)
        self.assertEqual(self.store.mm_door_count(), 1)

    def test_goal_and_banter_roundtrip(self):
        self.store.add_mm_character('duke', 'duke', 'Final test.', ['won', 'lost'])
        self.store.add_mm_room('throne', 1, 'atrium', 'duke', True)
        self.store.commit()
        import json
        row = self.store.db.execute(
            "SELECT is_goal FROM mm_room WHERE id='throne'").fetchone()
        self.assertEqual(row[0], 1)
        b = self.store.db.execute(
            "SELECT banter_json FROM mm_character WHERE id='duke'").fetchone()[0]
        self.assertEqual(json.loads(b), ['won', 'lost'])


if __name__ == '__main__':
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_castle_store -v`
Expected: FAIL — `AttributeError: 'ContentStore' object has no attribute 'add_mm_character'`.

- [ ] **Step 3: Implement**

Append these tables to `_SCHEMA` in `quarry/store.py` (before its closing `"""`):

```python
CREATE TABLE IF NOT EXISTS mm_character(
    id          TEXT PRIMARY KEY,   -- 'jester','sorceres','duke',...
    sprite_set  TEXT,               -- art id (e.g. 'jester' -> jester1..4)
    greeting    TEXT,               -- primary intro line (authentic)
    banter_json TEXT                -- all recovered lines, JSON array
);
CREATE TABLE IF NOT EXISTS mm_room(
    id           TEXT PRIMARY KEY,
    area         INTEGER,           -- castle wing 0-8 (nullable)
    backdrop_id  TEXT,              -- art id (e.g. 'atrium')
    character_id TEXT,              -- -> mm_character.id
    is_goal      INTEGER            -- 1 for the throne/goal room
);
CREATE TABLE IF NOT EXISTS mm_door(
    room_id        TEXT,
    direction      TEXT,            -- left|right|tower|north|south
    target_room_id TEXT,
    PRIMARY KEY (room_id, direction)
);
```

Add these methods to `ContentStore` (next to `add_mindmaze_question`):

```python
    def add_mm_character(self, id: str, sprite_set: str, greeting: str,
                         banter: list[str]) -> None:
        import json
        self.db.execute(
            "INSERT OR REPLACE INTO mm_character(id, sprite_set, greeting, banter_json) "
            "VALUES (?,?,?,?)",
            (id, sprite_set, greeting, json.dumps(banter)),
        )

    def add_mm_room(self, id: str, area, backdrop_id: str, character_id: str,
                    is_goal: bool) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO mm_room(id, area, backdrop_id, character_id, is_goal) "
            "VALUES (?,?,?,?,?)",
            (id, area, backdrop_id, character_id, 1 if is_goal else 0),
        )

    def add_mm_door(self, room_id: str, direction: str, target_room_id: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO mm_door(room_id, direction, target_room_id) "
            "VALUES (?,?,?)",
            (room_id, direction, target_room_id),
        )

    def mm_character_count(self) -> int:
        return self.db.execute("SELECT count(*) FROM mm_character").fetchone()[0]

    def mm_room_count(self) -> int:
        return self.db.execute("SELECT count(*) FROM mm_room").fetchone()[0]

    def mm_door_count(self) -> int:
        return self.db.execute("SELECT count(*) FROM mm_door").fetchone()[0]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_castle_store -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add quarry/store.py tests/test_mindmaze_castle_store.py
git commit -m "feat(store): mm_room/mm_character/mm_door castle tables + idempotent insert"
```

---

### Task 4: Banter + roster extraction from the real EXE

**Files:**
- Modify: `quarry/mindmaze_exe.py`
- Create: `docs/MINDMAZE_EXE_FORMAT.md` (start the format note; extended in Task 5)
- Test: `tests/test_mindmaze_exe_real.py`

**Interfaces:**
- Consumes: `parse_pe`, `walk_ptr_array`, `read_cstr`.
- Produces: `extract_banter_blocks(img: PeImage) -> list[str]` — the ordered banter strings recovered from the banter pointer arrays (the character dialogue). Uses the recon anchors; robust to the exact array start by scanning for the dense run of string pointers around `.data` offsets `0x2e2000`–`0x2e2a00`.

- [ ] **Step 1: Write the real-EXE test (skips if the binary is absent)**

`tests/test_mindmaze_exe_real.py`:

```python
import os
import unittest
from pathlib import Path

from quarry.mindmaze_exe import parse_pe, extract_banter_blocks

EXE = Path(os.path.expanduser("~/Downloads/encarta/EE/ENCARTA/ENCARTA.EXE"))


@unittest.skipUnless(EXE.exists(), "ENCARTA.EXE not present")
class RealExeBanterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.img = parse_pe(EXE.read_bytes())
        cls.banter = extract_banter_blocks(cls.img)

    def test_recovers_many_banter_blocks(self):
        # The castle has dozens of banter lines across its characters.
        self.assertGreater(len(self.banter), 60)

    def test_contains_known_authentic_lines(self):
        joined = "\n".join(self.banter)
        self.assertIn("Halt! Who goes there", joined)      # the guard
        self.assertIn("Zorlock", joined)                    # the villain
        self.assertIn("throne room", joined)                # the win path
```

- [ ] **Step 2: Run it to verify it fails**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_exe_real -v`
Expected: FAIL — `cannot import name 'extract_banter_blocks'` (or SKIP if the EXE is absent on this machine — but it is present here).

- [ ] **Step 3: Implement**

Append to `quarry/mindmaze_exe.py`:

```python
def extract_banter_blocks(img: PeImage) -> list[str]:
    """Recover the ordered banter strings from the game's char* pointer arrays.

    Rather than hard-code one array start, scan the `.data` section for runs of
    consecutive dwords that each resolve to a real string, and keep the runs
    whose strings read as banter (long, sentence-like) rather than short art
    names. Anchored by recon to `.data` (file offsets ~0x2e2000-0x2e2a00).
    """
    data_sec = next((s for s in img.sections if s[0] == ".data"), None)
    if data_sec is None:
        return []
    _n, _va, _vsz, raw_ptr, raw_size = data_sec
    blocks: list[str] = []
    seen: set[int] = set()
    off = raw_ptr
    end = raw_ptr + raw_size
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
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_exe_real -v`
Expected: PASS (3 tests) — recovers the authentic banter incl. "Halt! Who goes there", "Zorlock", "throne room".

- [ ] **Step 5: Start the format note**

Create `docs/MINDMAZE_EXE_FORMAT.md` documenting: the PE layout (image base 0x400000, sections), the banter `char*` arrays (offsets, that strings are cp1252), the DIB arrays, and the score/rank tables. Leave a "Room/door table — under investigation" section for Task 5.

- [ ] **Step 6: Commit**

```bash
git add quarry/mindmaze_exe.py tests/test_mindmaze_exe_real.py docs/MINDMAZE_EXE_FORMAT.md
git commit -m "feat(mindmaze-exe): recover authentic banter roster from ENCARTA.EXE"
```

---

### Task 5: Crack + decode the room/door table  ← RESEARCH TASK

**Files:**
- Modify: `quarry/mindmaze_exe.py`, `docs/MINDMAZE_EXE_FORMAT.md`
- Test: `tests/test_mindmaze_exe_real.py`

**Interfaces:**
- Produces:
  - `@dataclass MmRoom(id: str, area: int | None, backdrop_id: str, character_id: str, is_goal: bool, doors: dict[str, str])` (direction → target room id).
  - `decode_rooms(img: PeImage) -> list[MmRoom]`

**This is reverse-engineering discovery — the byte format is unknown until cracked.** Do NOT write speculative parser code and call it done; crack the format against the real binary first, prove it, then write the parser.

**Method (use the recon leads):**
1. The **u16-pair table at file off `0x2e2384`–`0x2e23cc`** (pairs of small indices 6–24, bracketed by `0xffff`) is the prime door-graph candidate. Determine: are the pairs *edges* (roomA,roomB) or *grid coords* (x,y)? Cross-check the count against the character/room count from the banter arrays and the parallel DIB arrays. objdump (`objdump -D -b binary -m i386 …` on a sliced region, or `objdump -x`) may help locate the array's code cross-reference if needed.
2. Find the **per-room table**: a struct array (likely 24-byte stride, seen at `0x2e2010`) or parallel arrays giving each room its `backdrop` DIB, `character` (sprite/banter index), and `area` (0–8). Tie rooms to the 9 `Area*.lst` pools.
3. Map door directions to `left|right|tower|north|south` (the door DIBs `DOORLT/DOORRT/DOORTOW/NDOOR/SDOOR` name the five directions).
4. **Write the format down** in `docs/MINDMAZE_EXE_FORMAT.md` (exact offsets, field layout) — the deliverable proving the crack.

**Fallback (decision point — surface to the human):** if, after a bounded effort, the connectivity is not cleanly decodable, STOP and report. Then `decode_rooms` recovers the room list + characters + art (proven feasible) and **authors** the door graph faithfully over those rooms, flagged reconstructed in `docs/`. Phase 5a still ships a full castle.

- [ ] **Step 1: Crack the format** against the real EXE (interactive byte analysis using the anchors above); document it in `docs/MINDMAZE_EXE_FORMAT.md`.

- [ ] **Step 2: Write the test** (in `tests/test_mindmaze_exe_real.py`) asserting graph invariants on the real decode:

```python
    def test_decode_rooms_graph_is_sound(self):
        from quarry.mindmaze_exe import decode_rooms
        rooms = decode_rooms(self.img)
        self.assertGreater(len(rooms), 8)                    # a real castle, many rooms
        ids = {r.id for r in rooms}
        self.assertTrue(any(r.is_goal for r in rooms))       # a goal/throne room exists
        for r in rooms:
            self.assertIn(r.area, set(range(9)) | {None})    # areas are wings 0-8
            for d, target in r.doors.items():
                self.assertIn(d, {'left', 'right', 'tower', 'north', 'south'})
                self.assertIn(target, ids)                   # no dangling doors
```

- [ ] **Step 3: Implement `decode_rooms`** per the cracked format (or the fallback), make the test pass.

- [ ] **Step 4: Commit**

```bash
git add quarry/mindmaze_exe.py tests/test_mindmaze_exe_real.py docs/MINDMAZE_EXE_FORMAT.md
git commit -m "feat(mindmaze-exe): decode the room/door graph from ENCARTA.EXE"
```

---

### Task 6: Assemble + ingest the castle into `encarta.sqlite`

**Files:**
- Modify: `quarry/mindmaze_exe.py` (add `ingest_castle`), `quarry/corpus.py` (build hook), `quarry/cli.py` (`--no-castle` flag + print)
- Test: `tests/test_mindmaze_castle_ingest.py`

**Interfaces:**
- Consumes: `parse_pe`, `extract_banter_blocks`, `decode_rooms`; `ContentStore.add_mm_*`.
- Produces:
  - `discover_encarta_exe(src: str) -> list[Path]`
  - `ingest_castle(exe_path, store) -> dict` — parse the EXE, decode characters/rooms/doors, store them; returns `{"characters": int, "rooms": int, "doors": int}`.
  - `build_corpus(..., with_castle: bool = True)` runs the pass after the MindMaze question pass.

- [ ] **Step 1: Write the failing test**

`tests/test_mindmaze_castle_ingest.py` — build a synthetic `MmRoom` list + banter and assert `ingest_castle`-style storage. Since a synthetic PE with a full castle is heavy, test the **assembly + store** seam directly with a small helper `store_castle(store, characters, rooms)`:

```python
import unittest

from quarry.mindmaze_exe import MmRoom, store_castle
from quarry.store import ContentStore


class StoreCastleTests(unittest.TestCase):
    def test_store_castle_writes_all_tables(self):
        store = ContentStore(":memory:")
        characters = {'jester': ('jester', 'Welcome!', ['nice', 'no']),
                      'duke': ('duke', 'Final.', ['won'])}
        rooms = [
            MmRoom('atrium', 0, 'atrium', 'jester', False, {'right': 'throne'}),
            MmRoom('throne', 1, 'atrium', 'duke', True, {'left': 'atrium'}),
        ]
        store_castle(store, characters, rooms)
        store.commit()
        self.assertEqual(store.mm_character_count(), 2)
        self.assertEqual(store.mm_room_count(), 2)
        self.assertEqual(store.mm_door_count(), 2)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_castle_ingest -v`
Expected: FAIL — `cannot import name 'store_castle'`.

- [ ] **Step 3: Implement**

Append to `quarry/mindmaze_exe.py`:

```python
import os
from pathlib import Path


def store_castle(store, characters: dict[str, tuple[str, str, list[str]]],
                 rooms: list["MmRoom"]) -> None:
    for cid, (sprite, greeting, banter) in characters.items():
        store.add_mm_character(cid, sprite, greeting, banter)
    for r in rooms:
        store.add_mm_room(r.id, r.area, r.backdrop_id, r.character_id, r.is_goal)
        for direction, target in r.doors.items():
            store.add_mm_door(r.id, direction, target)


def discover_encarta_exe(src: str) -> list[Path]:
    found: list[Path] = []
    for dirpath, _dirs, files in os.walk(src):
        for fn in files:
            if fn.upper() == "ENCARTA.EXE":
                found.append(Path(dirpath) / fn)
    return sorted(found)


def ingest_castle(exe_path, store) -> dict:
    img = parse_pe(Path(exe_path).read_bytes())
    rooms = decode_rooms(img)
    # characters: id -> (sprite_set, greeting, banter[]) — assembled by decode_rooms'
    # character recovery; build_characters(img, rooms) returns this mapping.
    characters = build_characters(img, rooms)
    store_castle(store, characters, rooms)
    store.commit()
    return {"characters": len(characters), "rooms": len(rooms),
            "doors": sum(len(r.doors) for r in rooms)}
```

(`build_characters(img, rooms)` groups the recovered banter per character and picks the greeting/sprite — implemented alongside `decode_rooms` in Task 5; it returns `dict[str, tuple[str,str,list[str]]]`.)

In `quarry/corpus.py`: import `discover_encarta_exe, ingest_castle`; add `with_castle: bool = True` to `build_corpus`; after the MindMaze question pass, add:

```python
    if with_castle:
        for exe in discover_encarta_exe(src):
            stats = ingest_castle(exe, store)
            logger.warning("ingested castle from %s: %s", exe.name, stats)
```

In `quarry/cli.py`: register `--no-castle` and pass `with_castle=not args.no_castle and not args.assets_only`.

- [ ] **Step 4: Run it to verify it passes**

Run: `source ../akc/.venv/bin/activate && python -m unittest tests.test_mindmaze_castle_ingest tests.test_corpus -v`
Expected: PASS (new test passes; `test_corpus` unaffected by the defaulted kwarg).

- [ ] **Step 5: Materialize into the real DB (manual verification)**

```bash
source ../akc/.venv/bin/activate
python -c "
from pathlib import Path
from quarry.store import ContentStore
from quarry.mindmaze_exe import ingest_castle
store = ContentStore('build/encarta.sqlite', assets_dir='build/assets')
print(ingest_castle(Path('$HOME/Downloads/encarta/EE/ENCARTA/ENCARTA.EXE'), store))
print('rooms', store.mm_room_count(), 'chars', store.mm_character_count(), 'doors', store.mm_door_count())
"
```
Expected: a plausible castle (dozens of rooms/doors, ~14 characters). Cross-check `backdrop_id`/`sprite_set` resolve against `asset` rows.

- [ ] **Step 6: Commit**

```bash
git add quarry/mindmaze_exe.py quarry/corpus.py quarry/cli.py tests/test_mindmaze_castle_ingest.py
git commit -m "feat(mindmaze-exe): assemble + ingest the castle into encarta.sqlite (build hook)"
```

---

## Self-Review

**Spec coverage (against `2026-07-02-mindmaze-05a-castle-re-design.md`):**
- PE parser + VA↔offset → Task 1. ✓
- Pointer-table walker + cp1252 string reader → Task 2. ✓
- Banter/roster recovery → Task 4. ✓
- Art→context mappings → surfaced via the DIB arrays (walked by the same `walk_ptr_array`); rooms carry `backdrop_id`/`sprite_set` decoded in Task 5. ✓
- Room/door connectivity crack + fallback + format doc → Task 5 (the research task, explicitly flagged). ✓
- `mm_room`/`mm_character`/`mm_door` store → Task 3; assemble + ingest + build hook → Task 6. ✓
- Validation (art resolves, areas 0–8, connected graph, goal room) → Task 5 graph test + Task 6 manual cross-check. ✓
- Real-EXE validation test that skips when absent → Task 4 + Task 5. ✓

**Placeholder scan:** Every deterministic task (1–4, 6) has complete code. Task 5's parser code is intentionally *not* pre-written — it is genuine RE discovery, called out in the header banner and the task itself, with concrete byte-offset leads, a documented-format deliverable, a graph-invariant test, and an explicit authored-graph fallback. This is the one unavoidable research task; it is not a vague placeholder.

**Type consistency:** `PeImage`/`parse_pe`/`va_to_off` (T1) are used by `read_cstr`/`walk_ptr_array` (T2), `extract_banter_blocks` (T4), and `decode_rooms` (T5); `MmRoom` (T5) fields (`id, area, backdrop_id, character_id, is_goal, doors`) match `store_castle`/`ingest_castle` (T6) and the `add_mm_room`/`add_mm_door` store methods (T3); `build_characters` returns `dict[str,tuple[str,str,list[str]]]` consumed by `store_castle`. ✓

**Out of scope (Phase 5b):** building the `MazeGraph` from these tables, mapping banter to greet/approve/rebuff roles, and all UI (end screens, throne finale, trophies, per-wing theming).
