"""
gui/tab_sheet.py — Spritesheet builder tab.

Layout (left | right):
  Left  — file list management + settings
  Right — PreviewCanvas for assembled sheet
"""

import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from core.spritesheet import build_spritesheet
from gui.widgets import LabeledScale, PreviewCanvas, ToggleSwitch

_POLL_MS     = 50
_DEBOUNCE_MS = 150


class SpritesheetTab(tk.Frame):
    def __init__(self, master, root: tk.Tk, **kwargs):
        super().__init__(master, **kwargs)
        self.root = root

        self._paths: list[Path] = []
        self._running   = False
        self._debounce_id = None
        self._queue: queue.Queue = queue.Queue()

        self._build_ui()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        self.columnconfigure(0, weight=0, minsize=280)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        self._build_left_panel()
        self._build_right_panel()

    def _build_left_panel(self):
        left = tk.Frame(self, padx=8, pady=8)
        left.grid(row=0, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)

        # ---- File list ----
        tk.Label(left, text="Sprites", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).grid(
                     row=0, column=0, columnspan=2, sticky="w")

        list_frame = tk.Frame(left)
        list_frame.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(2, 0))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self._listbox = tk.Listbox(list_frame, selectmode="extended",
                                   font=("TkFixedFont", 8), height=8)
        self._listbox.grid(row=0, column=0, sticky="nsew")

        vsb = tk.Scrollbar(list_frame, command=self._listbox.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self._listbox["yscrollcommand"] = vsb.set

        btn_row = tk.Frame(left)
        btn_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        tk.Button(btn_row, text="Add files…",
                  command=self._add_files).pack(side="left")
        tk.Button(btn_row, text="Add folder…",
                  command=self._add_folder).pack(side="left", padx=(4, 0))
        tk.Button(btn_row, text="Remove",
                  command=self._remove_selected).pack(side="left", padx=(4, 0))
        tk.Button(btn_row, text="Clear",
                  command=self._clear_list).pack(side="left", padx=(4, 0))

        self._count_label = tk.Label(left, text="0 sprites",
                                     font=("TkDefaultFont", 8), anchor="w")
        self._count_label.grid(row=3, column=0, sticky="w", pady=(2, 0))

        self._divider(left, row=4)

        # ---- Settings ----
        settings = tk.Frame(left)
        settings.grid(row=5, column=0, columnspan=2, sticky="ew")

        self._columns_var = tk.IntVar(value=4)
        self._columns_var.trace_add("write", self._on_setting_change)
        LabeledScale(settings, label="Columns",
                     from_=1, to=16, variable=self._columns_var).pack(fill="x")

        self._padding_var = tk.IntVar(value=0)
        self._padding_var.trace_add("write", self._on_setting_change)
        LabeledScale(settings, label="Padding",
                     from_=0, to=32, variable=self._padding_var).pack(fill="x")

        group_row = tk.Frame(settings)
        group_row.pack(fill="x", pady=(4, 0))
        tk.Label(group_row, text="Group by prefix:").pack(side="left")
        self._group_var = tk.BooleanVar(value=False)
        self._group_var.trace_add("write", self._on_setting_change)
        ToggleSwitch(group_row, variable=self._group_var).pack(side="left", padx=(6, 0))

        self._divider(settings_frame := settings, row=None, pack=True)

        # ---- Atlas JSON ----
        atlas_row = tk.Frame(settings)
        atlas_row.pack(fill="x")
        tk.Label(atlas_row, text="Export atlas JSON:").pack(side="left")
        self._atlas_var = tk.BooleanVar(value=False)
        self._atlas_var.trace_add("write", self._on_atlas_toggle)
        ToggleSwitch(atlas_row, variable=self._atlas_var).pack(side="left", padx=(6, 0))

        self._atlas_name_frame = tk.Frame(settings)
        tk.Label(self._atlas_name_frame, text="Filename:").pack(side="left")
        self._atlas_name_var = tk.StringVar(value="spritesheet.json")
        tk.Entry(self._atlas_name_frame,
                 textvariable=self._atlas_name_var, width=18).pack(side="left", padx=(4, 0))
        # Hidden until atlas toggle is on

        self._divider(settings, row=None, pack=True)

        # ---- Build button ----
        self._build_btn = tk.Button(
            left, text="Build spritesheet",
            command=self._on_build,
            bg="#4a90d9", fg="white",
        )
        self._build_btn.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        self._status_label = tk.Label(left, text="", anchor="w",
                                      font=("TkDefaultFont", 8))
        self._status_label.grid(row=7, column=0, columnspan=2, sticky="w", pady=(2, 0))

    def _build_right_panel(self):
        right = tk.Frame(self, padx=4, pady=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        tk.Label(right, text="Preview", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).grid(row=0, column=0, sticky="w")

        self._preview = PreviewCanvas(right, bg="#d0d0d0")
        self._preview.grid(row=1, column=0, sticky="nsew", pady=(4, 0))

        self._dim_label = tk.Label(right, text="", anchor="w",
                                   font=("TkDefaultFont", 8), fg="#666666")
        self._dim_label.grid(row=2, column=0, sticky="w")

    # ------------------------------------------------------------------
    # File list management
    # ------------------------------------------------------------------

    def _add_files(self):
        paths = filedialog.askopenfilenames(
            filetypes=[("Image files", "*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp")]
        )
        for p in paths:
            path = Path(p)
            if path not in self._paths:
                self._paths.append(path)
                self._listbox.insert("end", path.name)
        self._update_count()
        self._schedule_preview()

    def _add_folder(self):
        folder = filedialog.askdirectory()
        if not folder:
            return
        exts = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff", ".tif", ".webp"}
        added = 0
        for p in sorted(Path(folder).iterdir()):
            if p.is_file() and p.suffix.lower() in exts and p not in self._paths:
                self._paths.append(p)
                self._listbox.insert("end", p.name)
                added += 1
        self._update_count()
        if added:
            self._schedule_preview()

    def _remove_selected(self):
        indices = list(self._listbox.curselection())
        for i in reversed(indices):
            self._listbox.delete(i)
            del self._paths[i]
        self._update_count()
        self._schedule_preview()

    def _clear_list(self):
        self._paths.clear()
        self._listbox.delete(0, "end")
        self._update_count()
        self._preview.update_image(None)
        self._dim_label.configure(text="")

    def _update_count(self):
        n = len(self._paths)
        self._count_label.configure(text=f"{n} sprite{'s' if n != 1 else ''}")

    # ------------------------------------------------------------------
    # Settings changes
    # ------------------------------------------------------------------

    def _on_setting_change(self, *_):
        self._schedule_preview()

    def _on_atlas_toggle(self, *_):
        if self._atlas_var.get():
            self._atlas_name_frame.pack(fill="x", pady=(2, 0))
        else:
            self._atlas_name_frame.pack_forget()

    # ------------------------------------------------------------------
    # Debounced preview
    # ------------------------------------------------------------------

    def _schedule_preview(self):
        if self._debounce_id is not None:
            self.root.after_cancel(self._debounce_id)
        self._debounce_id = self.root.after(_DEBOUNCE_MS, self._refresh_preview)

    def _refresh_preview(self):
        self._debounce_id = None
        if not self._paths:
            self._preview.update_image(None)
            self._dim_label.configure(text="")
            return

        cols    = max(1, self._columns_var.get())
        padding = max(0, self._padding_var.get())
        group   = self._group_var.get()

        def worker():
            try:
                sheet, _ = build_spritesheet(
                    self._paths, columns=cols, padding=padding, group=group
                )
                self._queue.put(("preview_ok", sheet))
            except Exception as exc:
                self._queue.put(("preview_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(_POLL_MS, self._poll_preview)

    def _poll_preview(self):
        try:
            msg = self._queue.get_nowait()
            if msg[0] == "preview_ok":
                sheet = msg[1]
                self._preview.update_image(sheet)
                w, h = sheet.size
                self._dim_label.configure(text=f"{w} × {h} px")
            elif msg[0] == "preview_err":
                self._preview.update_image(None)
                self._dim_label.configure(text=f"Error: {msg[1]}")
        except queue.Empty:
            self.root.after(_POLL_MS, self._poll_preview)

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------

    def _on_build(self):
        if self._running:
            return
        if not self._paths:
            messagebox.showwarning("No sprites", "Add sprites to the list first.")
            return

        out_png = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG image", "*.png")],
            initialfile="spritesheet.png",
        )
        if not out_png:
            return

        out_json = None
        if self._atlas_var.get():
            json_name = self._atlas_name_var.get() or "spritesheet.json"
            out_json  = str(Path(out_png).parent / json_name)

        cols      = max(1, self._columns_var.get())
        padding   = max(0, self._padding_var.get())
        group     = self._group_var.get()
        img_fname = Path(out_png).name

        self._running = True
        self._build_btn.configure(state="disabled")
        self._status_label.configure(text="Building…")

        def worker():
            try:
                sheet, atlas = build_spritesheet(
                    self._paths,
                    columns=cols,
                    padding=padding,
                    group=group,
                    output_path=out_png,
                    atlas_path=out_json,
                    image_filename=img_fname,
                )
                self._queue.put(("build_ok", sheet, out_png, out_json))
            except Exception as exc:
                self._queue.put(("build_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(_POLL_MS, self._poll_build)

    def _poll_build(self):
        try:
            msg = self._queue.get_nowait()
            if msg[0] == "build_ok":
                _, sheet, out_png, out_json = msg
                self._preview.update_image(sheet)
                w, h = sheet.size
                self._dim_label.configure(text=f"{w} × {h} px")
                info = f"Saved: {out_png}"
                if out_json:
                    info += f"\nAtlas:  {out_json}"
                self._status_label.configure(text="Done.")
                messagebox.showinfo("Saved", info)
            elif msg[0] == "build_err":
                self._status_label.configure(text=f"Error: {msg[1]}")
                messagebox.showerror("Build failed", msg[1])
            self._running = False
            self._build_btn.configure(state="normal")
        except queue.Empty:
            self.root.after(_POLL_MS, self._poll_build)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _divider(parent, row=None, pack=False):
        f = tk.Frame(parent, height=1, bg="#cccccc")
        if pack:
            f.pack(fill="x", pady=6)
        else:
            f.grid(row=row, column=0, columnspan=2, sticky="ew", pady=6)
