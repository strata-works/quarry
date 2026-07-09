"""Assemble decoded Acropolis 3DVT IR into glTF 2.0 + scene/hotspot JSON.

Consumes `strata_akc_dump`'s Task 5-7 decoders (`dxrm.parse_x` for the `.x`
triangle mesh, `threedvt.decode_3cl` for point-cloud statues, `decode_3lt`
for lights, `parse_3sc` for hotspots + point-cloud placement scale) and
writes a minimal, dependency-free glTF 2.0 buffer/JSON pair plus companion
`scene.json`/`hotspots.json` sidecars.

Two geometry kinds land in the SAME glTF buffer:
  * triangle meshes (`.x`, via `dxrm.parse_x`) -- `mesh.faces` non-empty,
    emitted as an indexed TRIANGLES primitive (mode 4, the glTF default).
  * point clouds (`.3cl`, via `threedvt.decode_3cl`) -- `mesh.faces` is
    ALWAYS empty (that's the point-cloud convention documented on
    `ir3d.Mesh`); emitted as an un-indexed POINTS primitive (mode 0) with a
    float `COLOR_0` accessor carrying `mesh.colors` normalized to [0, 1].

`.3cl` point clouds sit at the model origin: `.3sc` CLOUDSCALED entries give
a uniform model->world *scale* per cloud (applied here), but no translation
or rotation is recoverable from the corpus, so placed clouds are not
positioned relative to the rest of the scene -- only correctly sized.
"""
from __future__ import annotations

import json
import logging
import struct
from pathlib import Path

from strata_akc_dump import dxrm
from strata_akc_dump import ir3d
from strata_akc_dump import threedvt as t3
from strata_akc_dump import tour_fixtures as tf

logger = logging.getLogger(__name__)

_COMPONENT_TYPE_FLOAT = 5126
_COMPONENT_TYPE_U32 = 5125
_TARGET_ARRAY_BUFFER = 34962
_TARGET_ELEMENT_ARRAY_BUFFER = 34963
_MODE_POINTS = 0
_MODE_TRIANGLES = 4


def _pad4(buf: bytearray) -> None:
    """Pad `buf` to a 4-byte boundary (glTV buffer views must stay aligned)."""
    while len(buf) % 4:
        buf += b"\x00"


def _is_point_cloud(mesh: ir3d.Mesh) -> bool:
    return bool(mesh.vertices) and not mesh.faces


def _triangulate(faces: list) -> list:
    """Fan-triangulate each (possibly n-gon) face into a flat u32 index list."""
    idx = []
    for f in faces:
        for k in range(1, len(f) - 1):
            idx += [f[0], f[k], f[k + 1]]
    return idx


def _add_position_accessor(buf: bytearray, bufferviews: list, accessors: list, vertices: list) -> int:
    _pad4(buf)
    off = len(buf)
    for v in vertices:
        buf += struct.pack("<3f", float(v[0]), float(v[1]), float(v[2]))
    length = len(buf) - off
    bv = len(bufferviews)
    bufferviews.append({"buffer": 0, "byteOffset": off, "byteLength": length, "target": _TARGET_ARRAY_BUFFER})
    mins = [min(v[i] for v in vertices) for i in range(3)]
    maxs = [max(v[i] for v in vertices) for i in range(3)]
    acc = len(accessors)
    accessors.append({
        "bufferView": bv, "componentType": _COMPONENT_TYPE_FLOAT, "count": len(vertices),
        "type": "VEC3", "min": mins, "max": maxs,
    })
    return acc


def _add_color_accessor(buf: bytearray, bufferviews: list, accessors: list, colors: list) -> int:
    _pad4(buf)
    off = len(buf)
    for r, g, b in colors:
        buf += struct.pack("<3f", r / 255.0, g / 255.0, b / 255.0)
    length = len(buf) - off
    bv = len(bufferviews)
    bufferviews.append({"buffer": 0, "byteOffset": off, "byteLength": length, "target": _TARGET_ARRAY_BUFFER})
    acc = len(accessors)
    accessors.append({"bufferView": bv, "componentType": _COMPONENT_TYPE_FLOAT, "count": len(colors), "type": "VEC3"})
    return acc


def _add_index_accessor(buf: bytearray, bufferviews: list, accessors: list, indices: list) -> int:
    _pad4(buf)
    off = len(buf)
    for i in indices:
        buf += struct.pack("<I", i)
    length = len(buf) - off
    bv = len(bufferviews)
    bufferviews.append({"buffer": 0, "byteOffset": off, "byteLength": length, "target": _TARGET_ELEMENT_ARRAY_BUFFER})
    acc = len(accessors)
    accessors.append({"bufferView": bv, "componentType": _COMPONENT_TYPE_U32, "count": len(indices), "type": "SCALAR"})
    return acc


def meshes_to_gltf(meshes: list) -> tuple[dict, bytes]:
    """Build a glTF 2.0 JSON document + binary buffer from mixed IR meshes.

    Triangle meshes (`.faces` non-empty) become indexed TRIANGLES primitives.
    Point clouds (`.faces` empty, per the `ir3d.Mesh` convention) become
    un-indexed POINTS primitives (mode 0) carrying a `COLOR_0` attribute.
    Both kinds share one buffer/bufferView/accessor list, 4-byte aligned.
    """
    buf = bytearray()
    accessors: list = []
    bufferviews: list = []
    gltf_meshes: list = []

    for m in meshes:
        if not m.vertices:
            continue
        pos_acc = _add_position_accessor(buf, bufferviews, accessors, m.vertices)

        if _is_point_cloud(m):
            attributes = {"POSITION": pos_acc}
            if m.colors:
                attributes["COLOR_0"] = _add_color_accessor(buf, bufferviews, accessors, m.colors)
            primitive = {"attributes": attributes, "mode": _MODE_POINTS}
        else:
            idx = _triangulate(m.faces)
            idx_acc = _add_index_accessor(buf, bufferviews, accessors, idx)
            primitive = {"attributes": {"POSITION": pos_acc}, "indices": idx_acc}

        gltf_meshes.append({"name": m.name, "primitives": [primitive]})

    gltf = {
        "asset": {"version": "2.0", "generator": "strata-3dvt-tour3d"},
        "buffers": [{"byteLength": len(buf), "uri": ""}],
        "bufferViews": bufferviews,
        "accessors": accessors,
        "meshes": gltf_meshes,
        "nodes": [{"mesh": i, "name": gm["name"]} for i, gm in enumerate(gltf_meshes)],
        "scenes": [{"nodes": list(range(len(gltf_meshes)))}],
        "scene": 0,
    }
    return gltf, bytes(buf)


def _find_acropolis_container(inv: dict) -> str:
    """Find the single EIT container holding `/acr.x` -- the Acropolis tour.

    `tf.inventory()` indexes inner filenames -> {"container", "size", "ext"}
    across every `.EIT` under `CONTENT/WORLD/7015/` (Acropolis, Rome,
    Persepolis, Colosseum, Abu Simbel, Azuchi Castle...). Only the Acropolis
    container has an `/acr.x` triangle mesh, so that's the discriminator.
    """
    for name, meta in inv.items():
        if name.lower() == "/acr.x":
            return meta["container"]
    raise LookupError("no EIT container with /acr.x found -- Acropolis tour missing from inventory")


def _all_containers(inv: dict) -> list:
    """Every distinct EIT container path referenced in the inventory, sorted."""
    return sorted({meta["container"] for meta in inv.values()})


def _load_container(container: str) -> dict:
    """Load every inner file from a single EIT container."""
    return dict(tf.iter_tour_files(container))


def _cloud_filename(inner_name: str) -> str:
    """`/carytid.3cl` -> `carytid.3cl` (match `.3sc` CLOUDSCALED entries, which
    reference clouds without the leading container-root slash)."""
    return inner_name.rsplit("/", 1)[-1]


def _tour_name(data: dict) -> str:
    """Derive the tour code from the container's single `.x` file's base name.

    e.g. `/acr.x` -> `acr`, `/rom.x` -> `rom`, `/azuchi.x` -> `azuchi`. Every
    container in the corpus has exactly one `.x` file (P2-B).
    """
    x_names = sorted(n for n in data if n.lower().endswith(".x"))
    if not x_names:
        raise LookupError("container has no .x file -- cannot derive tour name")
    return _cloud_filename(x_names[0]).rsplit(".", 1)[0].lower()


def _assemble_tour(data: dict) -> dict:
    """Decode every inner file of ONE already-loaded EIT container into IR.

    Shared by `build_tour`/`build_acropolis`/`build_all` so the per-format
    decode + skip/log conventions live in exactly one place.

    Returns `{"tour", "tri_meshes", "point_clouds", "wm_exact", "wm_scan",
    "nodes", "lights", "hotspots", "placements", "skipped"}` -- IR objects,
    not yet serialized to glTF/JSON.
    """
    tour = _tour_name(data)

    # -- .3sc: aggregate hotspots + CLOUDSCALED placements over this container's scripts.
    # Skip files with malformed assignments (e.g. `rom`'s lhfuncs.3sc and
    # setText.3sc have an ANCHORPOINT using `:` instead of `,` as a
    # separator) rather than failing the whole tour.
    hotspots: list = []
    placements: list = []
    skipped: list = []
    for name in sorted(n for n in data if n.lower().endswith(".3sc")):
        fname = _cloud_filename(name)
        try:
            parsed = t3.parse_3sc(data[name])
        except ValueError as exc:
            logger.warning("skipping %s: %s", fname, exc)
            skipped.append(fname)
            continue
        hotspots += parsed["hotspots"]
        placements += parsed["placements"]

    scale_by_cloud: dict = {}
    for p in placements:
        scale_by_cloud.setdefault(p["cloud"], p["scale"])

    # -- .x: triangle meshes (base geometry).
    tri_meshes: list = []
    for name in sorted(n for n in data if n.lower().endswith(".x")):
        tri_meshes += dxrm.parse_x(data[name])

    # -- .3wm: world-mesh triangle meshes (one per floor/level/stair); skip
    # degenerate files (e.g. STAIR5.3WM) rather than failing the whole tour.
    wm_exact = 0
    wm_scan = 0
    for name in sorted(n for n in data if n.lower().endswith(".3wm")):
        fname = _cloud_filename(name)
        try:
            mesh, mode = t3.decode_3wm(data[name])
        except ValueError as exc:
            logger.warning("skipping %s: %s", fname, exc)
            skipped.append(fname)
            continue
        mesh.name = fname
        tri_meshes.append(mesh)
        if mode == "exact":
            wm_exact += 1
        elif mode == "scan":
            wm_scan += 1

    # -- .3cl: point-cloud statues; skip files that fail to decode (e.g. wordcld.3cl).
    point_clouds: list = []
    for name in sorted(n for n in data if n.lower().endswith(".3cl")):
        try:
            clouds = t3.decode_3cl(data[name])
        except ValueError as exc:
            fname = _cloud_filename(name)
            logger.warning("skipping %s: %s", fname, exc)
            skipped.append(fname)
            continue
        scale = scale_by_cloud.get(_cloud_filename(name), 1.0)
        for cloud in clouds:
            if scale != 1.0:
                cloud.vertices = [(x * scale, y * scale, z * scale) for x, y, z in cloud.vertices]
            cloud.name = _cloud_filename(name)
            point_clouds.append(cloud)

    # -- .3lt: lights (+ placement-echo nodes, no geometry).
    nodes: list = []
    lights: list = []
    for name in sorted(n for n in data if n.lower().endswith(".3lt")):
        n3, l3 = t3.decode_3lt(data[name])
        nodes += n3
        lights += l3

    return {
        "tour": tour,
        "tri_meshes": tri_meshes,
        "point_clouds": point_clouds,
        "wm_exact": wm_exact,
        "wm_scan": wm_scan,
        "nodes": nodes,
        "lights": lights,
        "hotspots": hotspots,
        "placements": placements,
        "skipped": skipped,
    }


def _write_tour_artifacts(out_dir, tour: str, assembled: dict) -> dict:
    """Serialize one assembled tour's IR to `<out_dir>/<tour>.{gltf,bin,scene.json,hotspots.json}`.

    Returns the public summary dict (see `build_tour`).
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    tri_meshes = assembled["tri_meshes"]
    point_clouds = assembled["point_clouds"]
    nodes = assembled["nodes"]
    lights = assembled["lights"]
    hotspots = assembled["hotspots"]
    placements = assembled["placements"]

    meshes = tri_meshes + point_clouds
    gltf, binbuf = meshes_to_gltf(meshes)
    gltf["buffers"][0]["uri"] = f"{tour}.bin"

    (out / f"{tour}.gltf").write_text(json.dumps(gltf, indent=2))
    (out / f"{tour}.bin").write_bytes(binbuf)
    (out / f"{tour}.scene.json").write_text(json.dumps({
        "nodes": [{"name": n.name, "transform": n.transform} for n in nodes],
        "lights": [{"name": l.name, "position": l.position, "color": l.color} for l in lights],
        "cloud_placements": placements,
    }, indent=2))
    (out / f"{tour}.hotspots.json").write_text(json.dumps([
        {"id": h.id, "text": h.text, "anchor": h.anchor, "icon": h.icon, "macros": h.macros}
        for h in hotspots
    ], indent=2))

    return {
        "tour": tour,
        "tri_meshes": len(tri_meshes),
        "point_clouds": len(point_clouds),
        "wm_meshes": assembled["wm_exact"] + assembled["wm_scan"],
        "wm_exact": assembled["wm_exact"],
        "wm_scan": assembled["wm_scan"],
        "vertices": sum(len(m.vertices) for m in tri_meshes),
        "points": sum(len(m.vertices) for m in point_clouds),
        "lights": len(lights),
        "hotspots": len(hotspots),
        "skipped": assembled["skipped"],
    }


def build_tour(container_path, out_dir) -> dict:
    """Decode ONE EIT container (one 3DVT tour) and emit its glTF deliverable.

    The tour code is derived from the container's single `.x` file's base
    name (e.g. `/rom.x` -> `rom`). Writes `<tour>.gltf`, `<tour>.bin`,
    `<tour>.scene.json` (`{nodes, lights, cloud_placements}`), and
    `<tour>.hotspots.json` (`[{id, text, anchor, icon, macros}]`) into
    `out_dir`.

    Returns a summary dict: `{"tour", "tri_meshes", "point_clouds",
    "wm_meshes", "wm_exact", "wm_scan", "vertices", "points", "lights",
    "hotspots", "skipped"}` -- `skipped` lists inner filenames (`.3cl`
    and/or `.3wm`) that failed to decode and were dropped.
    """
    data = _load_container(container_path)
    assembled = _assemble_tour(data)
    return _write_tour_artifacts(out_dir, assembled["tour"], assembled)


def build_all(out_root) -> dict:
    """Decode every EIT container under `tf.TOUR_7015_DIR` (all 7 tours).

    Writes each tour's deliverables into its own `<out_root>/<tour>/`
    subdirectory (fully isolated -- no cross-container merging). Returns
    `{tour: summary}` for all 7 tours (see `build_tour` for the summary shape).
    """
    out_root = Path(out_root)
    inv = tf.inventory()
    summaries: dict = {}
    for container in _all_containers(inv):
        data = _load_container(container)
        assembled = _assemble_tour(data)
        tour = assembled["tour"]
        summaries[tour] = _write_tour_artifacts(out_root / tour, tour, assembled)
    return summaries


def build_acropolis(out_dir) -> dict:
    """Decode the Acropolis EIT container (identified by its `/acr.x` mesh)
    and emit the glTF deliverable.

    `CONTENT/WORLD/7015/` holds 7 sibling `.EIT` containers, each a
    DIFFERENT 3D Virtual Tour (Acropolis, Rome, Persepolis, Colosseum, Abu
    Simbel, Azuchi Castle...). Only the one containing `/acr.x` is the
    Acropolis; this function loads that single container's inner files and
    does NOT merge data across containers.

    Thin wrapper sharing `build_tour`'s assembly/serialization helpers
    (`_assemble_tour` + `_write_tour_artifacts`) for backward compatibility
    -- writes `acropolis.gltf` (not `acr.gltf`) to match the
    pre-generalization filenames that existing tests/tools depend on.

    Returns a summary dict (see `build_tour`); note this now ALSO includes
    `acr.3wm` as a triangle mesh (previously `.3wm` was not decoded at all),
    which slightly raises `tri_meshes`/`vertices` versus the pre-P2-C
    Acropolis-only build. `point_clouds`, `lights`, and `hotspots` are
    unaffected.
    """
    inv = tf.inventory()
    container = _find_acropolis_container(inv)
    data = _load_container(container)
    assembled = _assemble_tour(data)
    assert assembled["tour"] == "acr"
    return _write_tour_artifacts(out_dir, "acropolis", assembled)
