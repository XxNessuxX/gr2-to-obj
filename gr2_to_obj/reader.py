# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Low-level pure-Python Granny .gr2 reader.

A port of carbon-gr2/core/reader.js. It walks Granny's embedded
reflection type tree, applies pointer fixups, decompresses sections
(Oodle1), and reconstructs a shared object graph with pointer
identity preserved (the same referenced object is the same dict).

Supported: little-endian 32-bit Granny v6 and v7 files. Section
compression: none (0), Oodle0/Oodle1 (1/2). BitKnit2 (4) sections are
not used by the Horse Track corpus and raise a clear error.
"""

import struct

from .oodle1 import decompress_oodle1

__all__ = ["read_gr2_raw", "read_gr2_sections", "Gr2Error"]

#: Granny member type ids (the granny_member_type enum).
MEMBER_END = 0
MEMBER_INLINE = 1
MEMBER_REFERENCE = 2
MEMBER_REFERENCE_TO_ARRAY = 3
MEMBER_ARRAY_OF_REFERENCES = 4
MEMBER_VARIANT_REFERENCE = 5
MEMBER_UNSUPPORTED_REMOVE = 6
MEMBER_REFERENCE_TO_VARIANT_ARRAY = 7
MEMBER_STRING = 8
MEMBER_TRANSFORM = 9
MEMBER_REAL32 = 10
MEMBER_INT8 = 11
MEMBER_UINT8 = 12
MEMBER_BINORMAL_INT8 = 13
MEMBER_NORMAL_UINT8 = 14
MEMBER_INT16 = 15
MEMBER_UINT16 = 16
MEMBER_BINORMAL_INT16 = 17
MEMBER_NORMAL_UINT16 = 18
MEMBER_INT32 = 19
MEMBER_UINT32 = 20
MEMBER_REAL16 = 21
MEMBER_EMPTY_REFERENCE = 22

#: Size in bytes of a reflected Granny transform member.
TRANSFORM_SIZE = 68

#: Known GR2 file magics mapped to their pointer size in bytes.
GR2_MAGICS = {
    "29de6cc0baa4532b25f5b7a5f666e2ee": 4,  # v7
    "b867b0caf86db10f84728c7e5e19001e": 4,  # v6 (MAGIC_OLD)
    "e59b495e6f631f141e13eba990beedc4": 8,  # 64-bit (header only)
}

#: Section compression format ids.
COMPRESSION_NONE = 0
COMPRESSION_OODLE0 = 1
COMPRESSION_OODLE1 = 2
COMPRESSION_BITKNIT2 = 4

#: Guard so malformed input cannot exhaust the stack.
MAX_OBJECT_GRAPH_DEPTH = 512

_NUMERIC_TYPES = frozenset(
    (
        MEMBER_REAL32, MEMBER_INT8, MEMBER_UINT8, MEMBER_BINORMAL_INT8,
        MEMBER_NORMAL_UINT8, MEMBER_INT16, MEMBER_UINT16,
        MEMBER_BINORMAL_INT16, MEMBER_NORMAL_UINT16, MEMBER_INT32,
        MEMBER_UINT32, MEMBER_REAL16,
    )
)

# struct format per numeric member type (single value).
_NUMERIC_FORMAT = {
    MEMBER_REAL32: "f",
    MEMBER_INT8: "b",
    MEMBER_UINT8: "B",
    MEMBER_BINORMAL_INT8: "b",
    MEMBER_NORMAL_UINT8: "B",
    MEMBER_INT16: "h",
    MEMBER_UINT16: "H",
    MEMBER_BINORMAL_INT16: "h",
    MEMBER_NORMAL_UINT16: "H",
    MEMBER_INT32: "i",
    MEMBER_UINT32: "I",
    MEMBER_REAL16: "e",
}

_NUMERIC_SIZE = {
    MEMBER_REAL32: 4, MEMBER_INT32: 4, MEMBER_UINT32: 4,
    MEMBER_INT16: 2, MEMBER_UINT16: 2, MEMBER_BINORMAL_INT16: 2,
    MEMBER_NORMAL_UINT16: 2, MEMBER_REAL16: 2,
    MEMBER_INT8: 1, MEMBER_UINT8: 1, MEMBER_BINORMAL_INT8: 1,
    MEMBER_NORMAL_UINT8: 1,
}


class Gr2Error(ValueError):
    """Raised when a .gr2 file cannot be read."""


class _RefArray(list):
    """A reflected array that also carries its element type definition.

    Used for ReferenceToVariantArray values (vertex data): the list
    holds the element dicts and ``type_def`` the member list of one
    element, mirroring the JS reader's non-enumerable ``__type``.
    """

    __slots__ = ("type_def",)

    def __init__(self, items=(), type_def=None):
        super().__init__(items)
        self.type_def = type_def


def _half_to_float(bits):
    """Convert IEEE 754 binary16 bits to a Python float."""
    return struct.unpack("<e", struct.pack("<H", bits))[0]


def _decompress_section(fmt, data, expanded_size, sec):
    if fmt == COMPRESSION_NONE:
        return bytes(data)
    if fmt in (COMPRESSION_OODLE0, COMPRESSION_OODLE1):
        return decompress_oodle1(
            data, expanded_size, sec["first16"], sec["first8"]
        )
    if fmt == COMPRESSION_BITKNIT2:
        raise Gr2Error(
            "section needs BitKnit2 codec (format 4), not implemented"
        )
    raise Gr2Error(
        "section needs unsupported codec: format %d "
        "(0=None, 2=Oodle1, 4=BitKnit2)" % fmt
    )


def read_gr2_sections(buf):
    """Read a .gr2 file's section array from its header.

    Returns a list of dicts (format, data_offset, data_size,
    expanded_size, first16, first8, fixup_offset, fixup_count).
    """
    magic = bytes(buf[:16]).hex()
    if magic not in GR2_MAGICS:
        raise Gr2Error("unknown gr2 magic " + magic)
    header = 32
    sec_base = header + struct.unpack_from("<I", buf, header + 12)[0]
    sec_count = struct.unpack_from("<I", buf, header + 16)[0]
    secs = []
    for i in range(sec_count):
        b = sec_base + i * 44
        (fmt, data_off, data_size, expanded_size) = struct.unpack_from(
            "<IIII", buf, b
        )
        first16, first8 = struct.unpack_from("<II", buf, b + 20)
        fix_off, fix_cnt = struct.unpack_from("<II", buf, b + 28)
        secs.append(
            {
                "format": fmt,
                "data_offset": data_off,
                "data_size": data_size,
                "expanded_size": expanded_size,
                "first16": first16,
                "first8": first8,
                "fixup_offset": fix_off,
                "fixup_count": fix_cnt,
            }
        )
    return secs


class _Gr2Reader:
    def __init__(self, buf):
        self.buf = buf
        magic = bytes(buf[:16]).hex()
        if magic not in GR2_MAGICS:
            raise Gr2Error("unknown gr2 magic " + magic)
        self.ptr_size = GR2_MAGICS[magic]
        header = 32
        self.version = struct.unpack_from("<I", buf, header)[0]
        self.sec_count = struct.unpack_from("<I", buf, header + 16)[0]
        self.root_type_sec = struct.unpack_from("<I", buf, header + 20)[0]
        self.root_type_off = struct.unpack_from("<I", buf, header + 24)[0]
        self.root_obj_sec = struct.unpack_from("<I", buf, header + 28)[0]
        self.root_obj_off = struct.unpack_from("<I", buf, header + 32)[0]
        self.secs = read_gr2_sections(buf)
        # Decompress sections and lay them out back to back.
        self.section_base = []
        self.mem = bytearray()
        for sec in self.secs:
            self.section_base.append(len(self.mem))
            raw = buf[sec["data_offset"]: sec["data_offset"] + sec["data_size"]]
            self.mem += _decompress_section(
                sec["format"], raw, sec["expanded_size"], sec
            )
        self.mem = bytes(self.mem)
        # Pointer fixups: global offset -> global offset.
        self.reloc = {}
        for i, sec in enumerate(self.secs):
            if sec["fixup_count"] == 0:
                continue
            if sec["format"] == COMPRESSION_BITKNIT2:
                raise Gr2Error(
                    "BitKnit2-compressed pointer fixups are not implemented"
                )
            start = sec["fixup_offset"]
            rel = buf[start: start + sec["fixup_count"] * 12]
            for k in range(sec["fixup_count"]):
                frm, to_sec, to_off = struct.unpack_from("<III", rel, k * 12)
                self.reloc[self.section_base[i] + frm] = (
                    self.section_base[to_sec] + to_off
                )
        self._type_cache = {}
        self._size_cache = {}
        self._layout_cache = {}
        self._obj_cache = {}
        self._depth = 0

    # -- primitive reads on the relocated section memory -----------------
    def u32(self, off):
        return struct.unpack_from("<I", self.mem, off)[0]

    def i32(self, off):
        return struct.unpack_from("<i", self.mem, off)[0]

    def f32(self, off):
        return struct.unpack_from("<f", self.mem, off)[0]

    def ptr(self, g):
        return self.reloc.get(g, -1)

    def read_string(self, g):
        if g < 0:
            return None
        end = self.mem.find(b"\x00", g)
        if end < 0:
            end = len(self.mem)
        return self.mem[g:end].decode("utf-8", errors="replace")

    # -- reflected types ---------------------------------------------------
    def read_type(self, g):
        cached = self._type_cache.get(g)
        if cached is not None:
            return cached
        members = []
        member_def_size = 20 + 3 * self.ptr_size
        t = g
        while True:
            mtype = self.u32(t)
            if mtype == MEMBER_END:
                break
            members.append(
                {
                    "type": mtype,
                    "name": self.read_string(self.ptr(t + 4)),
                    "ref_type": self.ptr(t + 4 + self.ptr_size),
                    "array_width": self.i32(t + 4 + 2 * self.ptr_size),
                }
            )
            t += member_def_size
            if len(members) > 4096:
                raise Gr2Error("type member overflow")
        self._type_cache[g] = members
        return members

    def object_size(self, type_off):
        if type_off in self._size_cache:
            return self._size_cache[type_off]
        self._size_cache[type_off] = 0  # recursion guard, mirrors the JS reader
        size = 0
        for m in self.read_type(type_off):
            size += self.member_size(m)
        self._size_cache[type_off] = size
        return size

    def member_size(self, m):
        w = m["array_width"] if m["array_width"] > 0 else 1
        t = m["type"]
        if t == MEMBER_INLINE:
            return self.object_size(m["ref_type"]) * w
        if t in (MEMBER_REFERENCE, MEMBER_STRING):
            return self.ptr_size
        if t == MEMBER_EMPTY_REFERENCE:
            return 4
        if t in (MEMBER_REFERENCE_TO_ARRAY, MEMBER_ARRAY_OF_REFERENCES):
            return 4 + self.ptr_size
        if t == MEMBER_VARIANT_REFERENCE:
            return 2 * self.ptr_size
        if t == MEMBER_REFERENCE_TO_VARIANT_ARRAY:
            return 2 * self.ptr_size + 4
        if t == MEMBER_TRANSFORM:
            return TRANSFORM_SIZE
        if t in (MEMBER_REAL32, MEMBER_INT32, MEMBER_UINT32):
            return 4 * w
        if t in (
            MEMBER_INT16, MEMBER_UINT16, MEMBER_BINORMAL_INT16,
            MEMBER_NORMAL_UINT16, MEMBER_REAL16,
        ):
            return 2 * w
        if t in (
            MEMBER_INT8, MEMBER_UINT8, MEMBER_BINORMAL_INT8,
            MEMBER_NORMAL_UINT8,
        ):
            return 1 * w
        return 0

    def type_layout(self, type_off):
        cached = self._layout_cache.get(type_off)
        if cached is not None:
            return cached
        members = self.read_type(type_off)
        offsets = []
        size = 0
        for m in members:
            offsets.append(size)
            size += self.member_size(m)
        layout = (members, offsets)
        self._layout_cache[type_off] = layout
        return layout

    # -- numeric values ----------------------------------------------------
    def numeric_at(self, mtype, off):
        if mtype == MEMBER_REAL32:
            return self.f32(off)
        if mtype == MEMBER_INT32:
            return self.i32(off)
        if mtype == MEMBER_UINT32:
            return self.u32(off)
        if mtype in (MEMBER_INT16, MEMBER_BINORMAL_INT16):
            return struct.unpack_from("<h", self.mem, off)[0]
        if mtype in (MEMBER_UINT16, MEMBER_NORMAL_UINT16):
            return struct.unpack_from("<H", self.mem, off)[0]
        if mtype == MEMBER_REAL16:
            return _half_to_float(struct.unpack_from("<H", self.mem, off)[0])
        if mtype in (MEMBER_INT8, MEMBER_BINORMAL_INT8):
            return struct.unpack_from("<b", self.mem, off)[0]
        # MEMBER_UINT8 / MEMBER_NORMAL_UINT8
        return self.mem[off]

    def numeric(self, m, off):
        w = m["array_width"] if m["array_width"] > 0 else 1
        if w == 1:
            return self.numeric_at(m["type"], off)
        stride = _NUMERIC_SIZE[m["type"]]
        return [
            self.numeric_at(m["type"], off + i * stride) for i in range(w)
        ]

    def read_transform(self, off):
        flags = self.u32(off)
        pos = [self.f32(off + 4 + 4 * i) for i in range(3)]
        ori = [self.f32(off + 16 + 4 * i) for i in range(4)]
        shear = [self.f32(off + 32 + 4 * i) for i in range(9)]
        return {
            "flags": flags,
            "position": pos,
            "orientation": ori,
            "scale_shear": shear,
        }

    def _read_flat_numeric_array(self, type_off, p, count):
        """Fast path for arrays of one numeric member.

        Returns bytes for UInt8 (pixel data), otherwise a list of
        numbers. Semantically the same values the JS reader exposes
        through scalarArray(); just without one dict per element.
        """
        members = self.read_type(type_off)
        if len(members) != 1 or members[0]["array_width"] > 1:
            return None
        mtype = members[0]["type"]
        if mtype not in _NUMERIC_TYPES:
            return None
        if count <= 0 or p < 0:
            return bytes() if mtype in (MEMBER_UINT8, MEMBER_NORMAL_UINT8) else []
        if mtype in (MEMBER_UINT8, MEMBER_NORMAL_UINT8):
            return bytes(self.mem[p: p + count])
        fmt = "<%d%s" % (count, _NUMERIC_FORMAT[mtype])
        return list(struct.unpack_from(fmt, self.mem, p))

    # -- object graph ------------------------------------------------------
    def read_object(self, type_off, obj_off):
        if type_off < 0 or obj_off < 0:
            return None
        by_off = self._obj_cache.get(type_off)
        if by_off is None:
            by_off = {}
            self._obj_cache[type_off] = by_off
        elif obj_off in by_off:
            return by_off[obj_off]
        self._depth += 1
        if self._depth > MAX_OBJECT_GRAPH_DEPTH:
            self._depth -= 1
            raise Gr2Error("recursion too deep")
        try:
            obj = {}
            by_off[obj_off] = obj
            members, offsets = self.type_layout(type_off)
            for idx, m in enumerate(members):
                field = obj_off + offsets[idx]
                name = m["name"] or "_"
                if name in obj:
                    n = 2
                    while (name + "\0" + str(n)) in obj:
                        n += 1
                    name = name + "\0" + str(n)
                t = m["type"]
                if t == MEMBER_STRING:
                    obj[name] = self.read_string(self.ptr(field))
                elif t == MEMBER_REFERENCE:
                    obj[name] = self.read_object(m["ref_type"], self.ptr(field))
                elif t == MEMBER_TRANSFORM:
                    obj[name] = self.read_transform(field)
                elif t == MEMBER_INLINE:
                    w = m["array_width"] if m["array_width"] > 0 else 1
                    elem_size = self.object_size(m["ref_type"])
                    if m["array_width"] > 1:
                        obj[name] = [
                            self.read_object(m["ref_type"], field + i * elem_size)
                            for i in range(w)
                        ]
                    else:
                        obj[name] = self.read_object(m["ref_type"], field)
                elif t == MEMBER_REFERENCE_TO_ARRAY:
                    count = self.i32(field)
                    p = self.ptr(field + 4)
                    flat = self._read_flat_numeric_array(m["ref_type"], p, count)
                    if flat is not None:
                        obj[name] = flat
                    else:
                        elem_size = self.object_size(m["ref_type"])
                        obj[name] = [
                            self.read_object(m["ref_type"], p + i * elem_size)
                            for i in range(count)
                        ]
                elif t == MEMBER_ARRAY_OF_REFERENCES:
                    count = self.i32(field)
                    p = self.ptr(field + 4)
                    obj[name] = [
                        self.read_object(m["ref_type"], self.ptr(p + i * self.ptr_size))
                        for i in range(count)
                    ]
                elif t == MEMBER_VARIANT_REFERENCE:
                    obj[name] = self.read_object(
                        self.ptr(field), self.ptr(field + self.ptr_size)
                    )
                elif t == MEMBER_REFERENCE_TO_VARIANT_ARRAY:
                    vt = self.ptr(field)
                    count = self.i32(field + self.ptr_size)
                    p = self.ptr(field + self.ptr_size + 4)
                    elem_size = self.object_size(vt) if vt >= 0 else 0
                    items = [
                        self.read_object(vt, p + i * elem_size)
                        for i in range(count)
                    ]
                    arr = _RefArray(items)
                    if vt >= 0:
                        arr.type_def = self.read_type(vt)
                    obj[name] = arr
                elif t in _NUMERIC_TYPES:
                    obj[name] = self.numeric(m, field)
                else:
                    obj[name] = None
            return obj
        finally:
            self._depth -= 1


def read_gr2_raw(buf):
    """Parse raw .gr2 bytes into the reflected Granny object graph.

    Returns {"version": int, "sec_count": int, "file_info": dict}.
    """
    reader = _Gr2Reader(bytes(buf))
    root_type = (
        reader.section_base[reader.root_type_sec] + reader.root_type_off
    )
    root_obj = (
        reader.section_base[reader.root_obj_sec] + reader.root_obj_off
    )
    file_info = reader.read_object(root_type, root_obj)
    return {
        "version": reader.version,
        "sec_count": reader.sec_count,
        "file_info": file_info,
    }
