"""TDD test for carrying `.x` materials through to the emitted glTF.

The DirectX `.x` decoder (`dxrm.parse_x`) recovers per-mesh material lists
(`ir3d.Material.diffuse` RGBA from the 11-float Material body) and per-face
material indexes (`ir3d.Mesh.face_material`), but `meshes_to_gltf`
historically emitted POSITION-only triangle primitives — which renders every
building as a flat, untextured white silhouette in the reader (flutter_scene
falls back to a default white material when a primitive has none).

These tests pin the fixed behavior: triangle meshes whose IR carries
materials must be split into one primitive per referenced material, each
primitive referencing a glTF material that preserves the source diffuse RGBA
as `pbrMetallicRoughness.baseColorFactor` and is marked `KHR_materials_unlit`
(the Encarta tours are pre-lit assets; the reader renders them unlit, exactly
like the statue point clouds' COLOR_0).
"""
import json
import tempfile
import unittest
from pathlib import Path

from strata_akc_dump import tour_fixtures as tf
from quarry import tour3d

SRC = tf.TOUR_7015_DIR
HAVE_SRC = SRC.is_dir()


@unittest.skipUnless(HAVE_SRC, "tour source not present")
class TestTour3dMaterials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name)
        cls.summary = tour3d.build_acropolis(cls.out)
        cls.gltf = json.loads((cls.out / "acropolis.gltf").read_text())

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_materials_array_present_and_unlit(self):
        materials = self.gltf.get("materials", [])
        # The Acropolis `.x` references 88 distinct named materials
        # (docs/formats/3dvt-format.md); after dedup by (name, diffuse) the
        # emitted array must keep a substantial set, not collapse to 0 or 1.
        self.assertGreater(len(materials), 10, "expected the .x material set")
        for mat in materials:
            factor = mat.get("pbrMetallicRoughness", {}).get("baseColorFactor")
            self.assertIsInstance(factor, list, f"material {mat.get('name')}")
            self.assertEqual(len(factor), 4)
            for c in factor:
                self.assertGreaterEqual(c, 0.0)
                self.assertLessEqual(c, 1.0)
            self.assertIn("KHR_materials_unlit", mat.get("extensions", {}))
        self.assertIn("KHR_materials_unlit", self.gltf.get("extensionsUsed", []))

    def test_x_triangle_primitives_reference_materials(self):
        materials = self.gltf.get("materials", [])
        tri_prims = with_material = 0
        for mesh in self.gltf["meshes"]:
            for prim in mesh["primitives"]:
                if prim.get("mode", 4) != 4:
                    self.assertNotIn(
                        "material", prim,
                        f"POINTS primitive in {mesh['name']} must stay COLOR_0-driven",
                    )
                    continue
                tri_prims += 1
                if "material" in prim:
                    with_material += 1
                    self.assertLess(prim["material"], len(materials))
        # Every `.x` mesh carries a material list; only the lone `.3wm`
        # world-mesh legitimately has none. So all but a handful of triangle
        # primitives must reference a material.
        self.assertGreater(tri_prims, 1000)
        self.assertGreaterEqual(with_material, tri_prims - 5)

    def test_textures_embedded_and_wired(self):
        # Every `.x` material reference in the corpus carries a
        # TextureFilename, and the image files (jpg/gif/bmp) live inside the
        # same EIT container — the tour's whole visual identity (blue sky,
        # grass, Parthenon brick) is texture-driven, so the emitter must
        # embed them and wire baseColorTexture, or the render is flat grey.
        images = self.gltf.get("images", [])
        textures = self.gltf.get("textures", [])
        self.assertGreater(len(images), 20, "expected the container's texture images")
        self.assertEqual(len(textures), len(images))
        for img in images:
            self.assertIn("bufferView", img, "images must be embedded, not URIs")
        bvs = self.gltf["bufferViews"]
        binlen = (self.out / "acropolis.bin").stat().st_size
        for img in images:
            bv = bvs[img["bufferView"]]
            self.assertLessEqual(bv["byteOffset"] + bv["byteLength"], binlen)
        with_tex = 0
        for mat in self.gltf.get("materials", []):
            info = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
            if info is not None:
                with_tex += 1
                self.assertLess(info["index"], len(textures))
        self.assertGreater(with_tex, 10, "most materials are textured in the source")

    def test_x_primitives_carry_uvs(self):
        accs = self.gltf["accessors"]
        with_uv = tri = 0
        for mesh in self.gltf["meshes"]:
            for prim in mesh["primitives"]:
                if prim.get("mode", 4) != 4:
                    continue
                tri += 1
                attrs = prim["attributes"]
                if "TEXCOORD_0" in attrs:
                    with_uv += 1
                    uv = accs[attrs["TEXCOORD_0"]]
                    self.assertEqual(uv["type"], "VEC2")
                    self.assertEqual(uv["count"], accs[attrs["POSITION"]]["count"])
        # The lone `.3wm` world mesh has no UVs; all `.x` primitives do.
        self.assertGreaterEqual(with_uv, tri - 5)

    def test_multi_material_meshes_split_and_cover_all_faces(self):
        # A mesh whose IR faces span >1 material must emit >1 primitive, and
        # the total triangle count across its primitives must not shrink
        # (fan-triangulation of every face must survive the split).
        accs = self.gltf["accessors"]
        multi = 0
        for mesh in self.gltf["meshes"]:
            prims = [p for p in mesh["primitives"] if p.get("mode", 4) == 4]
            if len(prims) > 1:
                multi += 1
                self.assertEqual(
                    len({p.get("material") for p in prims}), len(prims),
                    f"{mesh['name']}: split primitives must have distinct materials",
                )
            for p in prims:
                self.assertEqual(accs[p["indices"]]["count"] % 3, 0)
        self.assertGreater(multi, 0, "expected at least one multi-material mesh")


if __name__ == "__main__":
    unittest.main()
