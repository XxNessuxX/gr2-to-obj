# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""IGC (BinkTC) texture decoding through the official granny2.dll.

The embedded textures are Granny wavelet (IGC) data; the only decoder
that handles all of them is RAD Game Tools' granny2.dll. The program
looks for the DLL next to the executable (never bundles it: it is
proprietary, see README.md).

- Windows: ctypes, 32-bit Python, _GrannyBinkDecompressTexture@32.
- Linux: the shipped tools/igc_host.c is compiled once with gcc and
  runs the 32-bit DLL natively in compat mode (same trick as the
  reference decoder/decode_igc.py).
- One texture (sky 4x4) is raw pixels, not IGC: decoded directly.

Without the DLL the OBJ is still exported; the missing textures are
reported, not a crash.
"""

import ctypes
import os
import struct
import subprocess
import sys
import tempfile

from PIL import Image

__all__ = [
    "IgcError",
    "find_dll",
    "decode_texture",
    "decode_texture_image",
]

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.join(os.path.dirname(_HERE), "tools")


class IgcError(Exception):
    """Raised when a texture cannot be decoded."""


def find_dll(explicit=None):
    """Locate granny2.dll: explicit path, then next to the program."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.append(os.path.join(os.getcwd(), "granny2.dll"))
    candidates.append(os.path.join(_HERE, "granny2.dll"))
    candidates.append(os.path.join(os.path.dirname(_HERE), "granny2.dll"))
    candidates.append(os.path.join(_TOOLS, "granny2.dll"))
    for path in candidates:
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    return None


def _decode_windows(dll_path, data, width, height, sub_format):
    if struct.calcsize("P") != 4:
        raise IgcError("granny2.dll is 32-bit: run this with 32-bit Python")
    dll = ctypes.WinDLL(os.path.abspath(dll_path))

    def export(name, size):
        try:
            return getattr(dll, "_%s@%d" % (name, size))
        except AttributeError:
            return getattr(dll, name)

    layout_fn = export("GrannyGetBinkPixelLayout", 4)
    layout_fn.restype = ctypes.c_void_p
    layout_fn.argtypes = [ctypes.c_int]
    fn = export("GrannyBinkDecompressTexture", 32)
    fn.restype = None
    fn.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
    ]
    src = ctypes.create_string_buffer(data, len(data))
    dst = ctypes.create_string_buffer(width * height * 4)
    fn(width, height, sub_format, len(data), src, layout_fn(1), width * 4, dst)
    return dst.raw


def _host_exe():
    """Compile tools/igc_host.c once (Linux) and return the binary path."""
    src = os.path.join(_TOOLS, "igc_host.c")
    if not os.path.isfile(src):
        raise IgcError("igc_host.c not found in tools/")
    for cache_dir in (_TOOLS, tempfile.gettempdir()):
        exe = os.path.join(cache_dir, "igc_host")
        try:
            if os.path.isfile(exe) and os.path.getmtime(exe) >= os.path.getmtime(src):
                return exe
            subprocess.check_call(
                ["gcc", "-O1", "-no-pie", "-static", src, "-o", exe],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return exe
        except (OSError, subprocess.CalledProcessError):
            continue
    raise IgcError("could not compile igc_host.c (gcc needed on Linux)")


def _decode_linux(dll_path, data, width, height, sub_format):
    exe = _host_exe()
    with tempfile.TemporaryDirectory() as tmp:
        in_path = os.path.join(tmp, "in.igc")
        out_path = os.path.join(tmp, "out.rgba")
        with open(in_path, "wb") as fh:
            fh.write(data)
        subprocess.check_call(
            [
                exe, dll_path, in_path,
                str(width), str(height), str(sub_format), out_path,
            ]
        )
        with open(out_path, "rb") as fh:
            return fh.read()


def decode_texture(dll_path, data, width, height, sub_format, bytes_per_pixel):
    """Decode one texture to RGBA bytes (width*height*4).

    Raw textures (data length == width*height*bytes_per_pixel) need no
    DLL. Otherwise the DLL path is used; dll_path None raises IgcError.
    """
    if len(data) == width * height * bytes_per_pixel and bytes_per_pixel in (3, 4):
        if bytes_per_pixel == 4:
            return data
        out = bytearray(width * height * 4)
        for i in range(width * height):
            out[i * 4: i * 4 + 3] = data[i * 3: i * 3 + 3]
            out[i * 4 + 3] = 0xFF
        return bytes(out)
    if not dll_path:
        raise IgcError("granny2.dll not found")
    if sys.platform.startswith("win"):
        return _decode_windows(dll_path, data, width, height, sub_format)
    return _decode_linux(dll_path, data, width, height, sub_format)


def decode_texture_image(dll_path, entry):
    """Decode one texture_entries() entry to a Pillow image.

    RGBA textures stay RGBA; opaque (RGB) textures are converted to
    RGB, matching the reference decoder.
    """
    rgba = decode_texture(
        dll_path,
        entry["data"],
        entry["width"],
        entry["height"],
        entry["sub_format"],
        entry["bytes_per_pixel"],
    )
    img = Image.frombytes("RGBA", (entry["width"], entry["height"]), rgba)
    if not entry["alpha"]:
        img = img.convert("RGB")
    return img
