"""
gui/tab_batch.py — Batch processing tab.

Long operations run in a background thread; results are pushed through a
queue.Queue and consumed by root.after() polling.
"""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from core.batch import (
    process_batch,
    OUT_SAME_FOLDER,
    OUT_SUBFOLDER,
    OUT_CUSTOM,
)
from core.processor import (
    PRESET_SIZES,
    FIT_CONTAIN,
    FIT_COVER,
    FIT_STRETCH,
    WHITE_TOLERANCE,
    BG_REMOVE_NONE,
    BG_REMOVE_WHITE,
    BG_REMOVE_BLACK,
    BG_REMOVE_TOLERANCE,
    validate_target_size,
)
from gui.widgets import DropZone, LabeledScale, ToggleSwitch

_DEBOUNCE_MS = 150
_POLL_MS     = 50

_FIT_OPTIONS = [FIT_CONTAIN, FIT_COVER, FIT_STRETCH]
_FIT_LABELS  = {"contain": "Contain (pad)", "cover": "Cover (crop)", "stretch": "Stretch"}

_OUT_OPTIONS = [
    (OUT_SUBFOLDER,  "Subfolder (./normalized/)"),
    (OUT_SAME_FOLDER,"Same folder"),
    (OUT_CUSTOM,     "Custom folder…"),
]

_STATUS_COLORS = {"OK": "#2a7a2a", "SKIPPED": "#888888", "ERROR": "#cc2222"}


class BatchTab(tk.Frame):
    def __init__(self, master, root: tk.Tk, **kwargs):
        super().__init__(master, **kwargs)
        self.root = root

        self._source: str | None = None          # folder or file path
        self._running = False
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue = queue.Queue()
        self._poll_id = None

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

        # Drop zone for folder / files
        self._drop = DropZone(
            left,
            callback=self._on_source_selected,
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp"),
                ("All files",   "*.*"),
            ],
            label_text="Drop folder or images",
            height=80,
        )
        self._drop.pack(fill="x", pady=(0, 4))

        browse_row = tk.Frame(left)
        browse_row.pack(fill="x")
        tk.Button(browse_row, text="Browse folder…",
                  command=self._browse_folder).pack(side="left")
        tk.Button(browse_row, text="Browse files…",
                  command=self._browse_files).pack(side="left", padx=(4, 0))

        self._src_label = tk.Label(left, text="No source selected",
                                   fg="#888888", font=("TkDefaultFont", 8), anchor="w")
        self._src_label.pack(fill="x", pady=(2, 0))

        self._divider(left)

        # ---- Target size ----
        tk.Label(left, text="Target size", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")

        size_row = tk.Frame(left)
        size_row.pack(fill="x", pady=(2, 0))

        self._size_preset = tk.StringVar(value="64")
        presets = [str(s) for s in PRESET_SIZES] + ["Custom"]
        tk.OptionMenu(
            size_row, self._size_preset, *presets,
            command=self._on_preset_change,
        ).pack(side="left")

        tk.Label(size_row, text="or").pack(side="left", padx=4)
        self._custom_w = tk.StringVar(value="64")
        self._custom_h = tk.StringVar(value="64")
        tk.Entry(size_row, textvariable=self._custom_w, width=5).pack(side="left")
        tk.Label(size_row, text="×").pack(side="left", padx=2)
        tk.Entry(size_row, textvariable=self._custom_h, width=5).pack(side="left")

        self._size_warning = tk.Label(left, text="", fg="#cc7700",
                                      font=("TkDefaultFont", 8), anchor="w",
                                      wraplength=250, justify="left")
        self._size_warning.pack(fill="x")

        self._custom_w.trace_add("write", self._on_size_change)
        self._custom_h.trace_add("write", self._on_size_change)

        self._divider(left)

        # ---- Fit mode ----
        tk.Label(left, text="Fit mode", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")
        self._fit_var = tk.StringVar(value=FIT_CONTAIN)
        for mode in _FIT_OPTIONS:
            tk.Radiobutton(
                left, text=_FIT_LABELS[mode],
                variable=self._fit_var, value=mode, anchor="w",
            ).pack(fill="x")

        self._divider(left)

        # ---- White tolerance ----
        self._tolerance_var = tk.IntVar(value=WHITE_TOLERANCE)
        LabeledScale(left, label="Trim tolerance",
                     from_=200, to=255, variable=self._tolerance_var).pack(fill="x")

        self._divider(left)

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
        self._bg_tolerance_scale = LabeledScale(
            left, label="BG tolerance",
            from_=0, to=80,
            variable=self._bg_tolerance_var,
        )
        # Hidden until a removal mode is chosen

        self._divider(left)

        # ---- Position / padding ----
        tk.Label(left, text="Position", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")

        self._extra_pad_var = tk.IntVar(value=0)
        LabeledScale(left, label="Extra padding",
                     from_=0, to=64, variable=self._extra_pad_var).pack(fill="x")

        self._offset_x_var = tk.IntVar(value=0)
        LabeledScale(left, label="Offset X",
                     from_=-64, to=64, variable=self._offset_x_var).pack(fill="x")

        self._offset_y_var = tk.IntVar(value=0)
        LabeledScale(left, label="Offset Y",
                     from_=-64, to=64, variable=self._offset_y_var).pack(fill="x")

        self._divider(left)

        # ---- Output options ----
        tk.Label(left, text="Output", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).pack(fill="x")

        self._out_mode = tk.StringVar(value=OUT_SUBFOLDER)
        for value, label in _OUT_OPTIONS:
            tk.Radiobutton(
                left, text=label,
                variable=self._out_mode, value=value, anchor="w",
                command=self._on_out_mode_change,
            ).pack(fill="x")

        self._custom_out_frame = tk.Frame(left)
        self._custom_out_frame.pack(fill="x")
        tk.Label(self._custom_out_frame, text="Folder:").pack(side="left")
        self._custom_out_var = tk.StringVar()
        self._custom_out_entry = tk.Entry(
            self._custom_out_frame, textvariable=self._custom_out_var, width=14)
        self._custom_out_entry.pack(side="left", padx=(4, 4))
        tk.Button(self._custom_out_frame, text="…",
                  command=self._browse_out_folder).pack(side="left")
        self._custom_out_frame.pack_forget()  # hidden until OUT_CUSTOM selected

        prefix_row = tk.Frame(left)
        prefix_row.pack(fill="x", pady=(4, 0))
        tk.Label(prefix_row, text="Prefix:", width=8, anchor="w").pack(side="left")
        self._prefix_var = tk.StringVar(value="norm_")
        tk.Entry(prefix_row, textvariable=self._prefix_var, width=10).pack(side="left")

        skip_row = tk.Frame(left)
        skip_row.pack(fill="x", pady=(4, 0))
        tk.Label(skip_row, text="Skip matching size:").pack(side="left")
        self._skip_var = tk.BooleanVar(value=True)
        ToggleSwitch(skip_row, variable=self._skip_var).pack(side="left", padx=(6, 0))

        self._divider(left)

        self._run_btn = tk.Button(
            left, text="Run batch",
            command=self._on_run,
            bg="#4a90d9", fg="white",
        )
        self._run_btn.pack(fill="x")

    def _build_right_panel(self):
        right = tk.Frame(self, padx=4, pady=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        # Progress bar
        prog_frame = tk.Frame(right)
        prog_frame.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        prog_frame.columnconfigure(1, weight=1)

        tk.Label(prog_frame, text="Progress:", anchor="w").grid(row=0, column=0, sticky="w")
        self._progress_var = tk.DoubleVar(value=0.0)
        self._progress_bar = tk.Canvas(prog_frame, height=16, bg="#e0e0e0",
                                       highlightthickness=1,
                                       highlightbackground="#aaaaaa")
        self._progress_bar.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self._progress_label = tk.Label(prog_frame, text="0 / 0", width=8, anchor="e")
        self._progress_label.grid(row=0, column=2, padx=(4, 0))

        self._progress_bar.bind("<Configure>", self._redraw_progress)

        # Log area
        tk.Label(right, text="Log", anchor="w",
                 font=("TkDefaultFont", 9, "bold")).grid(row=1, column=0, sticky="nw")

        log_frame = tk.Frame(right)
        log_frame.grid(row=2, column=0, sticky="nsew")
        right.rowconfigure(2, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self._log = tk.Text(log_frame, state="disabled", wrap="none",
                            font=("TkFixedFont", 8), bg="#1e1e1e", fg="#cccccc",
                            insertbackground="white")
        self._log.grid(row=0, column=0, sticky="nsew")

        vsb = tk.Scrollbar(log_frame, command=self._log.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self._log["yscrollcommand"] = vsb.set

        hsb = tk.Scrollbar(log_frame, orient="horizontal", command=self._log.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        self._log["xscrollcommand"] = hsb.set

        # Colour tags
        for status, colour in _STATUS_COLORS.items():
            self._log.tag_configure(status, foreground=colour)

        # Summary label
        self._summary_label = tk.Label(right, text="", anchor="w",
                                       font=("TkDefaultFont", 8))
        self._summary_label.grid(row=3, column=0, sticky="w", pady=(4, 0))

    # ------------------------------------------------------------------
    # Source selection
    # ------------------------------------------------------------------

    def _on_source_selected(self, path: str):
        self._source = path
        short = path if len(path) <= 48 else "…" + path[-45:]
        self._src_label.configure(text=short, fg="#333333")

    def _browse_folder(self):
        path = filedialog.askdirectory()
        if path:
            self._on_source_selected(path)

    def _browse_files(self):
        paths = filedialog.askopenfilenames(
            filetypes=[("Image files", "*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp")]
        )
        if paths:
            # Use the directory of the first selected file as the display path
            self._source = list(paths)
            self._src_label.configure(
                text=f"{len(paths)} file(s) selected", fg="#333333")

    def _browse_out_folder(self):
        path = filedialog.askdirectory()
        if path:
            self._custom_out_var.set(path)

    # ------------------------------------------------------------------
    # Settings change handlers
    # ------------------------------------------------------------------

    def _on_preset_change(self, value):
        if value != "Custom":
            self._custom_w.set(value)
            self._custom_h.set(value)
        self._on_size_change()

    def _on_size_change(self, *_):
        tw, th = self._target_size()
        if tw is not None:
            warns = validate_target_size(tw, th)
            self._size_warning.configure(text=" ".join(warns))
        else:
            self._size_warning.configure(text="")

    def _on_out_mode_change(self):
        if self._out_mode.get() == OUT_CUSTOM:
            self._custom_out_frame.pack(fill="x", pady=(2, 0))
        else:
            self._custom_out_frame.pack_forget()

    def _on_bg_remove_change(self):
        if self._bg_remove_var.get() == BG_REMOVE_NONE:
            self._bg_tolerance_scale.pack_forget()
        else:
            self._bg_tolerance_scale.pack(fill="x")

    # ------------------------------------------------------------------
    # Run batch
    # ------------------------------------------------------------------

    def _on_run(self):
        if self._running:
            return
        if self._source is None:
            messagebox.showwarning("No source", "Select a folder or files first.")
            return
        tw, th = self._target_size()
        if tw is None:
            messagebox.showerror("Invalid size", "Enter valid integer dimensions.")
            return
        if self._out_mode.get() == OUT_CUSTOM and not self._custom_out_var.get():
            messagebox.showwarning("No output folder", "Choose a custom output folder.")
            return

        self._clear_log()
        self._set_progress(0, 0)
        self._summary_label.configure(text="Running…")
        self._run_btn.configure(state="disabled")
        self._running = True

        kwargs = dict(
            source=self._source,
            target_w=tw,
            target_h=th,
            fit_mode=self._fit_var.get(),
            white_tolerance=self._tolerance_var.get(),
            bg_remove=self._bg_remove_var.get(),
            bg_tolerance=self._bg_tolerance_var.get(),
            extra_pad=self._extra_pad_var.get(),
            offset_x=self._offset_x_var.get(),
            offset_y=self._offset_y_var.get(),
            skip_existing=self._skip_var.get(),
            out_mode=self._out_mode.get(),
            out_dir=self._custom_out_var.get() or None,
            prefix=self._prefix_var.get(),
            progress_callback=self._queue_progress,
        )

        self._thread = threading.Thread(target=self._run_worker, kwargs=kwargs, daemon=True)
        self._thread.start()
        self._poll_id = self.root.after(_POLL_MS, self._poll_queue)

    def _run_worker(self, **kwargs):
        try:
            results = process_batch(**kwargs)
            self._queue.put(("done", results))
        except Exception as exc:
            self._queue.put(("error", str(exc)))

    def _queue_progress(self, current: int, total: int, entry: dict):
        self._queue.put(("progress", current, total, entry))

    def _poll_queue(self):
        try:
            while True:
                msg = self._queue.get_nowait()
                kind = msg[0]

                if kind == "progress":
                    _, current, total, entry = msg
                    self._set_progress(current, total)
                    self._log_entry(entry)

                elif kind == "done":
                    _, results = msg
                    self._on_batch_done(results)
                    return

                elif kind == "error":
                    _, reason = msg
                    messagebox.showerror("Batch error", reason)
                    self._finish_run()
                    return

        except queue.Empty:
            pass

        self._poll_id = self.root.after(_POLL_MS, self._poll_queue)

    def _on_batch_done(self, results: list[dict]):
        ok      = sum(1 for r in results if r["status"] == "OK")
        skipped = sum(1 for r in results if r["status"] == "SKIPPED")
        errors  = sum(1 for r in results if r["status"] == "ERROR")
        total   = len(results)
        self._summary_label.configure(
            text=f"Done — {total} files: {ok} OK, {skipped} skipped, {errors} errors"
        )
        self._finish_run()

    def _finish_run(self):
        self._running = False
        self._run_btn.configure(state="normal")

    # ------------------------------------------------------------------
    # Progress bar helpers
    # ------------------------------------------------------------------

    def _set_progress(self, current: int, total: int):
        self._progress_label.configure(text=f"{current} / {total}")
        self._current = current
        self._total   = total
        self._redraw_progress()

    def _redraw_progress(self, event=None):
        w = self._progress_bar.winfo_width()
        h = self._progress_bar.winfo_height()
        self._progress_bar.delete("bar")
        total   = getattr(self, "_total",   0)
        current = getattr(self, "_current", 0)
        if total > 0 and w > 1:
            fill_w = max(0, int(w * current / total))
            self._progress_bar.create_rectangle(
                0, 0, fill_w, h, fill="#4a90d9", outline="", tags="bar"
            )

    # ------------------------------------------------------------------
    # Log helpers
    # ------------------------------------------------------------------

    def _clear_log(self):
        self._log.configure(state="normal")
        self._log.delete("1.0", "end")
        self._log.configure(state="disabled")

    def _log_entry(self, entry: dict):
        status = entry["status"]
        path   = entry["path"]
        reason = entry.get("reason") or ""

        if status == "OK":
            line = f"OK       {Path(path).name}\n"
        elif status == "SKIPPED":
            line = f"SKIPPED  {Path(path).name}\n"
        else:
            line = f"ERROR    {Path(path).name}  — {reason}\n"

        self._log.configure(state="normal")
        start = self._log.index("end-1c")
        self._log.insert("end", line)
        end = self._log.index("end-1c")
        self._log.tag_add(status, start, end)
        self._log.see("end")
        self._log.configure(state="disabled")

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

    @staticmethod
    def _divider(parent):
        tk.Frame(parent, height=1, bg="#cccccc").pack(fill="x", pady=6)
