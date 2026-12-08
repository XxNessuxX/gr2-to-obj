# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Convert .GR2 files to OBJ + MTL + PNG folders.

One folder per model under the output root::

    gr2_to_obj/
        startgate/
            startgate.obj
            startgate.mtl
            gate1.png
            ...

Animation-only files (no meshes) get a folder with a header-only OBJ
and a NOTE.txt explaining there is nothing to export.
"""

import ntpath
import os

from . import igc as igc_mod
from .model import project_file, resolve_material_texture, texture_entries
from .objwriter import png_name_for, write_mtl, write_obj
from .reader import Gr2Error, read_gr2_raw

__all__ = ["convert_file", "convert_many", "expand_inputs", "ConversionResult"]


class ConversionResult:
    def __init__(self, name):
        self.name = name
        self.ok = False
        self.error = None
        self.meshes = 0
        self.vertices = 0
        self.triangles = 0
        self.textures = 0
        self.textures_missing = []
        self.animation_only = False
        self.out_dir = None


def _texture_lookup(entries):
    """Embedded textures keyed by lowercase basename of FromFileName.

    Exact matches only: fence_grid must never resolve to fence_grid2.
    """
    lookup = {}
    for entry in entries:
        base = ntpath.basename(entry["from_file_name"] or "")
        lookup.setdefault(base.lower(), entry)
    return lookup


def convert_file(gr2_path, out_root, dll_path=None, decode_textures=True):
    """Convert one .GR2 file. Returns a ConversionResult."""
    name = os.path.splitext(os.path.basename(gr2_path))[0]
    result = ConversionResult(name)
    out_dir = os.path.join(out_root, name)
    result.out_dir = out_dir
    os.makedirs(out_dir, exist_ok=True)
    try:
        with open(gr2_path, "rb") as fh:
            raw = read_gr2_raw(fh.read())
    except (OSError, Gr2Error) as exc:
        result.error = str(exc)
        return result
    projected = project_file(raw["file_info"], raw["version"])
    entries = texture_entries(raw["file_info"])
    lookup = _texture_lookup(entries)

    # Resolve, per mesh and per index group, which material (and PNG)
    # the faces use. Groups index into the mesh's material bindings.
    materials_by_name = {}
    for mat in projected["materials"]:
        materials_by_name[mat.get("Name")] = mat
    group_materials = []
    mtl_materials = []  # (name, png_name or None), first-use order
    mtl_seen = set()

    def material_png(mat_name):
        if mat_name in mtl_seen:
            for m_name, m_png in mtl_materials:
                if m_name == mat_name:
                    return m_png
        mat = materials_by_name.get(mat_name)
        tex = resolve_material_texture(mat) if mat else None
        png = None
        if tex:
            entry = lookup.get(ntpath.basename(tex).lower())
            if entry is not None:
                png = png_name_for(entry["from_file_name"])
        mtl_materials.append((mat_name, png))
        mtl_seen.add(mat_name)
        return png

    for mesh in projected["meshes"]:
        if not (mesh["vertex"].get("position") or []):
            continue
        per_mesh = []
        for group in mesh["indices"]:
            mat_name = None
            idx = group["material_index"]
            bindings = mesh["material_bindings"]
            if 0 <= idx < len(bindings):
                mat_name = bindings[idx]["material"]
            per_mesh.append(mat_name)
            if mat_name is not None:
                material_png(mat_name)
        group_materials.append(per_mesh)

    # Decode textures (skip gracefully when the DLL is missing).
    written_pngs = set()
    if decode_textures:
        for entry in entries:
            png_name = png_name_for(entry["from_file_name"])
            try:
                img = igc_mod.decode_texture_image(dll_path, entry)
            except Exception as exc:  # noqa: BLE001 - report, don't crash
                result.textures_missing.append((png_name, str(exc)))
                continue
            img.save(os.path.join(out_dir, png_name))
            written_pngs.add(png_name)
            result.textures += 1

    # Materials whose PNG could not be written lose their map_Kd.
    mtl_final = [
        (mat_name, png if png in written_pngs else None)
        for mat_name, png in mtl_materials
    ]

    obj_path = os.path.join(out_dir, name + ".obj")
    mtl_path = os.path.join(out_dir, name + ".mtl")
    if projected["meshes"] and any(
        m["vertex"].get("position") for m in projected["meshes"]
    ):
        meshes, verts, tris = write_obj(
            obj_path, projected, os.path.basename(gr2_path),
            name + ".mtl", group_materials,
        )
        write_mtl(mtl_path, mtl_final)
        result.meshes = meshes
        result.vertices = verts
        result.triangles = tris
    else:
        result.animation_only = True
        with open(obj_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(
                "# %s - converted from GR2 with gr2_to_obj\n"
                % os.path.basename(gr2_path)
            )
            fh.write("# source: %s\n" % projected["granny_file_source"])
        with open(os.path.join(out_dir, "NOTE.txt"), "w", encoding="utf-8") as fh:
            fh.write(
                "%s is an animation-only GR2 file: it has no meshes, "
                "so there is nothing to export as OBJ.\n" % name
            )
    result.ok = True
    return result


def _expand_glob(pattern):
    """Case-insensitive glob (Windows-style: *.GR2 matches *.gr2)."""
    directory, base = os.path.split(pattern)
    directory = directory or "."
    if not os.path.isdir(directory):
        return []
    import fnmatch

    wanted = base.lower()
    return sorted(
        os.path.join(directory, entry)
        for entry in os.listdir(directory)
        if fnmatch.fnmatch(entry.lower(), wanted)
    )


def expand_inputs(inputs):
    """Expand CLI inputs (files, folders, wildcards) into .GR2 paths."""
    found = []
    seen = set()
    for raw in inputs:
        if any(c in raw for c in "*?["):
            paths = _expand_glob(raw)
        else:
            paths = [raw]
        for path in paths:
            if not os.path.exists(path):
                # Case-insensitive fallback (Windows-style paths).
                directory, base = os.path.split(path)
                directory = directory or "."
                if os.path.isdir(directory):
                    for entry in os.listdir(directory):
                        if entry.lower() == base.lower():
                            path = os.path.join(directory, entry)
                            break
            if os.path.isdir(path):
                for entry in sorted(os.listdir(path)):
                    full = os.path.join(path, entry)
                    if (
                        os.path.isfile(full)
                        and entry.lower().endswith(".gr2")
                    ):
                        key = os.path.abspath(full).lower()
                        if key not in seen:
                            seen.add(key)
                            found.append(full)
            elif os.path.isfile(path) and path.lower().endswith(".gr2"):
                key = os.path.abspath(path).lower()
                if key not in seen:
                    seen.add(key)
                    found.append(path)
    return found


def convert_many(inputs, out_root, dll_path=None, decode_textures=True,
                 on_file=None):
    """Convert every expanded input. Returns a list of ConversionResults."""
    results = []
    for path in expand_inputs(inputs):
        result = convert_file(path, out_root, dll_path, decode_textures)
        results.append(result)
        if on_file is not None:
            on_file(path, result)
    return results
