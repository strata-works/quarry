"""Decode the MindMaze castle out of ENCARTA.EXE (PE32).

The game (CMindmazeView/CMaze) stores its content in data-table arrays: char*
pointer arrays for banter + art, and a room/door table for the graph. This
module parses the PE, maps virtual addresses to file offsets, and walks those
tables — the same byte-level approach as the MINDMAZE.DB parser. Text is cp1252.
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path

_ENC = "cp1252"


@dataclass
class PeImage:
    data: bytes
    image_base: int
    sections: list[tuple[str, int, int, int, int]]  # (name, va, vsize, raw_ptr, raw_size)

    def va_to_off(self, va: int) -> int | None:
        rel = va - self.image_base
        for _name, va0, _vsz, ptr, rsz in self.sections:
            # Only the raw-backed range [va0, va0+rsz) has file bytes; a VA in a
            # section's zero-fill vsize tail (vsize > rawsize) has no file offset
            # and must NOT map into the next section's raw data.
            if va0 <= rel < va0 + rsz:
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
    # De-dup by the string VALUE, not the pointer-slot offset: the same banter
    # string is pointed at from more than one slot (e.g. two pointer arrays both
    # reference the shared guard/parrot guard strings), and a slot-keyed set would
    # emit those repeats as distinct lines, inflating the roster with duplicates.
    seen: set[str] = set()
    sec_end = raw_ptr + raw_size
    off = max(raw_ptr, window_start)
    end = min(sec_end, window_end)
    while off + 4 <= end:
        run = walk_ptr_array(img, off, limit=8192)
        if len(run) >= 4:
            for _entry_off, s in run:
                # banter = a real sentence; skip short tokens and .DIB names
                if len(s) >= 20 and not s.upper().endswith(".DIB") and s not in seen:
                    seen.add(s)
                    blocks.append(s)
            off = run[-1][0] + 4
        else:
            off += 4
    return blocks


# --- Character roster + authentic banter attribution ---------------------------
# The exact banter->character binding is entangled in CMaze's compiled code (the
# room table is code-built, not a clean data array — see
# docs/MINDMAZE_EXE_FORMAT.md), so we attribute the *authentically recovered*
# lines to characters by signature phrase (first match wins per line). The LINES
# are original Encarta content; the attribution is reconstructed.
# (id, sprite_set art id, signature phrases). More specific characters are
# listed first because attribution is first-match-wins per line. Every sprite_set
# here is a real extracted MINDMAZE.EIT art id (the queen is intentionally absent:
# QUEEN.DIB is referenced by the EXE but was NOT in the EIT extraction, so no
# queen room is authored — see docs/MINDMAZE_EXE_FORMAT.md §4/§6).
_CHAR_SIGNATURES: list[tuple[str, str, list[str]]] = [
    ("parrot", "parrot", ["Polly", "squawk", "green parrot"]),
    ("guard", "suitarm", ["Halt! Who goes there", "loyal liege"]),
    ("jester", "jester",
     ["I have a riddle for you", "bizarre one", "Hee hee hee, hoo hoo",
      "amuses me greatly"]),
    ("sorceress", "sorceres",
     ["Rodent's blood", "sorceress", "any witches", "spoil my potion",
      "I summon you", "willing to help out", "power to undo this cur"]),
    ("alchemist", "alchem",
     ["sulfur", "sulphur", "apprenticed under", "blow up this", "major discov",
      "history in the making", "hear you knock", "few calcul",
      "realize that I was trapped"]),
    ("lady", "secnldy",
     ["Joseph", "knighthood", "marry my love", "studied magic when I was younger",
      "attendants", "canasta"]),
    ("prisoner", "maninst",
     ["the stocks", "from my time", "sentenced to one night", "demand to see",
      "whisked away from my home", "ruffians call this a curse", "Let me out now"]),
    ("servant", "servant",
     ["I'm just a servant", "get things done in this castle", "one servant"]),
    ("duke", "duke",
     ["One less servant", "cuts sixpence", "court sage", "spending money",
      "bear to be alone with my thoughts"]),
    ("king", "king", ["As your king", "visit the royal court", "average citizen"]),
    ("merchant", "asiantra",
     ["trade goods", "Salutations", "spices, teas", "rare, wonderful",
      "no one wants to spend", "sell you my fine", "go to Europe",
      "uneducated rog"]),
]

# Blocks that are NOT character banter (correctly left unattributed): the
# score-tier rank poems and the win/completion text.
_NON_CHARACTER_KEYS = [
    "you rank near", "This curse is as nasty", "These puzzles I can't comprehend",
    "You have completed the task",
]


def recover_characters(img: PeImage) -> dict[str, tuple[str, str, list[str]]]:
    """Recover the character roster with their authentic banter.

    Returns ``{char_id: (sprite_set, greeting, banter_lines)}``. Each recovered
    banter line is assigned to the first character whose signature phrase it
    contains. The lines are authentic (decoded from ENCARTA.EXE); the
    line->character attribution is reconstructed. Rank poems / win text are not
    character banter and stay unattributed; a residue of generic greeting lines
    that cannot be told apart without the (code-entangled) room map may also
    remain unattributed.
    """
    blocks = extract_banter_blocks(img)
    lines: dict[str, list[str]] = {cid: [] for cid, _s, _k in _CHAR_SIGNATURES}
    for b in blocks:
        for cid, _sprite, keys in _CHAR_SIGNATURES:
            if any(k in b for k in keys):
                lines[cid].append(b)
                break
    roster: dict[str, tuple[str, str, list[str]]] = {}
    for cid, sprite, _keys in _CHAR_SIGNATURES:
        if lines[cid]:
            roster[cid] = (sprite, lines[cid][0], lines[cid])
    return roster


# --- Authored castle graph (RECONSTRUCTED) -------------------------------------
# The room/door connectivity is code-entangled in CMaze (17 .text refs to its
# table; no clean data array; no decompiler available — see
# docs/MINDMAZE_EXE_FORMAT.md). Per the Phase-5a fallback, this graph is AUTHORED
# faithfully over the authentically-recovered characters + real art, and is
# flagged reconstructed. Backdrop ids are genuine extracted MINDMAZE.EIT art.


@dataclass
class MmRoom:
    id: str
    area: int | None
    backdrop_id: str
    character_id: str
    is_goal: bool
    doors: dict[str, str]  # direction -> target room id


_OPPOSITE = {"right": "left", "tower": "south"}
# spine directions alternate so a room's forward door (right/tower) never
# collides with its backward door (left/south).
_SPINE_DIRS = ["right", "tower"]

# (id, area 0-8, backdrop art id, character id, is_goal). Rooms are dropped if
# their character was not recovered; the atrium is the entry (jester host).
_ROOM_SPECS: list[tuple[str, int, str, str, bool]] = [
    ("atrium", 0, "atrium", "jester", False),
    ("gatehouse", 0, "rmofdoor", "guard", False),
    ("servants", 1, "plnwalls", "servant", False),
    ("kitchen", 1, "dunrm", "alchemist", False),
    ("gallery", 2, "walltre1", "parrot", False),
    ("tower", 2, "walltre2", "sorceress", False),
    ("library", 3, "bookshlf", "merchant", False),
    ("cellar", 3, "dunrm", "prisoner", False),
    ("solar", 4, "plnwalls", "lady", False),
    ("study", 5, "rmofdoor", "duke", False),
    # (no queen room: QUEEN.DIB was not extracted, so her sprite can't resolve)
    ("throne", 6, "atrium", "king", True),
]


def authored_castle(roster: dict[str, tuple[str, str, list[str]]]) -> list[MmRoom]:
    """Build the reconstructed castle graph over the recovered characters.

    A connected spine (bidirectional doors) from the atrium to the throne (goal),
    including only rooms whose character was recovered ('jester' is the host and
    is always present).
    """
    have = set(roster) | {"jester"}
    specs = [s for s in _ROOM_SPECS if s[3] in have]
    rooms = {s[0]: MmRoom(s[0], s[1], s[2], s[3], s[4], {}) for s in specs}
    ids = [s[0] for s in specs]

    def link(a: str, b: str, direction: str) -> None:
        rooms[a].doors[direction] = b
        rooms[b].doors[_OPPOSITE[direction]] = a

    for i in range(len(ids) - 1):
        link(ids[i], ids[i + 1], _SPINE_DIRS[i % len(_SPINE_DIRS)])
    return list(rooms.values())


def build_characters(img: PeImage, rooms: list[MmRoom]) -> dict[str, tuple[str, str, list[str]]]:
    """The character roster (sprite, greeting, banter) for the characters that
    appear in [rooms] — all recovered authentically from ENCARTA.EXE. If a used
    character somehow has no recovered banter, a minimal authored placeholder is
    supplied (flagged reconstructed) so the room still has a resolvable host."""
    roster = recover_characters(img)
    used = {r.character_id for r in rooms}
    out = {cid: v for cid, v in roster.items() if cid in used}
    for cid in used - set(out):
        out[cid] = (cid, "Welcome, traveller.", ["Welcome, traveller."])
    return out


def decode_rooms(img: PeImage) -> list[MmRoom]:
    """The castle rooms. Content (characters/banter/art) is authentic; the
    room/door graph is authored (reconstructed) per the Phase-5a fallback."""
    return authored_castle(recover_characters(img))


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
