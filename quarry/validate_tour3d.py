"""Offline validation of emitted 3DVT artifacts: invariants + headless snapshots.

Validates the deliverables produced by `tour3d.build_tour`/`build_all`/
`build_acropolis`: `<tour>.gltf` / `<tour>.bin` / `<tour>.scene.json` /
`<tour>.hotspots.json`. The tour's basename is auto-discovered from the
single `.gltf` file present in `out_dir` (each tour writes its own isolated
output subdirectory -- see `tour3d.build_all`), so this module makes no
assumption about which of the 7 tours (or `acropolis`, the legacy
Acropolis-only filename stem) it is validating.

The emitted glTF mixes two kinds of primitives (see `tour3d.meshes_to_gltf`):
  * TRIANGLE meshes (from `.x` via dxrm.parse_x, or `.3wm` via
    threedvt.decode_3wm) -- indexed, `mode` key is OMITTED (glTF default is
    4/TRIANGLES). `.x` meshes are split one-primitive-per-face-material,
    each referencing an unlit glTF material (KHR_materials_unlit +
    baseColorFactor); `.3wm` meshes carry no materials and stay
    POSITION-only.
  * POINT clouds (from `.3cl` statues via threedvt.decode_3cl) -- `mode: 0`,
    a `COLOR_0` attribute, and NO `indices` (points are legitimately
    un-indexed; this is not a defect).

`check_invariants` must not flag point primitives for missing indices.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

_MODE_POINTS = 0
_COMPONENT_TYPE_U16 = 5123
_COMPONENT_TYPE_U32 = 5125
_INDEX_STRUCT_FMT = {_COMPONENT_TYPE_U16: ("H", 2), _COMPONENT_TYPE_U32: ("I", 4)}


def _find_basename(out: Path) -> str:
    """Discover the tour's basename from the single `.gltf` file in `out_dir`.

    Every tour (`acr`, `rom`, `bea`, `per`, `col`, `abu`, `azuchi`, or the
    legacy `acropolis` stem) writes exactly one `<basename>.gltf` per output
    directory (see `tour3d.build_tour`/`build_all` -- each tour gets its own
    isolated subdirectory, never merged). Auto-discovering the basename here
    (rather than hardcoding `acropolis`) is what makes this validator
    tour-agnostic.
    """
    gltfs = sorted(out.glob("*.gltf"))
    if len(gltfs) != 1:
        raise LookupError(
            f"expected exactly one .gltf in {out}, found {len(gltfs)}: {gltfs}"
        )
    return gltfs[0].stem


def check_invariants(out_dir) -> list:
    out = Path(out_dir)
    v: list = []

    basename = _find_basename(out)
    gltf_path = out / f"{basename}.gltf"
    bin_path = out / f"{basename}.bin"
    scene_path = out / f"{basename}.scene.json"
    hotspots_path = out / f"{basename}.hotspots.json"

    gltf = json.loads(gltf_path.read_text())
    binbuf = bin_path.read_bytes()
    binlen = len(binbuf)

    # Every bufferView must fit inside the actual .bin file.
    for i, bv in enumerate(gltf.get("bufferViews", [])):
        end = bv["byteOffset"] + bv["byteLength"]
        if end > binlen:
            v.append(
                f"bufferView {i} exceeds buffer "
                f"({bv['byteOffset']}+{bv['byteLength']}={end} > {binlen})"
            )

    accs = gltf.get("accessors", [])

    materials = gltf.get("materials", [])
    textures = gltf.get("textures", [])
    images = gltf.get("images", [])
    if materials:
        # `.x` materials are emitted as unlit (KHR_materials_unlit); the
        # extension must be declared or strict loaders will reject the file.
        if "KHR_materials_unlit" not in gltf.get("extensionsUsed", []):
            v.append("materials present but KHR_materials_unlit not in extensionsUsed")
        for i, mat in enumerate(materials):
            pbr = mat.get("pbrMetallicRoughness", {})
            factor = pbr.get("baseColorFactor")
            if (not isinstance(factor, list) or len(factor) != 4
                    or any(not 0.0 <= c <= 1.0 for c in factor)):
                v.append(f"material {i} ({mat.get('name')}) has invalid baseColorFactor {factor!r}")
            tex_info = pbr.get("baseColorTexture")
            if tex_info is not None and not 0 <= tex_info.get("index", -1) < len(textures):
                v.append(f"material {i} ({mat.get('name')}) baseColorTexture index out of range")
    for i, tex in enumerate(textures):
        if not 0 <= tex.get("source", -1) < len(images):
            v.append(f"texture {i} source out of range")
    for i, img in enumerate(images):
        # Images must be embedded (bufferView), never external URIs -- the
        # deliverable is a self-contained gltf+bin pair (packed to GLB
        # downstream); bufferView bounds are covered by the global check.
        if "bufferView" not in img:
            v.append(f"image {i} ({img.get('name')}) is not embedded via bufferView")

    for mesh in gltf.get("meshes", []):
        name = mesh.get("name")
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})

            if "material" in prim and not 0 <= prim["material"] < len(materials):
                v.append(f"mesh {name} primitive references material {prim['material']} out of range")

            if "POSITION" not in attrs:
                v.append(f"mesh {name} primitive missing POSITION attribute")
                continue

            pos = accs[attrs["POSITION"]]
            if pos.get("type") != "VEC3":
                v.append(f"mesh {name} POSITION accessor is not VEC3")
            if "min" not in pos or "max" not in pos:
                v.append(f"mesh {name} POSITION accessor missing min/max")
            nverts = pos.get("count", 0)
            if nverts <= 0:
                v.append(f"mesh {name} has zero vertices")

            if "TEXCOORD_0" in attrs:
                uv = accs[attrs["TEXCOORD_0"]]
                if uv.get("type") != "VEC2" or uv.get("componentType") != 5126:
                    v.append(f"mesh {name} TEXCOORD_0 accessor is not VEC2 FLOAT")
                if uv.get("count") != nverts:
                    v.append(
                        f"mesh {name} TEXCOORD_0 count ({uv.get('count')}) "
                        f"!= POSITION count ({nverts})"
                    )

            mode = prim.get("mode", 4)  # glTF default mode is 4 (TRIANGLES)

            if mode == _MODE_POINTS:
                # Point-cloud primitive: legitimately has no `indices`.
                if "indices" in prim:
                    v.append(f"mesh {name} is a POINTS primitive but has indices")
                if "COLOR_0" not in attrs:
                    v.append(f"mesh {name} POINTS primitive missing COLOR_0 attribute")
                else:
                    color = accs[attrs["COLOR_0"]]
                    if color.get("type") != "VEC3" or color.get("componentType") != 5126:
                        v.append(f"mesh {name} COLOR_0 accessor is not VEC3 FLOAT")
                    if color.get("count") != nverts:
                        v.append(
                            f"mesh {name} COLOR_0 count ({color.get('count')}) "
                            f"!= POSITION count ({nverts})"
                        )
            else:
                # Triangle primitive: must have a non-empty index accessor,
                # and every index value must actually address a vertex
                # within the paired POSITION accessor (catches decoders that
                # emit indices referencing a different/oversized vertex set).
                if "indices" not in prim:
                    v.append(f"mesh {name} triangle primitive missing indices")
                else:
                    idx_acc = accs[prim["indices"]]
                    idx_count = idx_acc.get("count", 0)
                    if idx_count <= 0:
                        v.append(f"mesh {name} has empty index accessor")
                    else:
                        bv = gltf["bufferViews"][idx_acc["bufferView"]]
                        comp_type = idx_acc.get("componentType")
                        fmt_info = _INDEX_STRUCT_FMT.get(comp_type)
                        if fmt_info is None:
                            v.append(
                                f"mesh {name} index accessor has unsupported "
                                f"componentType {comp_type}"
                            )
                        else:
                            fmt_char, size = fmt_info
                            off = bv["byteOffset"]
                            raw = binbuf[off : off + idx_count * size]
                            indices = struct.unpack(f"<{idx_count}{fmt_char}", raw)
                            if max(indices) >= nverts:
                                v.append(f"{name} prim has index >= vertex count")

    hotspots = json.loads(hotspots_path.read_text())
    for h in hotspots:
        anchor = h.get("anchor")
        if not isinstance(anchor, (list, tuple)) or len(anchor) != 4:
            v.append(f"hotspot {h.get('id')} anchor not a 4-tuple: {anchor!r}")

    scene = json.loads(scene_path.read_text())
    for n in scene.get("nodes", []):
        transform = n.get("transform")
        if not isinstance(transform, (list, tuple)) or len(transform) != 16:
            v.append(f"node {n.get('name')} transform not 16 floats")

    # NOTE: we intentionally do NOT hard-fail on empty/missing 'lights'.
    # The original Acropolis-only validator required non-empty lights, but
    # across the full 7-tour corpus a `.3lt` file legitimately encodes zero,
    # few, or many lights per tour (light count is a property of each
    # source EIT container's authored scene, not a correctness signal) --
    # see the P2-C per-tour summary (`acr`=71, `rom`=105, ... all vary
    # widely). Instead, treat 'lights' as a structural check: IF present,
    # each entry must have the expected shape (name/position/color); a
    # missing key is a real defect but a short/empty list is not.
    lights = scene.get("lights", [])
    if lights:
        for i, light in enumerate(lights):
            if "name" not in light:
                v.append(f"light {i} missing 'name'")
            if "position" not in light:
                v.append(f"light {i} missing 'position'")
            if "color" not in light:
                v.append(f"light {i} missing 'color'")

    return v


def render_snapshots(out_dir) -> list:
    """Best-effort headless render of `<basename>.gltf` to a few PNG viewpoints.

    The basename is auto-discovered the same way `check_invariants` does
    (see `_find_basename`), so this works for any of the 7 tours or the
    legacy `acropolis` stem.

    Non-fatal: if `trimesh` or offscreen GL is unavailable (common on
    headless macOS), writes `snapshots/SNAPSHOTS_UNAVAILABLE.txt` explaining
    the fallback and returns `[]`. Invariants (`check_invariants`) are the
    hard gate for this task; the glTF can always be eyeballed in any
    external glTF viewer.
    """
    out = Path(out_dir)
    snaps = out / "snapshots"
    snaps.mkdir(parents=True, exist_ok=True)
    basename = _find_basename(out)

    try:
        import trimesh  # dev-only dependency, optional

        scene = trimesh.load(str(out / f"{basename}.gltf"), force="scene")
        written: list = []
        for angle in (0, 90, 180, 270):
            png = snaps / f"view_{angle:03d}.png"
            data = scene.save_image(resolution=(1024, 768))
            png.write_bytes(data)
            written.append(png)
        return written
    except Exception as exc:  # offscreen GL or trimesh unavailable -- acceptable fallback
        (snaps / "SNAPSHOTS_UNAVAILABLE.txt").write_text(
            "headless render unavailable: "
            f"{type(exc).__name__}: {exc}\n\n"
            "Fallback per spec: invariants (validate_tour3d.check_invariants) "
            f"are the hard gate; eyeball {basename}.gltf in any external glTF "
            "viewer (e.g. https://gltf-viewer.donmccurdy.com/ or Blender).\n"
        )
        return []
