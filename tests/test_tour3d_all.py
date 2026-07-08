"""TDD test for generalizing the 3DVT emitter to all 7 tours (Phase 2, P2-C).

`CONTENT/WORLD/7015/` holds 7 sibling `.EIT` containers, each a DIFFERENT
Encarta 3D Virtual Tour: Acropolis (`acr`), Rome (`rom`), an unidentified
`bea` tour, Persepolis (`per`), Colosseum (`col`), Abu Simbel (`abu`), and
Azuchi Castle (`azuchi`). `build_all` must emit one glTF deliverable per
tour into its own subdirectory, built from ONLY that container's inner
files (mirrors the existing `build_acropolis` container-scoping rule).
"""
import json
import unittest
from pathlib import Path

from strata_akc_dump import tour_fixtures as tf
from quarry import tour3d

SRC = tf.TOUR_7015_DIR
HAVE_SRC = SRC.is_dir()

EXPECTED_TOURS = {"acr", "rom", "bea", "per", "col", "abu", "azuchi"}


@unittest.skipUnless(HAVE_SRC, "tour source not present")
class TestTour3dAll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out_root = Path(cls._tmp.name)
        cls.summaries = tour3d.build_all(cls.out_root)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_build_all_returns_seven_tour_summaries(self):
        self.assertEqual(set(self.summaries.keys()), EXPECTED_TOURS)
        self.assertEqual(len(self.summaries), 7)

    def test_each_tour_writes_four_artifact_files(self):
        for tour, summary in self.summaries.items():
            with self.subTest(tour=tour):
                tour_dir = self.out_root / tour
                gltf_path = tour_dir / f"{tour}.gltf"
                bin_path = tour_dir / f"{tour}.bin"
                scene_path = tour_dir / f"{tour}.scene.json"
                hotspots_path = tour_dir / f"{tour}.hotspots.json"

                self.assertTrue(gltf_path.exists(), f"missing {gltf_path}")
                self.assertTrue(bin_path.exists(), f"missing {bin_path}")
                self.assertTrue(scene_path.exists(), f"missing {scene_path}")
                self.assertTrue(hotspots_path.exists(), f"missing {hotspots_path}")

                gltf = json.loads(gltf_path.read_text())
                self.assertEqual(gltf["asset"]["version"], "2.0")
                self.assertTrue(gltf["meshes"], f"{tour}: no meshes emitted")

                self.assertGreater(summary["tri_meshes"], 0, f"{tour}: no tri meshes")

                # Every non-acr tour has .3wm files; acr also has one (acr.3wm).
                self.assertGreater(summary["wm_meshes"], 0, f"{tour}: no .3wm meshes decoded")

    def test_wm_decode_modes_both_exercised_across_corpus(self):
        total_exact = sum(s["wm_exact"] for s in self.summaries.values())
        total_scan = sum(s["wm_scan"] for s in self.summaries.values())
        self.assertGreater(total_exact, 0, "expected at least one 'exact' .3wm decode")
        self.assertGreater(total_scan, 0, "expected at least one 'scan' .3wm decode")

    def test_acropolis_tour_unchanged_point_clouds_and_lights(self):
        acr = self.summaries["acr"]
        self.assertEqual(acr["point_clouds"], 6)
        self.assertEqual(acr["lights"], 71)
        self.assertEqual(acr["hotspots"], 108)


if __name__ == "__main__":
    unittest.main()
