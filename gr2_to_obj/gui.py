# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Tkinter GUI for gr2_to_obj: Convert and About tabs."""

import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from . import __author__, __copyright__, __description__, __version__
from .convert import convert_many
from .igc import find_dll

__all__ = ["run_gui"]


class _App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("gr2_to_obj %s" % __version__)
        self.geometry("640x480")
        self._set_icon()
        self._dll_path = find_dll()
        self._queue = queue.Queue()
        self._build()

    def _set_icon(self):
        here = os.path.dirname(os.path.abspath(__file__))
        icon = os.path.join(os.path.dirname(here), "assets", "gr2_to_obj.ico")
        if os.path.isfile(icon):
            try:
                self.iconbitmap(icon)
            except Exception:  # noqa: BLE001 - icon is cosmetic
                pass

    def _build(self):
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self._build_convert_tab(notebook)
        self._build_about_tab(notebook)

    def _build_convert_tab(self, notebook):
        tab = ttk.Frame(notebook)
        notebook.add(tab, text="Convert")
        row = ttk.Frame(tab)
        row.pack(fill="x", padx=8, pady=8)
        ttk.Label(row, text="Input files or folder:").pack(side="left")
        self._input_var = tk.StringVar()
        ttk.Entry(row, textvariable=self._input_var).pack(
            side="left", fill="x", expand=True, padx=6
        )
        ttk.Button(row, text="Browse...", command=self._browse_input).pack(
            side="left"
        )
        out_row = ttk.Frame(tab)
        out_row.pack(fill="x", padx=8, pady=4)
        ttk.Label(out_row, text="Output folder:").pack(side="left")
        self._output_var = tk.StringVar(value=os.path.join(os.getcwd(), "gr2_to_obj"))
        ttk.Entry(out_row, textvariable=self._output_var).pack(
            side="left", fill="x", expand=True, padx=6
        )
        ttk.Button(out_row, text="Browse...", command=self._browse_output).pack(
            side="left"
        )
        dll_row = ttk.Frame(tab)
        dll_row.pack(fill="x", padx=8, pady=4)
        self._dll_label = ttk.Label(
            dll_row,
            text=(
                "granny2.dll: %s" % self._dll_path
                if self._dll_path
                else "granny2.dll: NOT FOUND (textures will be skipped)"
            ),
        )
        self._dll_label.pack(side="left")
        ttk.Button(dll_row, text="Locate DLL...", command=self._browse_dll).pack(
            side="right"
        )
        btn_row = ttk.Frame(tab)
        btn_row.pack(fill="x", padx=8, pady=8)
        self._convert_btn = ttk.Button(
            btn_row, text="Convert", command=self._start_convert
        )
        self._convert_btn.pack(side="left")
        self.log = scrolledtext.ScrolledText(tab, height=16, state="disabled")
        self.log.pack(fill="both", expand=True, padx=8, pady=4)

    def _build_about_tab(self, notebook):
        tab = ttk.Frame(notebook)
        notebook.add(tab, text="About")
        ttk.Label(tab, text="gr2_to_obj", font=("TkDefaultFont", 16, "bold")).pack(
            pady=(24, 4)
        )
        ttk.Label(tab, text="Created by %s" % __author__).pack(pady=2)
        ttk.Label(tab, text=__copyright__).pack(pady=2)
        ttk.Label(tab, text=__description__).pack(pady=(12, 2))
        ttk.Label(tab, text="Version %s" % __version__).pack(pady=2)

    def _browse_input(self):
        path = filedialog.askopenfilename(
            title="Choose a .GR2 file",
            filetypes=[("Granny models", "*.gr2 *.GR2"), ("All files", "*.*")],
        )
        if path:
            self._input_var.set(path)

    def _browse_output(self):
        path = filedialog.askdirectory(title="Choose the output folder")
        if path:
            self._output_var.set(path)

    def _browse_dll(self):
        path = filedialog.askopenfilename(
            title="Locate granny2.dll",
            filetypes=[("granny2.dll", "granny2.dll"), ("All files", "*.*")],
        )
        if path:
            self._dll_path = path
            self._dll_label.config(text="granny2.dll: %s" % path)

    def _log(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _start_convert(self):
        inputs = [self._input_var.get()] if self._input_var.get() else []
        if not inputs:
            messagebox.showwarning("Nothing to convert", "Choose a .GR2 file or folder first.")
            return
        out_root = self._output_var.get() or os.path.join(os.getcwd(), "gr2_to_obj")
        self._convert_btn.config(state="disabled")
        self._log("Converting to %s ..." % out_root)
        if self._dll_path is None:
            self._log("warning: granny2.dll not found; textures will be skipped.")
        thread = threading.Thread(
            target=self._run_convert, args=(inputs, out_root), daemon=True
        )
        thread.start()
        self.after(100, self._drain_queue)

    def _run_convert(self, inputs, out_root):
        def on_file(path, result):
            if not result.ok:
                self._queue.put(("FAILED %s: %s" % (path, result.error), True))
            elif result.animation_only:
                self._queue.put(
                    ("%s: animation-only, no meshes" % result.name, False)
                )
            else:
                self._queue.put(
                    (
                        "%s: %d meshes, %d vertices, %d triangles, %d textures"
                        % (
                            result.name, result.meshes, result.vertices,
                            result.triangles, result.textures,
                        ),
                        False,
                    )
                )
        results = convert_many(
            inputs, out_root, self._dll_path, on_file=on_file
        )
        failed = sum(1 for r in results if not r.ok)
        self._queue.put(
            ("Done: %d converted, %d failed." % (len(results) - failed, failed), True)
        )

    def _drain_queue(self):
        done = False
        try:
            while True:
                text, is_done = self._queue.get_nowait()
                self._log(text)
                done = done or is_done
        except queue.Empty:
            pass
        if done:
            self._convert_btn.config(state="normal")
        else:
            self.after(100, self._drain_queue)


def run_gui():
    _App().mainloop()
