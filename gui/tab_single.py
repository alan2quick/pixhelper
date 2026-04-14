"""
gui/tab_single.py — Single image normalisation tab.

Layout (left | right):
  Left  — DropZone + settings panel
  Right — PreviewCanvas
"""

import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image

from core.processor import (
    normalize,
    validate_target_size,
    PRESET_SIZES,
    FIT_CONTAIN,
    FIT_COVER,
    FIT_STRETCH,
    WHITE_TOLERANCE,
    BG_REMOVE_NONE,
    BG_REMOVE_WHITE,
    BG_REMOVE_BLACK,
    BG_REMOVE_TOLERANCE,
)
from gui.widgets import DropZone, PreviewCanvas, ToggleSwitch, LabeledScale

_DEBOUNCE_MS  = 150
_FIT_OPTIONS  = [FIT_CONTAIN, FIT_COVER, FIT_STRETCH]
_FIT_LABELS   = {"contain": "Contain (pad)", "cover": "Cover (crop)", "stretch": "Stretch"}
_FIT_WARNINGS = {
    FIT_COVER:   "Cover mode centre-crops excess — use with caution.",
    FIT_STRETCH: "Stretch mode distorts aspect ratio.",
}


class SingleTab(tk.Frame):
    def __init__(self, master, root: tk.Tk, **kwargs):
        super().__init__(master, **kwargs)
        self.root = root

        self._source_path: str | None = None
        self._source_image: Image.Image | None = None
        self._debounce_id = None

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
        left = tk.Frame(self, bd=0, padx=8, pady=8)
        left.grid(row=0, column=0, sticky="nsew")

        # Drop zone
        self._drop = DropZone(
            left,
            callback=self._on_file_selected,
            label_text="Drop image here" if True else "Click to browse",
            height=90,
        )
        self._drop.pack(fill="x", pady=(0, 8))

        # Source filename label
        self._src_label = tk.Label(left, text="No file selected", fg="#888888",
                                   font=("TkDefaultFont", 8), anchor="w")
        self._src_label.pack(fill="x")

        tk.Frame(left, height=1, bg="#cccccc").pack(fill="x", pady=6)

        # ---- Target size ----
        tk.Label(left, text="Target size", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")

        size_row = tk.Frame(left)
        size_row.pack(fill="x", pady=(2, 0))

        self._size_preset = tk.StringVar(value="64")
        presets = [str(s) for s in PRESET_SIZES] + ["Custom"]
        preset_menu = tk.OptionMenu(
            size_row, self._size_preset, *presets,
            command=self._on_preset_change,
        )
        preset_menu.config(width=8)
        preset_menu.pack(side="left")

        tk.Label(size_row, text="or").pack(side="left", padx=4)

        self._custom_w = tk.StringVar(value="64")
        self._custom_h = tk.StringVar(value="64")
        tk.Entry(size_row, textvariable=self._custom_w, width=5).pack(side="left")
        tk.Label(size_row, text="×").pack(side="left", padx=2)
        tk.Entry(size_row, textvariable=self._custom_h, width=5).pack(side="left")

        self._custom_w.trace_add("write", self._on_setting_change)
        self._custom_h.trace_add("write", self._on_setting_change)

        self._size_warning = tk.Label(left, text="", fg="#cc7700",
                                      font=("TkDefaultFont", 8), anchor="w",
                                      wraplength=250, justify="left")
        self._size_warning.pack(fill="x")

        tk.Frame(left, height=1, bg="#cccccc").pack(fill="x", pady=6)

        # ---- Fit mode ----
        tk.Label(left, text="Fit mode", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")

        self._fit_var = tk.StringVar(value=FIT_CONTAIN)
        for mode in _FIT_OPTIONS:
            tk.Radiobutton(
                left,
                text=_FIT_LABELS[mode],
                variable=self._fit_var,
                value=mode,
                command=self._on_setting_change,
                anchor="w",
            ).pack(fill="x")

        self._fit_warning = tk.Label(left, text="", fg="#cc7700",
                                     font=("TkDefaultFont", 8), anchor="w",
                                     wraplength=250, justify="left")
        self._fit_warning.pack(fill="x")

        tk.Frame(left, height=1, bg="#cccccc").pack(fill="x", pady=6)

        # ---- White tolerance ----
        self._tolerance_var = tk.IntVar(value=WHITE_TOLERANCE)
        self._tolerance_var.trace_add("write", self._on_setting_change)
        LabeledScale(
            left,
            label="Trim tolerance",
            from_=200, to=255,
            variable=self._tolerance_var,
        ).pack(fill="x")

        tk.Frame(left, height=1, bg="#cccccc").pack(fill="x", pady=6)

        # ---- Background removal ----
        tk.Label(left, text="Remove background", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")

        self._bg_remove_var = tk.StringVar(value=BG_REMOVE_NONE)
        bg_row = tk.Frame(left)
        bg_row.pack(fill="x", pady=(2, 0))
        for value, label in [
            (BG_REMOVE_NONE,  "None"),
            (BG_REMOVE_WHITE, "White"),
            (BG_REMOVE_BLACK, "Black"),
        ]:
            tk.Radiobutton(
                bg_row, text=label,
                variable=self._bg_remove_var, value=value,
                command=self._on_bg_remove_change,
            ).pack(side="left")

        self._bg_tolerance_var = tk.IntVar(value=BG_REMOVE_TOLERANCE)
        self._bg_tolerance_var.trace_add("write", self._on_setting_change)
        self._bg_tolerance_scale = LabeledScale(
            left, label="BG tolerance",
            from_=0, to=80,
            variable=self._bg_tolerance_var,
        )
        # Hidden until a removal mode is chosen

        tk.Frame(left, height=1, bg="#cccccc").pack(fill="x", pady=6)

        # ---- Position / padding ----
        tk.Label(left, text="Position", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")

        self._extra_pad_var = tk.IntVar(value=0)
        self._extra_pad_var.trace_add("write", self._on_setting_change)
        LabeledScale(left, label="Extra padding",
                     from_=0, to=64, variable=self._extra_pad_var).pack(fill="x")

        self._offset_x_var = tk.IntVar(value=0)
        self._offset_x_var.trace_add("write", self._on_setting_change)
        LabeledScale(left, label="Offset X",
                     from_=-64, to=64, variable=self._offset_x_var).pack(fill="x")

        self._offset_y_var = tk.IntVar(value=0)
        self._offset_y_var.trace_add("write", self._on_setting_change)
        LabeledScale(left, label="Offset Y",
                     from_=-64, to=64, variable=self._offset_y_var).pack(fill="x")

        tk.Frame(left, height=1, bg="#cccccc").pack(fill="x", pady=6)

        # ---- Export ----
        self._export_btn = tk.Button(
            left, text="Save normalised PNG…",
            command=self._on_export,
            state="disabled",
        )
        self._export_btn.pack(fill="x", pady=(4, 0))

    def _build_right_panel(self):
        right = tk.Frame(self, bd=0, padx=4, pady=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        tk.Label(right, text="Preview", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).grid(row=0, column=0, sticky="w")

        self._preview = PreviewCanvas(right, bg="#d0d0d0", width=256, height=256)
        self._preview.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        right.rowconfigure(1, weight=1)

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_file_selected(self, path: str):
        try:
            img = Image.open(path).convert("RGBA")
        except Exception as exc:
            messagebox.showerror("Cannot open file", str(exc))
            return
        self._source_path = path
        self._source_image = img
        short = path if len(path) <= 48 else "…" + path[-45:]
        self._src_label.configure(text=short, fg="#333333")
        self._export_btn.configure(state="normal")
        self._schedule_preview()

    def _on_preset_change(self, value):
        if value != "Custom":
            self._custom_w.set(value)
            self._custom_h.set(value)
        self._on_setting_change()

    def _on_setting_change(self, *_):
        self._update_warnings()
        self._schedule_preview()

    def _on_bg_remove_change(self):
        if self._bg_remove_var.get() == BG_REMOVE_NONE:
            self._bg_tolerance_scale.pack_forget()
        else:
            self._bg_tolerance_scale.pack(fill="x")
        self._on_setting_change()

    def _schedule_preview(self):
        if self._debounce_id is not None:
            self.root.after_cancel(self._debounce_id)
        self._debounce_id = self.root.after(_DEBOUNCE_MS, self._refresh_preview)

    def _refresh_preview(self):
        self._debounce_id = None
        if self._source_image is None:
            return
        tw, th = self._target_size()
        if tw is None:
            return
        try:
            result = normalize(
                self._source_path,
                tw, th,
                fit_mode=self._fit_var.get(),
                white_tolerance=self._tolerance_var.get(),
                bg_remove=self._bg_remove_var.get(),
                bg_tolerance=self._bg_tolerance_var.get(),
                extra_pad=self._extra_pad_var.get(),
                offset_x=self._offset_x_var.get(),
                offset_y=self._offset_y_var.get(),
            )
            self._preview.update_image(result)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Warnings
    # ------------------------------------------------------------------

    def _update_warnings(self):
        tw, th = self._target_size()
        if tw is not None:
            warns = validate_target_size(tw, th)
            self._size_warning.configure(text=" ".join(warns))
        else:
            self._size_warning.configure(text="")

        fit = self._fit_var.get()
        self._fit_warning.configure(text=_FIT_WARNINGS.get(fit, ""))

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _on_export(self):
        if self._source_image is None:
            return
        tw, th = self._target_size()
        if tw is None:
            messagebox.showerror("Invalid size", "Enter valid integer dimensions.")
            return

        dest = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG image", "*.png")],
            initialfile="normalised.png",
        )
        if not dest:
            return

        try:
            result = normalize(
                self._source_path,
                tw, th,
                fit_mode=self._fit_var.get(),
                white_tolerance=self._tolerance_var.get(),
                bg_remove=self._bg_remove_var.get(),
                bg_tolerance=self._bg_tolerance_var.get(),
                extra_pad=self._extra_pad_var.get(),
                offset_x=self._offset_x_var.get(),
                offset_y=self._offset_y_var.get(),
            )
            result.save(dest, format="PNG")
            messagebox.showinfo("Saved", f"Saved to:\n{dest}")
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _target_size(self) -> tuple[int | None, int | None]:
        try:
            w = int(self._custom_w.get())
            h = int(self._custom_h.get())
            if w < 1 or h < 1:
                raise ValueError
            return w, h
        except (ValueError, tk.TclError):
            return None, None
