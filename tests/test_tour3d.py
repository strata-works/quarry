"""TDD test for the Acropolis 3DVT glTF + scene/hotspot emitter (Task 8).

Corrections applied vs. the original task-8 brief (see task-8-brief.md +
task-8 prompt corrections): `.3cl` decodes to point-cloud Meshes (no BMPs),
`wordcld.3cl` is version-2-but-mismatched-trailer and must be skipped, and
`.3lt` yields lights (not object placements).

`CONTENT/WORLD/7015/` holds 7 sibling `.EIT` containers -- 7 DIFFERENT
tours (Acropolis, Rome, Persepolis, Colosseum, Abu Simbel, Azuchi Castle).
`build_acropolis` must scope itself to ONLY the Acropolis container
(identified by its `/acr.x` mesh), so the assertions below are tightened
to Acropolis-only magnitudes -- they must NOT tolerate merged-tours counts
(e.g. ~19585 tri_meshes / ~1114 lights from all 7 tours combined).
"""
import json
import unittest
from pathlib import Path

from strata_akc_dump import tour_fixtures as tf
from quarry import tour3d

SRC = tf.TOUR_7015_DIR
HAVE_SRC = SRC.is_dir()


@unittest.skipUnless(HAVE_SRC, "tour source not present")
class TestTour3d(unittest.TestCase):
    def test_build_writes_valid_artifacts(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            summary = tour3d.build_acropolis(d)
            print("build_acropolis summary:", summary)
            out = Path(d)

            gltf = json.loads((out / "acropolis.gltf").read_text())
            self.assertEqual(gltf["asset"]["version"], "2.0")
            self.assertTrue(gltf["meshes"])
            self.assertTrue((out / "acropolis.bin").exists())

            hotspots = json.loads((out / "acropolis.hotspots.json").read_text())
            self.assertTrue(hotspots)

            scene = json.loads((out / "acropolis.scene.json").read_text())
            self.assertIn("nodes", scene)
            self.assertIn("lights", scene)
            self.assertTrue(scene["lights"])

            # Corrected reality: build_acropolis is scoped to the SINGLE EIT
            # container holding /acr.x (the Acropolis tour), not all 7 tours
            # under CONTENT/WORLD/7015/. Acropolis-only magnitudes:
            #   tri_meshes ~1542 (from acr.x alone -- NOT ~19585 merged)
            #   point_clouds == 6 (7 .3cl files minus wordcld.3cl, skipped)
            #   lights ~71 (from acr.3lt alone -- NOT ~1114 merged)
            #   hotspots from this tour's own .3sc scripts only
            self.assertGreater(summary["tri_meshes"], 1000)
            self.assertLess(summary["tri_meshes"], 3000)
            self.assertEqual(summary["point_clouds"], 6)
            self.assertGreater(summary["points"], 0)
            self.assertGreater(summary["vertices"], 0)
            self.assertGreater(summary["lights"], 0)
            self.assertLess(summary["lights"], 200)
            self.assertGreater(summary["hotspots"], 0)
            self.assertIn("wordcld.3cl", summary["skipped"])

            # glTF must contain both a POINTS primitive (mode 0, COLOR_0, no
            # indices) and a TRIANGLES primitive (has indices).
            has_points = False
            has_triangles = False
            for mesh in gltf["meshes"]:
                for prim in mesh["primitives"]:
                    if prim.get("mode") == 0:
                        has_points = True
                        self.assertIn("COLOR_0", prim["attributes"])
                        self.assertNotIn("indices", prim)
                    elif "indices" in prim:
                        has_triangles = True
            self.assertTrue(has_points, "expected at least one POINTS primitive")
            self.assertTrue(has_triangles, "expected at least one TRIANGLES primitive")

    def test_meshes_to_gltf_accessor_bounds_are_valid(self):
        from strata_akc_dump import ir3d

        tri = ir3d.Mesh(name="tri", vertices=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
                         faces=[[0, 1, 2]])
        cloud = ir3d.Mesh(name="cloud", vertices=[(0.0, 0.0, 0.0), (2.0, 2.0, 2.0)], faces=[],
                           colors=[(255, 0, 0), (0, 255, 0)])

        gltf, buf = tour3d.meshes_to_gltf([tri, cloud])

        self.assertEqual(gltf["asset"]["version"], "2.0")
        self.assertEqual(len(gltf["meshes"]), 2)

        tri_prim = gltf["meshes"][0]["primitives"][0]
        self.assertIn("indices", tri_prim)
        self.assertNotIn("mode", tri_prim)  # default (4) omitted is fine

        cloud_prim = gltf["meshes"][1]["primitives"][0]
        self.assertEqual(cloud_prim["mode"], 0)
        self.assertIn("COLOR_0", cloud_prim["attributes"])
        self.assertNotIn("indices", cloud_prim)

        # Every accessor's bufferView + byteOffset + byteLength must fit inside buf.
        for acc in gltf["accessors"]:
            bv = gltf["bufferViews"][acc["bufferView"]]
            self.assertLessEqual(bv["byteOffset"] + bv["byteLength"], len(buf))
            self.assertIn("min", acc) if acc["type"] == "VEC3" and acc is gltf["accessors"][0] else None

        pos_acc = gltf["accessors"][0]
        self.assertIn("min", pos_acc)
        self.assertIn("max", pos_acc)


if __name__ == "__main__":
    unittest.main()
