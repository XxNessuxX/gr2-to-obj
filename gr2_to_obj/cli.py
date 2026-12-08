# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Command line interface for gr2_to_obj.

Usage:
    gr2_to_obj.py startgate.GR2
    gr2_to_obj.py startgate.GR2 track.GR2
    gr2_to_obj.py C:\\models\\*.GR2
    gr2_to_obj.py C:\\models\\ -o C:\\out\\
    gr2_to_obj.py --gui
    gr2_to_obj.py --about

With no arguments the GUI opens. Drag-and-drop of a .GR2 file onto
the exe converts that file (output in gr2_to_obj/ next to the exe).
"""

import argparse
import os
import sys

from . import __author__, __copyright__, __description__, __version__
from .convert import convert_many
from .igc import find_dll

__all__ = ["main"]


def _default_out_root():
    """Default output folder: gr2_to_obj/ in the working directory.

    If that would land inside this program's own package directory
    (running from the repo root), use gr2_to_obj_out/ instead.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(os.getcwd(), "gr2_to_obj")
    if os.path.abspath(out) == os.path.abspath(here):
        out = os.path.join(os.getcwd(), "gr2_to_obj_out")
    return out


def _hide_console_if_double_clicked():
    """On Windows, hide the console when launched by double-click.

    The exe is built with a console (so the CLI works); a double-click
    run has no arguments, and a console window would flash. Hide it
    and show the GUI instead.
    """
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:  # noqa: BLE001 - hiding the console is best-effort
        pass


def _print_about():
    print("gr2_to_obj")
    print("Created by %s" % __author__)
    print(__copyright__)
    print(__description__)
    print("Version %s" % __version__)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="gr2_to_obj",
        description=__description__ + ".",
    )
    parser.add_argument(
        "inputs", nargs="*", metavar="FILE",
        help=".GR2 file(s), folder(s) or wildcard(s) to convert",
    )
    parser.add_argument(
        "-o", "--output", default=None, metavar="DIR",
        help="output folder (default: gr2_to_obj/ in the current folder)",
    )
    parser.add_argument(
        "--dll", default=None, metavar="PATH",
        help="path to granny2.dll (looked for next to the exe otherwise)",
    )
    parser.add_argument(
        "--no-textures", action="store_true",
        help="export OBJ/MTL only, skip texture decoding",
    )
    parser.add_argument(
        "--gui", action="store_true", help="open the graphical interface",
    )
    parser.add_argument(
        "--about", action="store_true", help="show author and version",
    )
    parser.add_argument(
        "--version", action="version",
        version="gr2_to_obj %s" % __version__,
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="only print errors",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.about:
        _print_about()
        return 0
    if args.gui or not args.inputs:
        _hide_console_if_double_clicked()
        from .gui import run_gui

        run_gui()
        return 0

    out_root = args.output or _default_out_root()
    dll_path = find_dll(args.dll)
    if not args.no_textures and dll_path is None and not args.quiet:
        print(
            "warning: granny2.dll not found next to the program; "
            "textures will be skipped. Place granny2.dll next to the "
            "exe to decode them (see README.md)."
        )
    if args.no_textures:
        dll_path = None

    def on_file(path, result):
        if args.quiet:
            if not result.ok:
                print("FAILED %s: %s" % (path, result.error))
            return
        if not result.ok:
            print("FAILED %s: %s" % (path, result.error))
        elif result.animation_only:
            print("%s: animation-only, no meshes (NOTE.txt written)" % result.name)
        else:
            missing = (
                " (%d textures missing)" % len(result.textures_missing)
                if result.textures_missing
                else ""
            )
            print(
                "%s: %d meshes, %d vertices, %d triangles, %d textures%s"
                % (
                    result.name, result.meshes, result.vertices,
                    result.triangles, result.textures, missing,
                )
            )

    results = convert_many(
        args.inputs, out_root, dll_path,
        decode_textures=not args.no_textures, on_file=on_file,
    )
    if not results:
        print("no .GR2 files found in: %s" % ", ".join(args.inputs), file=sys.stderr)
        return 2
    failed = sum(1 for r in results if not r.ok)
    converted = len(results) - failed
    if not args.quiet:
        print(
            "Done: %d converted, %d failed. Output folder: %s"
            % (converted, failed, os.path.abspath(out_root))
        )
    return 1 if failed else 0
