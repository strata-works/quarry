import os
import unittest
from pathlib import Path

from quarry.mindmaze_exe import (
    decode_rooms,
    extract_banter_blocks,
    parse_pe,
    recover_characters,
)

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

    def test_excludes_non_banter_encarta_noise(self):
        joined = "\n".join(self.banter)
        self.assertNotIn("Physical Science and Technology", joined)  # category label
        self.assertNotIn("%1%2", joined)                            # date-format template
        # still a real roster
        self.assertGreater(len(self.banter), 60)


@unittest.skipUnless(EXE.exists(), "ENCARTA.EXE not present")
class RealExeCastleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.img = parse_pe(EXE.read_bytes())
        cls.roster = recover_characters(cls.img)
        cls.rooms = decode_rooms(cls.img)

    def test_roster_recovers_the_key_characters_with_authentic_banter(self):
        # Each of these characters is attributed at least one authentic line.
        for cid in ("guard", "sorceress", "king", "duke", "parrot", "merchant"):
            self.assertIn(cid, self.roster, cid)
            _sprite, greeting, lines = self.roster[cid]
            self.assertTrue(lines, f"{cid} has no attributed banter")
            self.assertEqual(greeting, lines[0])
        # signature phrases landed on the right characters
        self.assertIn("Halt! Who goes there", self.roster["guard"][1])
        self.assertIn("Polly", " ".join(self.roster["parrot"][2]))

    def test_castle_graph_is_sound(self):
        rooms = self.rooms
        self.assertGreater(len(rooms), 8)
        ids = {r.id for r in rooms}
        self.assertTrue(any(r.is_goal for r in rooms))        # a goal/throne room
        for r in rooms:
            self.assertIn(r.area, set(range(9)) | {None})     # wings 0-8
            for direction, target in r.doors.items():
                self.assertIn(direction, {"left", "right", "tower", "north", "south"})
                self.assertIn(target, ids)                    # no dangling doors

    def test_every_room_reachable_from_the_atrium(self):
        rooms = {r.id: r for r in self.rooms}
        seen, stack = set(), ["atrium"]
        while stack:
            rid = stack.pop()
            if rid in seen:
                continue
            seen.add(rid)
            stack.extend(rooms[rid].doors.values())
        self.assertEqual(seen, set(rooms))                    # connected graph
