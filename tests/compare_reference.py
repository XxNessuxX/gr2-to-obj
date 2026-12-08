# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Compare converted output against the reference OBJs and PNGs.

    python tests/compare_reference.py [--dll PATH] [--keep-out DIR]

Converts all 58 example files, then checks every OBJ's geometry
(meshes, vertices, UVs, normals, faces) line for line against
reference/obj/ and every PNG's pixels against reference/tex_png/.
The reference exporter writes no materials, so mtllib/usemtl lines
are not compared; the geometry must match exactly.

Exit code 0 when everything matches.
"""

import argparse
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from PIL import Image  # noqa: E402

from gr2_to_obj.convert import convert_many  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.join(ROOT, "work")
GR2_DIR = os.path.join(WORK, "gr2")
REF_DIR = os.path.join(WORK, "reference")
DEFAULT_DLL = os.path.join(WORK, "decoder", "granny2.dll")

GEOM_PREFIXES = ("v ", "vt ", "vn ", "f ", "o ", "g ")


def obj_geometry(path):
    with open(path, encoding="utf-8") as fh:
        return [ln.rstrip("\n") for ln in fh if ln.startswith(GEOM_PREFIXES)]


def png_pixels(path):
    img = Image.open(path)
    img.load()
    return img.size, img.mode, img.tobytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", default=DEFAULT_DLL)
    parser.add_argument("--gr2-dir", default=GR2_DIR)
    parser.add_argument("--ref-dir", default=REF_DIR)
    parser.add_argument("--keep-out", default=None,
                        help="keep the converted output in this folder")
    args = parser.parse_args()

    out_dir = args.keep_out or tempfile.mkdtemp(prefix="gr2_compare_")
    results = convert_many([args.gr2_dir], out_dir, args.dll)
    failed = [r for r in results if not r.ok]
    print("converted %d, failed %d" % (len(results) - len(failed), len(failed)))
    for r in failed:
        print("  FAILED %s: %s" % (r.name, r.error))

    obj_ok = obj_bad = 0
    obj_bad_files = []
    ref_obj_dir = os.path.join(args.ref_dir, "obj")
    for name in sorted(os.listdir(ref_obj_dir)):
        if not name.lower().endswith(".obj"):
            continue
        stem = os.path.splitext(name)[0]
        mine = os.path.join(out_dir, stem, stem + ".obj")
        if not os.path.isfile(mine):
            obj_bad += 1
            obj_bad_files.append((stem, "missing output OBJ"))
            continue
        if obj_geometry(os.path.join(ref_obj_dir, name)) == obj_geometry(mine):
            obj_ok += 1
        else:
            obj_bad += 1
            obj_bad_files.append((stem, "geometry differs"))
    print("OBJ geometry: %d match, %d differ" % (obj_ok, obj_bad))
    for stem, why in obj_bad_files:
        print("  OBJ MISMATCH %s: %s" % (stem, why))

    png_ok = png_bad = 0
    png_bad_files = []
    ref_png_dir = os.path.join(args.ref_dir, "tex_png")
    for name in sorted(os.listdir(ref_png_dir)):
        if not name.lower().endswith(".png") or "__" not in name:
            continue
        stem, tex = name.split("__", 1)
        mine = os.path.join(out_dir, stem, tex)
        if not os.path.isfile(mine):
            png_bad += 1
            png_bad_files.append((name, "missing output PNG"))
            continue
        if png_pixels(os.path.join(ref_png_dir, name)) == png_pixels(mine):
            png_ok += 1
        else:
            png_bad += 1
            png_bad_files.append((name, "pixels differ"))
    print("PNG pixels: %d match, %d differ" % (png_ok, png_bad))
    for name, why in png_bad_files:
        print("  PNG MISMATCH %s: %s" % (name, why))

    total_meshes = sum(r.meshes for r in results)
    total_verts = sum(r.vertices for r in results)
    total_tris = sum(r.triangles for r in results)
    total_pngs = sum(r.textures for r in results)
    anim_only = sum(1 for r in results if r.animation_only)
    print(
        "totals: %d files, %d meshes, %d vertices, %d triangles, "
        "%d PNGs, %d animation-only"
        % (
            len(results), total_meshes, total_verts, total_tris,
            total_pngs, anim_only,
        )
    )
    if args.keep_out:
        print("output kept in %s" % out_dir)
    else:
        shutil.rmtree(out_dir, ignore_errors=True)
    ok = not failed and obj_bad == 0 and png_bad == 0
    print("RESULT: %s" % ("ALL OK" if ok else "MISMATCHES FOUND"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
