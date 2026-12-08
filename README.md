# gr2_to_obj

Convert Granny `.GR2` 3D models to OBJ + MTL + PNG textures.

Created by **Xx_Nessu_xX** — Copyright (c) 2026 Xx_Nessu_xX — Version 1.0.0

Built to restore the unpublished Worlds Inc. horse racing track world,
whose objects are Granny `.GR2` files. One program, no other tools
needed at runtime (except `granny2.dll` for textures, see below).

## What it does

For each `.GR2` file it writes one folder under `gr2_to_obj/`:

```
gr2_to_obj/
    startgate/
        startgate.obj
        startgate.mtl
        gate1.png
        gatepaint1.png
        ...
    stable/
        stable.obj
        stable.mtl
        ...
```

- **OBJ**: raw vertex positions, texcoord0 UVs, normals, triangle
  faces, one object/group per mesh. No transforms are applied
  (no `initialPlacement`, no bone transforms), exactly like the
  reference exporter.
- **MTL**: one material per mesh material binding, with `map_Kd`
  pointing at the decoded PNG.
- **PNG**: every embedded texture decoded to PNG.
- Animation-only files (the five `ani_horse_*` files have no meshes)
  get a folder with a header-only OBJ and a `NOTE.txt` explaining it.

## Usage

### Windows (.exe)

1. Put `gr2_to_obj.exe` and `granny2.dll` in the same folder.
   (The DLL is **not** included: it belongs to RAD Game Tools. See
   "About granny2.dll" below.)
2. Double-click the exe for the GUI, or drag `.GR2` files onto it.
3. Or from a command prompt:

```
gr2_to_obj.exe startgate.GR2
gr2_to_obj.exe startgate.GR2 track.GR2
gr2_to_obj.exe C:\models\*.GR2
gr2_to_obj.exe C:\models\ -o C:\out\
gr2_to_obj.exe --gui
gr2_to_obj.exe --about
```

### Python (any OS with Python 3.9+ and Pillow)

```
pip install Pillow
py gr2_to_obj.py startgate.GR2
py gr2_to_obj.py gr2_folder/ -o out/
py -m gr2_to_obj --gui
```

With no arguments the GUI opens. File and texture names are matched
case-insensitively (`*.GR2`, `FENCE.gr2` and `fence.GR2` all work).

## About granny2.dll

Textures are Granny wavelet (IGC/BinkTC) data. The only decoder that
handles all of them is the official `granny2.dll` (Granny 2.9.12.0,
32-bit). The program calls it directly:

```
_GrannyBinkDecompressTexture@32(width, height, SubFormat,
    compressedSize, compressedPtr, layout, width*4, dstPtr)
```

- On Windows it uses `ctypes` with **32-bit Python**.
- On Linux it compiles the shipped `tools/igc_host.c` once with gcc
  and runs the DLL natively in 32-bit compat mode.
- One texture (`sky`, 4x4) is raw pixels, not IGC, and needs no DLL.

If the DLL is missing, the program still exports the OBJ and MTL and
clearly reports which textures could not be decoded. Do **not** commit
the DLL to a public repo: it is RAD Game Tools' proprietary library.
Get it from a Granny SDK install, or from the game/tools that shipped
it (the version this was tested with is 2.9.0.0/2.9.12.0,
MD5 `6f403e1359bbc6b5f23b2def240e4c3c`).

## How it works

- `gr2_to_obj/oodle1.py` — Oodle1 section decompressor, ported from
  the reference JS implementation (itself from nwn2mdk's
  `gr2_decompress.cpp`). Arithmetic decoder + adaptive weight windows
  + LZ back-references, three segments sharing one bitstream.
- `gr2_to_obj/reader.py` — Granny reflection reader: section table,
  pointer fixups, embedded type tree, shared object graph. Accepts
  Granny v6 and v7 32-bit files.
- `gr2_to_obj/model.py` — mesh projection (vertex channels with
  float32 dequantization, index groups) and material -> texture
  resolution.
- `gr2_to_obj/igc.py` — texture decoding through the DLL (or raw).
- `gr2_to_obj/objwriter.py` — OBJ + MTL writer. Floats print exactly
  like JavaScript's `Number.toString`, so output matches the reference
  OBJs character for character.
- `gr2_to_obj/convert.py` — one file / batch conversion.
- `gr2_to_obj/cli.py` — command line interface.
- `gr2_to_obj/gui.py` — tkinter GUI (Convert and About tabs).

## Building the .exe (Windows)

Requires **32-bit Python 3.11** (the DLL is 32-bit) and PyInstaller.
Install the 32-bit Python from python.org (Windows installer (32-bit)),
then install the dependencies into that Python and run the build:

```
py -3.11-32 -m pip install Pillow pyinstaller
build_exe.bat
```

That produces `dist\gr2_to_obj.exe` with the horse-head icon
(`assets\gr2_to_obj.ico`) and version info (author Xx_Nessu_xX,
Copyright (c) 2026). The exe is built with a console so the CLI
works; when double-clicked (no arguments) it hides its own console
and opens the GUI. Place `granny2.dll` next to the exe.

The GitHub Actions workflow (`.github/workflows/build-exe.yml`) does
the same build on every release: 32-bit Python 3.12, PyInstaller,
artifact `gr2_to_obj.exe`. The DLL is deliberately **not** bundled.

## Tests

```
py tests/compare_reference.py   # convert all 58, compare vs reference/
py tests/validate_output.py OUT_DIR
```

Reference results (58 example files): **58 converted, 0 failed,
53 with meshes, 5 animation-only, 156 meshes, 24,987 vertices,
23,001 triangles, 92 PNGs** — every OBJ's geometry and every PNG's
pixels match the reference outputs exactly.

## Known quirks (facts, not bugs)

- `horse.gr2` is the only skinned file (1 mesh, 1,332 vertices).
  The OBJ counts 2,078 triangles; Blender counts 2,077 polygons.
  One-face discrepancy, left as the reference exporter does it.
- `startgate` mesh `Box05` has non-identity bone scale/shear. Raw
  OBJ export works; no bone transforms are applied.
- `atTread.png`, `bench_wood4__replaceable1.png` and
  `clouds__cloud-2.png` look odd (a line, blocks, stripes). They
  come out of the DLL like that and are probably original.
- Section format BitKnit2 (4) is not implemented: none of the 58
  files uses it (only Oodle1 and uncompressed sections appear).
  The program raises a clear error if one shows up.

## License

Boost Software License 1.0 (see LICENSE). The Oodle1 decoder is
derived from nwn2mdk (Boost licence); the GR2 reader design follows
the CarbonEngineJS reference implementation (BSL-1.0).
