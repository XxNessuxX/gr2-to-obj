# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Shared GR2 projection: meshes, vertex channels, materials, textures.

A port of the mesh half of carbon-gr2/core/shared.js (emitMesh,
emitVertexChannels, copyChannel, scalarArray) plus the material ->
texture resolution the .mtl writer needs. Only what the OBJ exporter
uses; animations, skeletons and curves are read (the reader handles
them) but not projected.
"""

import math
import struct

from .reader import (
    MEMBER_BINORMAL_INT8,
    MEMBER_BINORMAL_INT16,
    MEMBER_NORMAL_UINT8,
    MEMBER_NORMAL_UINT16,
)

__all__ = [
    "project_file",
    "resolve_material_texture",
    "texture_entries",
    "scalar_array",
    "fround",
]

# Float32 reciprocals used to dequantize packed normals/binormals.
_INV255 = None
_INV65535 = None
_INV127 = None
_INV32767 = None


def fround(x):
    """Round a Python float to the nearest float32 value."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


_INV255 = fround(1 / 255)
_INV65535 = fround(1 / 65535)
_INV127 = fround(1 / 127)
_INV32767 = fround(1 / 32767)


def _convert(value, member_type):
    if member_type == MEMBER_NORMAL_UINT8:
        return fround(value * _INV255)
    if member_type == MEMBER_NORMAL_UINT16:
        return fround(value * _INV65535)
    if member_type == MEMBER_BINORMAL_INT8:
        return fround(value * _INV127)
    if member_type == MEMBER_BINORMAL_INT16:
        return fround(value * _INV32767)
    return fround(value)


def _sf(value):
    """Replace non-finite numbers with zero."""
    return value if math.isfinite(value) else 0


def scalar_array(a):
    """Flatten reflected scalar-array wrappers into plain values.

    The reader returns flat lists for single-numeric-member arrays;
    older shapes (one dict per element) are flattened by taking the
    first key of each element. bytes (UInt8 arrays) become int lists.
    """
    if a is None:
        return []
    if isinstance(a, (bytes, bytearray)):
        return list(a)
    if not len(a):
        return []
    first = a[0]
    if isinstance(first, dict):
        key = next(iter(first))
        return [x[key] for x in a]
    return list(a)


# (channel name, Granny member name, width, preserve authored width)
_VERTEX_CHANNELS = [
    ("position", "Position", 3, True),
    ("blend_indice", "BoneIndices", 4, False),
    ("tangent", "Tangent", 4, True),
    ("normal", "Normal", 3, False),
    ("texcoord0", "TextureCoordinates0", 2, True),
    ("texcoord1", "TextureCoordinates1", 2, True),
    ("binormal", "Binormal", 4, True),
    ("blend_weight", "BoneWeights", 4, False),
]


def _copy_channel(vertices, member_name, dest_width, preserve_width=False):
    type_def = getattr(vertices, "type_def", None) or []
    member = None
    for m in type_def:
        if m["name"] == member_name:
            member = m
            break
    if member is None:
        return []
    src_width = member["array_width"] if member["array_width"] > 1 else 1
    if preserve_width and src_width in (3, 4):
        width = src_width
    else:
        width = dest_width
    n = min(src_width, width)
    out = [0.0] * (len(vertices) * width)
    for i, vertex in enumerate(vertices):
        raw = vertex.get(member_name)
        arr = raw if isinstance(raw, list) else [raw]
        base = i * width
        for k in range(n):
            out[base + k] = _sf(_convert(arr[k], member["type"]))
    return out


def emit_vertex_channels(vertices):
    channels = {}
    for name, member_name, width, preserve in _VERTEX_CHANNELS:
        channels[name] = _copy_channel(vertices, member_name, width, preserve)
    return channels


def _emit_morph_target(mt):
    vd = mt.get("VertexData") or {}
    verts = vd.get("Vertices") or []
    return {
        "name": mt.get("ScalarName") or "",
        "data_is_deltas": bool(mt.get("DataIsDeltas")),
        "vertex": emit_vertex_channels(verts),
    }


def emit_mesh(mesh):
    """Project one reflected Granny mesh into the exporter's shape."""
    out = {"name": mesh.get("Name") or ""}
    vd = mesh.get("PrimaryVertexData") or {}
    verts = vd.get("Vertices") or []
    out["vertex"] = emit_vertex_channels(verts)
    out["vertex_count"] = len(verts)
    out["morph_targets"] = [
        _emit_morph_target(mt) for mt in (mesh.get("MorphTargets") or [])
    ]
    topo = mesh.get("PrimaryTopology") or {}
    i32 = scalar_array(topo.get("Indices"))
    i16 = scalar_array(topo.get("Indices16"))
    groups = topo.get("Groups") or []
    indices = None
    if i32:
        indices = i32
    elif i16:
        indices = i16
    out["indices"] = []
    if indices is not None:
        for g in groups:
            start = g["TriFirst"] * 3
            count = g["TriCount"] * 3
            if (
                not isinstance(start, int)
                or not isinstance(count, int)
                or start < 0
                or count < 0
                or start + count > len(indices)
            ):
                raise ValueError("GR2 material group is outside the index stream")
            out["indices"].append(
                {
                    "name": "area_%s" % g["MaterialIndex"],
                    "material_index": g["MaterialIndex"],
                    "faces": indices[start: start + count],
                }
            )
    out["material_bindings"] = [
        {
            "material": (b.get("Material") or {}).get("Name"),
            "material_index": b.get("MaterialIndex"),
        }
        for b in (mesh.get("MaterialBindings") or [])
    ]
    return out


def resolve_material_texture(material):
    """Return the texture FromFileName for a material, or None.

    A material carries its texture directly (Texture.FromFileName),
    or through a map: the map's Map is another material whose Texture
    holds the file (the 3ds Max exporter's "Map #N" + "NN - Default"
    pairs), or the map's own Texture.
    """
    if not material:
        return None
    direct = (material.get("Texture") or {}).get("FromFileName")
    if direct:
        return direct
    maps = material.get("Maps") or []
    # Prefer the diffuse map, then any map that resolves to a texture.
    ordered = sorted(
        maps,
        key=lambda mp: 0 if mp.get("Usage") == "Diffuse Color" else 1,
    )
    for mp in ordered:
        sub = mp.get("Map") or {}
        tex = (sub.get("Texture") or {}).get("FromFileName")
        if tex:
            return tex
        tex = (mp.get("Texture") or {}).get("FromFileName")
        if tex:
            return tex
    return None


def _mip_bytes(mip):
    data = mip.get("PixelBytes")
    if data is None:
        data = mip.get("Pixels")
    if data is None:
        return bytes()
    if isinstance(data, (bytes, bytearray)):
        return bytes(data)
    # List of {"UInt8": n} dicts (or plain ints).
    if data and isinstance(data[0], dict):
        key = next(iter(data[0]))
        return bytes(x[key] for x in data)
    return bytes(data)


def texture_entries(file_info):
    """All embedded textures with their decoded-ready data.

    Returns a list of dicts: from_file_name, width, height, encoding,
    sub_format, bytes_per_pixel, alpha, data (bytes), raw_size_match.
    """
    entries = []
    for tex in file_info.get("Textures") or []:
        images = tex.get("Images") or []
        mip = None
        if images:
            levels = images[0].get("MIPLevels") or []
            if levels:
                mip = levels[0]
        data = _mip_bytes(mip) if mip else bytes()
        bpp = (tex.get("Layout") or {}).get("BytesPerPixel") or 0
        entries.append(
            {
                "from_file_name": tex.get("FromFileName"),
                "width": tex.get("Width"),
                "height": tex.get("Height"),
                "encoding": tex.get("Encoding"),
                "sub_format": tex.get("SubFormat"),
                "bytes_per_pixel": bpp,
                "alpha": 1 if bpp == 4 else 0,
                "data": data,
                "raw_size_match": len(data)
                == tex.get("Width", 0) * tex.get("Height", 0) * bpp,
            }
        )
    return entries


def project_file(file_info, version):
    """Project a reflected granny_file_info into the exporter's shape."""
    return {
        "granny_file_format_revision": version,
        "granny_file_source": file_info.get("FromFileName") or "",
        "meshes": [emit_mesh(m) for m in (file_info.get("Meshes") or []) if m],
        "materials": file_info.get("Materials") or [],
        "textures": texture_entries(file_info),
        "animations": len(file_info.get("Animations") or []),
        "models": [
            {"name": m.get("Name") or ""}
            for m in (file_info.get("Models") or []) if m
        ],
    }
