"""Offline validation of emitted 3DVT artifacts: invariants + headless snapshots.

Validates the deliverables produced by `tour3d.build_acropolis`:
`acropolis.gltf` / `acropolis.bin` / `acropolis.scene.json` /
`acropolis.hotspots.json`.

The emitted glTF mixes two kinds of primitives (see `tour3d.meshes_to_gltf`):
  * TRIANGLE meshes (from `.x` via dxrm.parse_x) -- indexed, `mode` key is
    OMITTED (glTF default is 4/TRIANGLES).
  * POINT clouds (from `.3cl` statues via threedvt.decode_3cl) -- `mode: 0`,
    a `COLOR_0` attribute, and NO `indices` (points are legitimately
    un-indexed; this is not a defect).

`check_invariants` must not flag point primitives for missing indices.
"""
from __future__ import annotations

import json
from pathlib import Path

_MODE_POINTS = 0


def check_invariants(out_dir) -> list:
    out = Path(out_dir)
    v: list = []

    gltf_path = out / "acropolis.gltf"
    bin_path = out / "acropolis.bin"
    scene_path = out / "acropolis.scene.json"
    hotspots_path = out / "acropolis.hotspots.json"

    gltf = json.loads(gltf_path.read_text())
    binlen = bin_path.stat().st_size

    # Every bufferView must fit inside the actual .bin file.
    for i, bv in enumerate(gltf.get("bufferViews", [])):
        end = bv["byteOffset"] + bv["byteLength"]
        if end > binlen:
            v.append(
                f"bufferView {i} exceeds buffer "
                f"({bv['byteOffset']}+{bv['byteLength']}={end} > {binlen})"
            )

    accs = gltf.get("accessors", [])

    for mesh in gltf.get("meshes", []):
        name = mesh.get("name")
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})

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
                # Triangle primitive: must have a non-empty index accessor.
                if "indices" not in prim:
                    v.append(f"mesh {name} triangle primitive missing indices")
                else:
                    idx_acc = accs[prim["indices"]]
                    if idx_acc.get("count", 0) <= 0:
                        v.append(f"mesh {name} has empty index accessor")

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

    lights = scene.get("lights")
    if not lights:
        v.append("scene.json missing or empty 'lights'")

    return v


def render_snapshots(out_dir) -> list:
    """Best-effort headless render of `acropolis.gltf` to a few PNG viewpoints.

    Non-fatal: if `trimesh` or offscreen GL is unavailable (common on
    headless macOS), writes `snapshots/SNAPSHOTS_UNAVAILABLE.txt` explaining
    the fallback and returns `[]`. Invariants (`check_invariants`) are the
    hard gate for this task; the glTF can always be eyeballed in any
    external glTF viewer.
    """
    out = Path(out_dir)
    snaps = out / "snapshots"
    snaps.mkdir(parents=True, exist_ok=True)

    try:
        import trimesh  # dev-only dependency, optional

        scene = trimesh.load(str(out / "acropolis.gltf"), force="scene")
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
            "are the hard gate; eyeball acropolis.gltf in any external glTF "
            "viewer (e.g. https://gltf-viewer.donmccurdy.com/ or Blender).\n"
        )
        return []
