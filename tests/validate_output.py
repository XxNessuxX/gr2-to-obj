# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Sanity checks over a converted output folder (no reference needed).

    python tests/validate_output.py [OUT_DIR]

Checks: 58 folders, one per model; every OBJ parses and its face
indices stay inside its vertex list; every MTL map_Kd points at a
PNG that exists; every PNG opens; animation-only folders have a
NOTE.txt; totals hit the known reference numbers (53 with meshes,
5 animation-only, 156 meshes, 24,987 vertices, 23,001 triangles,
92 PNGs).

Exit code 0 when everything checks out.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from PIL import Image  # noqa: E402

EXPECTED = {
    "files": 58,
    "with_meshes": 53,
    "animation_only": 5,
    "meshes": 156,
    "vertices": 24987,
    "triangles": 23001,
    "pngs": 92,
}


def parse_obj(path):
    verts = uvs = norms = 0
    faces = 0
    objects = 0
    bad = []
    with open(path, encoding="utf-8") as fh:
        for lineno, ln in enumerate(fh, 1):
            parts = ln.split()
            if not parts:
                continue
            tag = parts[0]
            if tag == "v":
                verts += 1
            elif tag == "vt":
                uvs += 1
            elif tag == "vn":
                norms += 1
            elif tag == "o":
                objects += 1
            elif tag == "f":
                faces += 1
                for corner in parts[1:]:
                    idx = corner.split("/")[0]
                    try:
                        vi = int(idx)
                    except ValueError:
                        bad.append((lineno, "bad face index %r" % idx))
                        continue
                    if vi < 1 or vi > verts:
                        bad.append((lineno, "face index %d out of range" % vi))
    return {
        "verts": verts, "uvs": uvs, "norms": norms, "faces": faces,
        "objects": objects, "bad": bad,
    }


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "gr2_to_obj"
    errors = []
    folders = sorted(
        d for d in os.listdir(out_dir)
        if os.path.isdir(os.path.join(out_dir, d))
    )
    total_meshes = total_verts = total_tris = total_pngs = 0
    with_meshes = anim_only = 0
    for folder in folders:
        folder_path = os.path.join(out_dir, folder)
        obj_path = os.path.join(folder_path, folder + ".obj")
        mtl_path = os.path.join(folder_path, folder + ".mtl")
        note_path = os.path.join(folder_path, "NOTE.txt")
        pngs = [f for f in os.listdir(folder_path) if f.lower().endswith(".png")]
        total_pngs += len(pngs)
        if not os.path.isfile(obj_path):
            errors.append("%s: missing %s.obj" % (folder, folder))
            continue
        info = parse_obj(obj_path)
        for lineno, msg in info["bad"]:
            errors.append("%s.obj:%d: %s" % (folder, lineno, msg))
        if info["faces"] == 0:
            anim_only += 1
            if not os.path.isfile(note_path):
                errors.append("%s: animation-only but no NOTE.txt" % folder)
        else:
            with_meshes += 1
            total_meshes += info["objects"]
            total_verts += info["verts"]
            total_tris += info["faces"]
            if not os.path.isfile(mtl_path):
                errors.append("%s: missing %s.mtl" % (folder, folder))
            else:
                with open(mtl_path, encoding="utf-8") as fh:
                    for ln in fh:
                        if ln.startswith("map_Kd "):
                            tex = ln.split(None, 1)[1].strip()
                            if not os.path.isfile(os.path.join(folder_path, tex)):
                                errors.append(
                                    "%s: MTL references missing texture %s"
                                    % (folder, tex)
                                )
        for png in pngs:
            try:
                with Image.open(os.path.join(folder_path, png)) as img:
                    img.load()
            except Exception as exc:  # noqa: BLE001 - report and continue
                errors.append("%s/%s: unreadable PNG (%s)" % (folder, png, exc))
    counts = {
        "files": len(folders),
        "with_meshes": with_meshes,
        "animation_only": anim_only,
        "meshes": total_meshes,
        "vertices": total_verts,
        "triangles": total_tris,
        "pngs": total_pngs,
    }
    print("counts:", counts)
    for key, want in EXPECTED.items():
        got = counts[key]
        mark = "OK " if got == want else "BAD"
        print("  %s %-14s expected %6d, got %6d" % (mark, key, want, got))
    if errors:
        print("errors (%d):" % len(errors))
        for err in errors[:20]:
            print("  " + err)
    ok = not errors and all(counts[k] == v for k, v in EXPECTED.items())
    print("RESULT: %s" % ("ALL OK" if ok else "PROBLEMS FOUND"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
