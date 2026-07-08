"""Offline validation of emitted Acropolis 3DVT artifacts (Task 9).

Builds the real glTF/scene/hotspots deliverables via `tour3d.build_acropolis`
and asserts `validate_tour3d.check_invariants` finds zero violations.

`check_invariants` must be point-cloud-aware: `.3cl` statues land as `mode 0`
POINTS primitives (COLOR_0 attribute, no `indices`), while `.x` triangle
meshes land as indexed primitives with `mode` omitted (glTF default 4). See
`quarry/tour3d.py::meshes_to_gltf` for the real shape -- do not assume every
primitive has an index accessor.
"""
import unittest
from pathlib import Path

from strata_akc_dump import tour_fixtures as tf
from quarry import tour3d, validate_tour3d

SRC = tf.TOUR_7015_DIR
HAVE_SRC = SRC.is_dir()
OUT = Path(__file__).resolve().parents[1] / "output" / "3dvt" / "7015"


@unittest.skipUnless(HAVE_SRC, "tour source not present")
class TestInvariants(unittest.TestCase):
    def test_emitted_artifacts_pass_invariants(self):
        summary = tour3d.build_acropolis(OUT)
        print("build_acropolis summary:", summary)
        violations = validate_tour3d.check_invariants(OUT)
        self.assertEqual(violations, [], "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
