# MindMaze `ENCARTA.EXE` format notes

This documents the byte-level layout that `quarry/mindmaze_exe.py` decodes to
recover the authentic MindMaze castle (banter, art, score/rank tables, and —
pending — the room/door connectivity graph) out of the original
`ENCARTA.EXE`. Same discipline as the `MINDMAZE.DB` parser: byte-checkable,
deterministic, no disassembly required — the game stores its content in plain
data-table arrays, not code.

Source binary (read-only, never modified): `~/Downloads/encarta/EE/ENCARTA/ENCARTA.EXE`
(Encarta Encyclopedia, ~2008 build; PE32/x86, 3,205,912 bytes).

## 1. PE layout

`parse_pe()` reads the DOS stub's `e_lfanew` (offset `0x3C`) to find the `PE\0\0`
signature, then the COFF header (section count, optional-header size) and the
PE32 optional header (`ImageBase` at `opt+28`). Sections follow immediately
after the optional header, 40 bytes each: `name(8) vsize(4) va(4) rawsize(4)
rawptr(4) ...`.

Recovered layout for this build:

| section | VA (rel) | vsize | raw ptr | raw size |
|---|---|---|---|---|
| `.text`  | `0x001000` | `0x23c5c0` | `0x001000` | `0x23d000` |
| `.rdata` | `0x23e000` | `0x09e56f` | `0x23e000` | `0x09f000` |
| `.data`  | `0x2dd000` | `0x0179c0` | `0x2dd000` | `0x013000` |
| `.rsrc`  | `0x2f5000` | `0x01c5a4` | `0x2f0000` | `0x01d000` |

Image base: `0x400000`. For this binary VA and raw (file) offset track each
other 1:1 in `.text`/`.rdata`/`.data` (`va_to_off`/`off_to_va` still handle the
general case where they diverge, and `.rsrc`'s raw pointer *does* diverge from
its VA — raw `0x2f0000` vs VA-rel `0x2f5000` — which is why the mapping goes
through the section table rather than assuming identity).

`PeImage.va_to_off(va)` / `off_to_va(off)` walk the section table and return
`None` outside any mapped section (guards against garbage pointers when
scanning for pointer arrays).

## 2. String tables (`char*` pointer arrays)

Game text is not stored inline; it's referenced by arrays of 4-byte
little-endian VAs (`char*`), each pointing into `.rdata`/`.data` at a
NUL-terminated cp1252 string. `read_cstr(img, va)` resolves one such pointer:
it rejects the read if `va_to_off` misses, or if the first byte isn't a
printable ASCII lead-in (`32 <= b < 127`) — this cheaply filters out
non-string dwords (ints, jump targets) so `walk_ptr_array` can tell where a
pointer array ends.

`walk_ptr_array(img, start_off, limit)` walks consecutive dwords from
`start_off`, resolving each as a string; it stops at the first dword that
doesn't resolve. This is the core primitive reused for both the banter array
and the DIB (art) arrays below — the array boundary in the binary *is* the
first non-string dword (usually a `0`/sentinel or the next struct's numeric
field).

## 3. Banter arrays (character dialogue)

The banter text — guard challenges, servant/alchemist/sorceress/parrot/
merchant/king/queen/lady/duke lines, riddles, and the win text — lives in one
dense run of `char*` pointers in `.data`:

- **File offset range:** `0x2e2594`–`0x2e27d8` (within the `.data` section,
  raw `0x2dd000`–`0x2f0000`; this is the run the recon anchored to as
  `~0x2e2000`–`0x2e2a00`).
- **146 consecutive pointer entries**; after de-duplication *by string value*
  (see below), **121 distinct** banter-length strings remain (`len >= 20`, not a
  `.DIB` name) — the rest are short filler entries (`'A'`, `'8ng'`, ...) inside
  the same run (the tail of a neighbouring struct rather than more banter) or
  exact repeats of a string reached through more than one pointer slot.
- Encarta-core noise lives further along `.data`, outside this window — e.g.
  pointer runs at `~0x2e3ed4`+ resolve to encyclopedia category labels (e.g.
  `"Physical Science and Technology"`) and printf date-format templates (e.g.
  `"%1%2 BC - %3%4 years ago "`). These are **not** MindMaze banter; an
  unbounded whole-`.data` scan would incorrectly pick them up.
- Encoding: **cp1252** (matches `MINDMAZE.DB`).
- Recovery function: `extract_banter_blocks(img, *, window_start=0x2E2000,
  window_end=0x2E2A00) -> list[str]` in `quarry/mindmaze_exe.py`. It scans
  only the documented MindMaze banter window of `.data`
  (`window_start`..`window_end`, defaulting to the anchored `~0x2e2000`–
  `0x2e2a00` range) raw-pointer-by-raw-pointer, calling `walk_ptr_array` at
  every dword offset; a hit of length ≥ 4 is kept as a "run," and entries
  that read as banter (long, sentence-like, not a `.DIB` name) are appended
  in file order, de-duplicated **by the string value** (`seen: set[str]`).
  Value-keyed (not slot-keyed) dedup matters because the same string is
  reached through more than one pointer slot — two pointer arrays in the run
  both reference the shared guard/parrot guard strings — so an offset-keyed
  set would emit those verbatim repeats as distinct lines and inflate the
  roster. Note that near-identical-but-distinct strings (the two guard
  "Halt! Who goes there?" *variants*, or British/American spelling pairs like
  `traveler`/`traveller`) are genuinely different bytes and are correctly kept
  as separate lines — only exact repeats collapse. Bounding the scan to this
  window keeps the roster free of the unrelated Encarta-core noise above.
- Verified against the real EXE: **121 distinct blocks** recovered, including
  the three lines used as authenticity anchors — `"Halt! Who goes there? ..."`
  (the guards), `"...That Zorlock is at fault here..."` (the villain), and
  `"...make your way to the throne room..."` (the win path).

## 4. DIB (art) pointer arrays

Parallel to the banter arrays, `.DIB` filenames are referenced the same way
(`char*` pointer arrays resolved by `walk_ptr_array`). Two examples pinned by
recon:

- **Win-screen DIBs** — `0x2e2984`–`0x2e29a0`: `OPEN1.DIB`, `OPEN2.DIB`,
  `END1.DIB`.. `END6.DIB` (8 entries), sitting immediately after the main
  banter run.
- **Character/backdrop DIBs** — referenced by name throughout `.rdata`
  (`ATRIUM.DIB`, `JESTER1-4.DIB`, `DUKE1.DIB`, `QUEEN.DIB`, `AWARD.DIB`,
  `RIBBON.DIB`, `MEDAL.DIB`, `RING.DIB`, `TROPHY.DIB`, `PIC2-4.DIB`..
  `PIC2-9.DIB`, ...). Some of these (`QUEEN.DIB`, `AWARD.DIB`) are referenced
  by the EXE but are **not present** in the `MINDMAZE.EIT` asset extraction —
  worth flagging when cross-checking the roster against extracted art.

`extract_banter_blocks` deliberately excludes any string ending in `.DIB`
(case-insensitively) so the banter list stays pure dialogue; a follow-on
`extract_dib_blocks`-style walk (same primitives) is the natural way to
recover the art inventory separately, left for the room/door work below since
it's needed to resolve `backdrop_id`/`sprite_set`.

## 5. Score/rank table

Found directly adjacent to the banter run, at file offset `0x2e3bb8`–
`0x2e3c14` in `.data`: a struct array of **6 entries**, each 4 dwords —
`{name_ptr: char*, dib_ptr: char*, min_score: u32, max_score: u32}`:

| min | max | rank | award art |
|---|---|---|---|
| 0 | 2,499 | `No Award` | `AWARD.DIB` |
| 2,500 | 4,999 | `Pupil` | `RIBBON.DIB` |
| 5,000 | 9,999 | `Student` | `MEDAL.DIB` |
| 10,000 | 14,999 | `Honor Student` | `RING.DIB` |
| 15,000 | 19,999 | `Scholar` | `TROPHY.DIB` |
| 20,000 | 32,000 | `Master Scholar Of MindMaze` | `TROPHY.DIB` |

(`32,000` reads as a cap rather than a real observed max.) This is the
scoring rank shown at the end of a MindMaze run; `Master Scholar Of MindMaze`
is the top rank and was one of the recon's original authenticity anchors.
Not yet wired into a `quarry.mindmaze_exe` accessor — the banter/DIB
primitives above are sufficient to decode it ad hoc (walk four dwords at a
time from `0x2e3bb8`) but there's no dedicated `extract_score_ranks()` yet.

## 6. Room/door graph — code-entangled; FALLBACK taken

**Outcome of the Task-5 crack: the room/door connectivity is NOT a clean data
table — it is entangled in `CMaze`'s compiled code.** Evidence from a bounded
crack effort:

- Unlike the banter/DIB/score arrays (which are read via a computed base
  pointer and appear **0×** as direct immediates in `.text`), the u16-pair
  table at VA `0x6e2384` (file off `0x2e2384`; pairs of small indices 6–24
  bracketed by `0xffff` sentinels) is referenced **17×** as a direct immediate
  across `.text` — i.e. the maze structure is walked by code from many sites,
  not decoded from one array.
- No parallel `{backdrop, character, area, doors}` struct array was found near
  the banter/DIB/score run; the room→backdrop→character binding is also
  code-built.
- Tooling available is `objdump` only (no decompiler); tracing 17 code sites to
  reconstruct the exact graph is a deep, open-ended effort.

**Decision (surfaced to the human per the design spec):** take the fallback.

**What Phase 5a ships (`recover_characters` / `decode_rooms` in
`quarry/mindmaze_exe.py`):**

- **Authentic (decoded from the EXE):** the character roster + their banter
  lines (attributed to characters by signature phrase — the *lines* are
  original, the line→character *attribution* is reconstructed), the story/win
  text, and the art ids.
- **Reconstructed (authored):** the room/door graph — a connected 9-wing-style
  castle (`atrium` host → … → `throne` goal) over the recovered characters,
  using genuine extracted backdrop art. Rooms are dropped if their character was
  not recovered. This is flagged reconstructed in code and here.

The graph is intentionally a simple connected spine for this first cut; a
richer layout (and, if ever wanted, a real disassembly of `CMaze` to recover
the exact original connectivity) can replace `authored_castle()` later without
touching the decode or storage code.

**Attribution coverage & caveats:**

- Of the 121 distinct decoded blocks, **90 are attributed to characters**, **8
  are non-character** (the score-tier rank poems + the win/completion text, left
  unattributed by design), and the remaining **~23 are a residual of generic
  greeting lines** that cannot be told apart between characters without the
  (code-entangled) room map — these stay unattributed rather than being
  force-assigned to the wrong character.
- The **queen is not placed** in the castle: `QUEEN.DIB` is referenced by the
  EXE but was not in the `MINDMAZE.EIT` asset extraction, so no queen sprite
  resolves. Every character that IS placed uses a real extracted sprite
  (asserted by `test_every_room_sprite_is_real_extracted_art`).
- The **jester** is a real recovered character (the riddle-teller/host), not a
  fabricated one — its banter is decoded from the EXE.
