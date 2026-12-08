# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""OBJ + MTL writer.

Matches the reference exporter (carbon-gr2/export_obj.mjs): one
object/group per mesh, raw vertex positions, texcoord0 UVs when
present, normals when present, triangle faces from every mesh index
area, no transforms applied. Floats are printed exactly the way
JavaScript's Number.toString prints them, so vertex values match
the reference OBJs character for character.
"""

import math
import ntpath
import re

__all__ = ["js_num", "png_name_for", "write_obj", "write_mtl"]

_SANITIZE = re.compile(r"[^A-Za-z0-9_.-]")


def js_num(value):
    """Format a float the way JavaScript's Number.toString does.

    Python's repr() gives the same shortest round-trip digits as JS;
    only the layout differs (exponent thresholds, exponent padding,
    ".0" suffixes). This reformats repr()'s digits with the JS rules.
    """
    if value != value or value in (math.inf, -math.inf):
        return "0"
    if value == 0:
        return "-0" if math.copysign(1.0, value) < 0 else "0"
    sign = ""
    if value < 0:
        sign = "-"
        value = -value
    text = repr(value)
    if "e" in text or "E" in text:
        mant, exp = text.lower().split("e")
        exp = int(exp)
        digits = mant.replace(".", "")
        n = exp + 1
    else:
        intpart, dot, fracpart = text.partition(".")
        if intpart != "0":
            n = len(intpart)
            digits = intpart + fracpart
        else:
            zeros = 0
            while zeros < len(fracpart) and fracpart[zeros] == "0":
                zeros += 1
            n = -zeros
            digits = fracpart
    digits = digits.lstrip("0").rstrip("0")
    if not digits:
        return "0"
    k = len(digits)
    if k <= n <= 21:
        return sign + digits + "0" * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + digits
    mantissa = digits[0] + ("." + digits[1:] if k > 1 else "")
    # In the exponential branch JS prints n - 1 as the exponent.
    exp = n - 1
    return "%s%se%s%d" % (sign, mantissa, "+" if exp >= 0 else "-", abs(exp))


def png_name_for(from_file_name):
    """PNG file name for an embedded texture: sanitized stem + .png."""
    base = ntpath.basename(from_file_name or "unnamed")
    stem = base.rsplit(".", 1)[0] if "." in base else base
    return _SANITIZE.sub("_", stem) + ".png"


def _face_vertex(idx, v_off, vt_off, vn_off, has_uv, has_n):
    v = idx + 1 + v_off
    if has_uv and has_n:
        return "%d/%d/%d" % (v, idx + 1 + vt_off, idx + 1 + vn_off)
    if has_uv:
        return "%d/%d" % (v, idx + 1 + vt_off)
    if has_n:
        return "%d//%d" % (v, idx + 1 + vn_off)
    return "%d" % v


def write_obj(path, projected, gr2_name, mtl_name, group_materials):
    """Write the OBJ. group_materials maps mesh -> group -> material name.

    Returns (meshes_written, vertices, triangles).
    """
    lines = [
        "# %s - converted from GR2 with gr2_to_obj" % gr2_name,
        "# source: %s" % projected["granny_file_source"],
    ]
    if mtl_name:
        lines.append("mtllib %s" % mtl_name)
    v_off = 0
    vt_off = 0
    vn_off = 0
    meshes_written = 0
    vert_count = 0
    tri_count = 0
    mesh_idx = 0
    for mesh in projected["meshes"]:
        pos = mesh["vertex"].get("position") or []
        if not pos:
            continue
        name = mesh["name"]
        nv = len(pos) // 3
        lines.append("o %s" % name)
        lines.append("g %s" % name)
        for i in range(nv):
            lines.append(
                "v %s %s %s"
                % (
                    js_num(pos[i * 3]),
                    js_num(pos[i * 3 + 1]),
                    js_num(pos[i * 3 + 2]),
                )
            )
        uv = mesh["vertex"].get("texcoord0") or []
        nrm = mesh["vertex"].get("normal") or []
        has_uv = len(uv) >= nv * 2
        has_n = len(nrm) >= nv * 3
        if has_uv:
            for i in range(nv):
                lines.append("vt %s %s" % (js_num(uv[i * 2]), js_num(uv[i * 2 + 1])))
        if has_n:
            for i in range(nv):
                lines.append(
                    "vn %s %s %s"
                    % (
                        js_num(nrm[i * 3]),
                        js_num(nrm[i * 3 + 1]),
                        js_num(nrm[i * 3 + 2]),
                    )
                )
        groups = mesh["indices"]
        mats = (
            group_materials[mesh_idx]
            if mesh_idx < len(group_materials)
            else []
        )
        for gi, group in enumerate(groups):
            mat_name = mats[gi] if gi < len(mats) else None
            if mat_name:
                lines.append("usemtl %s" % mat_name)
            faces = group["faces"]
            for i in range(0, len(faces) - 2, 3):
                lines.append(
                    "f "
                    + " ".join(
                        _face_vertex(
                            faces[i + k], v_off, vt_off, vn_off, has_uv, has_n
                        )
                        for k in range(3)
                    )
                )
                tri_count += 1
        v_off += nv
        vt_off += nv
        vn_off += nv
        vert_count += nv
        meshes_written += 1
        mesh_idx += 1
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return meshes_written, vert_count, tri_count


def write_mtl(path, materials):
    """Write the MTL. materials is a list of (name, png_name or None)."""
    lines = ["# gr2_to_obj material library"]
    for name, png_name in materials:
        lines.append("newmtl %s" % name)
        lines.append("Ka 1.000000 1.000000 1.000000")
        lines.append("Kd 1.000000 1.000000 1.000000")
        lines.append("Ks 0.000000 0.000000 0.000000")
        lines.append("d 1.000000")
        lines.append("illum 2")
        if png_name:
            lines.append("map_Kd %s" % png_name)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
