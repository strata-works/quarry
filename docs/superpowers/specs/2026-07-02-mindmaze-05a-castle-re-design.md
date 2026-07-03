# MindMaze Phase 5a — Reverse-Engineer the Authentic Castle Design Spec

**Date:** 2026-07-02
**Status:** Approved (brainstorm) → ready for implementation plan
**Parent design:** `docs/superpowers/specs/2026-07-01-mindmaze-design.md` (§5 reconstruction)
**Upstream (merged):** Phase 1 decode, Phase 2 data API, Phase 3 game core; Phase 4 playable room UI (reader PR#4).

---

## 1. Goal & Decisions

Recover the **authentic MindMaze castle** — character roster, per-character banter, story/win text, art→context mappings, and the **room/door connectivity graph** — by reverse-engineering `ENCARTA.EXE`, and materialize it into `encarta.sqlite` so Phase 5b can build the full castle from real data instead of the hand-authored `minimalMaze()`.

This is the first sub-phase of "the full 9-wing castle." The user chose to **reverse-engineer the original** (including the exact door graph) rather than author from scratch.

Decisions locked during brainstorming:

- **RE the exact original**, including the door graph — not author-in-style (authoring is the fallback only).
- **Decode tool lives in `quarry`** (Python), alongside the `MINDMAZE.DB` parser — that repo owns binary decoding and has the source EXE.
- **Output → `encarta.sqlite`** as `mm_room` / `mm_character` / `mm_door` tables, consistent with how questions flow (quarry decodes → sqlite → reader reads).
- **Fallback is explicit:** if the connectivity table resists a time-boxed crack, recover everything else and author the door graph faithfully in-style (flagged reconstructed). Phase 5a always yields a usable full castle.

---

## 2. What the Recon Established

`ENCARTA.EXE` is a PE32 (x86) binary, image base `0x400000`, sections `.text / .rdata / .data / .rsrc`. The MindMaze game (`CMindmazeView`, `CMaze`, `MindmazePlayer%u`) stores its content in **decodable data-table arrays**, verified by hand:

- **Banter pointer tables** — contiguous arrays of `char*` (4-byte little-endian VAs) pointing to character banter strings, in order (guards, servant, sorceress, parrot/Polly, merchant, alchemist, king, queen, lady, duke, plus win/rank lines). 130+ entries found in one window. Each character has multiple variants.
- **DIB pointer arrays** — parallel `char*` arrays referencing art (`ATRIUM.DIB`, `JESTER1-4.DIB`, `END1-6.DIB`, `QUEEN.DIB`, `AWARD.DIB`, doors, decor…). The EXE references art the EIT extraction doesn't even contain (`QUEEN.DIB`, `AWARD.DIB`).
- **Story/win text** — the curse narrative (wizard **Zorlock** + the **duke**), the completion text ("make your way to the throne room"), and the rank "**Master Scholar Of MindMaze**".

**Not yet pinpointed:** the room/door **connectivity** table. Given the data-table architecture, the strong prior is a parallel array / struct array of `{backdrop, character, area, door_targets[]}` indexed like the banter/DIB arrays — a bounded crack, not open-ended disassembly.

**Tooling:** `objdump` (handles PE32) is available; no decompiler (no Ghidra/radare2/IDA). The approach is **PE + data-table parsing in Python** (byte-checkable), not code disassembly — same technique that cracked `MINDMAZE.DB`.

---

## 3. Components (the decode tool)

A new `quarry` module (e.g. `quarry/mindmaze_exe.py`) + a CLI/build hook:

1. **PE parser** — read the section table, image base, and build VA↔file-offset mapping (proven in recon). Pure, unit-testable on a synthetic PE header.
2. **Pointer-table walker** — given a start offset, decode a contiguous `char*` array into its target strings, stopping at the array boundary (a dword that isn't a valid string pointer). Reused for banter and DIB arrays.
3. **Banter decoder** — walk the banter tables → ordered banter blocks, grouped per character.
4. **Art/context decoder** — walk the DIB pointer arrays → the ordered art inventory the game uses (backdrops, sprites, ends, doors, decor).
5. **Room/door decoder** — locate + decode the room table (the crack): per room `{id, backdrop, character, area, doors→targets}`. **First implementation task**; its output is the door graph.
6. **Assembler** — join banter + art + rooms into a castle model: rooms, characters (with sprite + banter), doors, plus the story/win/rank text.
7. **Store** — `ContentStore` gains `mm_room` / `mm_character` / `mm_door` tables + inserts; the pass runs as a quarry build step.

### Output schema (`encarta.sqlite`)

```sql
mm_character(
  id            TEXT PRIMARY KEY,   -- e.g. 'jester', 'sorceres', 'duke'
  sprite_set    TEXT,               -- art id (e.g. 'jester' → jester1..4)
  greeting      TEXT,               -- primary intro line (authentic)
  banter_json   TEXT                -- all recovered variant lines (approve/rebuff/greet), JSON array
);
mm_room(
  id            TEXT PRIMARY KEY,   -- room id (RE'd or assigned)
  area          INTEGER,            -- castle wing 0-8
  backdrop_id   TEXT,               -- art id (e.g. 'atrium')
  character_id  TEXT,               -- FK → mm_character.id
  is_goal       INTEGER             -- 1 for the throne/goal room
);
mm_door(
  room_id       TEXT,               -- FK → mm_room.id
  direction     TEXT,               -- left|right|tower|north|south
  target_room_id TEXT,              -- FK → mm_room.id
  PRIMARY KEY (room_id, direction)
);
```

(`banter_json` keeps the recovery lossless without over-modeling line roles now; Phase 5b maps lines to greet/approve/rebuff. Exact banter-role structure is refined once the tables are fully walked.)

---

## 4. The Connectivity Crack & Fallback

- **Crack task (front-loaded):** cross-reference the already-located banter/DIB pointer tables to find the room table; decode `{backdrop, character, area, doors}` per room. Document the exact byte format in-repo (a `docs/` note, same discipline as the `MINDMAZE.DB` format).
- **Decision point (surfaced to the human):** if, after a bounded effort, the connectivity is not cleanly decodable (pure code, obfuscated, or ambiguous), STOP the crack and take the fallback.
- **Fallback:** recover roster + banter + art + room list (all proven feasible), and **author the door graph** faithfully over the recovered rooms, flagged reconstructed in-repo. Phase 5a still delivers a full, playable castle; only connectivity provenance changes.

---

## 5. Validation

- Every `mm_room.backdrop_id` and `mm_character.sprite_set` resolves to a real extracted `MINDMAZE.EIT` asset (`asset` table).
- Every `mm_room.area` is 0–8; each area corresponds to an `Area*.lst` pool.
- The door graph is connected from the start room; every `mm_door.target_room_id` resolves; a goal/throne room exists.
- Recovered banter count is consistent with the character roster (no dangling/duplicate blocks).
- Cross-check the recovered character roster against the known sprite art (`duke`, `jester`, `king`, `lady`, `sorceres`, `alchem`, `parrot`, `servant`, `secnldy`, `maninst`, `suitarm`, `queen`, `asiantra`/merchant).

---

## 6. Testing (matches quarry TDD)

- **PE parser** (unit): synthetic PE header → correct VA↔offset mapping + image base.
- **Pointer-table walker** (unit): a synthetic `.data`-like blob with a `char*` array → the exact decoded strings, stopping at the boundary.
- **Store** (unit, `:memory:`): `mm_room`/`mm_character`/`mm_door` insert + idempotent re-ingest + counts + FK-join sanity.
- **Graph invariants** (unit): a fixture castle → connected, valid door targets, areas in range, goal room present.
- **Real-EXE validation** (skips if `~/Downloads/encarta/EE/ENCARTA/ENCARTA.EXE` absent, like the `MINDMAZE.DB` real test): decode the actual binary and assert plausible counts (rooms, characters, doors) + that the banter strings begin as expected + that art ids resolve against `encarta.sqlite`.

---

## 7. Constraints

- **Read-only on the binary.** `ENCARTA.EXE` is never modified; source lives at `~/Downloads/encarta/EE/ENCARTA/ENCARTA.EXE`.
- **Deterministic & byte-checkable** decode (no heuristics that vary run-to-run); text decoded as **cp1252** (raw MS binary, like `MINDMAZE.DB`).
- **Python stdlib only** (`struct`, `sqlite3`) — no new deps; runs as a quarry build step.
- **Reconstructed content is flagged** in-repo (per the parent design's authenticity rule) — only the door graph might be authored, and only under the fallback.
- **Provenance note:** MindMaze content is embedded in Microsoft's `ENCARTA.EXE`; this tool decodes structure for the preservation project — it neither ships nor redistributes that content (same stance as the rest of the pipeline).

---

## 8. Out of Scope (later)

- **Phase 5b** — wire the recovered castle into `encarta_data` + `encarta_mindmaze` (build the full `MazeGraph` from the DB), and the UI: end screens (`end1-6`), title/logon, throne-room finale, trophies/medals, per-wing theming. This spec only *recovers and stores* the castle.
- Scene/tile compositing (if the full rooms need layered decor rather than single backdrops) — a Phase 5b rendering decision.
- Multi-frame sprite animation, audio — Phase 6.
