"""TDD test for tour-agnostic validation across all 7 3DVT tours (Phase 2, P2-D).

`validate_tour3d.check_invariants` was originally written against the single
Acropolis deliverable (`build_acropolis`, hardcoded `acropolis.*` filenames).
This test builds ALL 7 tours via `tour3d.build_all` into a real temp
directory and asserts `check_invariants` finds zero violations for each
tour's own output subdirectory -- proving the validator generalizes to
whatever basename/tour code is present, not just `acropolis`.
"""
import tempfile
import unittest
from pathlib import Path

from strata_akc_dump import tour_fixtures as tf
from quarry import tour3d, validate_tour3d

SRC = tf.TOUR_7015_DIR
HAVE_SRC = SRC.is_dir()

EXPECTED_TOURS = ["acr", "rom", "bea", "per", "col", "abu", "azuchi"]


@unittest.skipUnless(HAVE_SRC, "tour source not present")
class TestAllTourInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out_root = Path(cls._tmp.name)
        cls.summaries = tour3d.build_all(cls.out_root)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_all_seven_tours_pass_invariants(self):
        for tour in EXPECTED_TOURS:
            with self.subTest(tour=tour):
                tour_dir = self.out_root / tour
                violations = validate_tour3d.check_invariants(tour_dir)
                self.assertEqual(violations, [], "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
