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

    def test_excludes_non_banter_encarta_noise(self):
        joined = "\n".join(self.banter)
        self.assertNotIn("Physical Science and Technology", joined)  # category label
        self.assertNotIn("%1%2", joined)                            # date-format template
        # still a real roster
        self.assertGreater(len(self.banter), 60)
