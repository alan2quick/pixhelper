"""
gui/widgets.py — Reusable Tkinter widgets.

Widgets
-------
CheckerCanvas   — base canvas that always draws a checkerboard background
PreviewCanvas   — CheckerCanvas + PIL image compositing for transparent previews
DropZone        — drag-and-drop target with graceful fallback to file browser
ToggleSwitch    — custom canvas-based on/off toggle
LabeledScale    — labelled Scale with live numeric readout
"""

import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageTk

# Optional drag-and-drop support
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD  # noqa: F401
    DND_AVAILABLE = True
except ImportError:
    DND_AVAILABLE = False

_CHECKER_LIGHT = "#c8c8c8"
_CHECKER_DARK  = "#909090"
_CHECKER_SIZE  = 8   # pixels per checker square


# ---------------------------------------------------------------------------
# CheckerCanvas
# ---------------------------------------------------------------------------

class CheckerCanvas(tk.Canvas):
    """
    A Canvas that fills its background with a grey checkerboard pattern.
    Call redraw_checker() after resize events to refresh the pattern.
    """

    def __init__(self, master, **kwargs):
        kwargs.setdefault("highlightthickness", 0)
        kwargs.setdefault("bd", 0)
        super().__init__(master, **kwargs)
        self.bind("<Configure>", self._on_configure)
        self._checker_photo = None  # keep reference to avoid GC

    def _on_configure(self, event):
        self.redraw_checker()

    def redraw_checker(self):
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 1 or h < 1:
            return

        # Build checker pattern into a PIL image, then convert to PhotoImage
        pattern = Image.new("RGB", (w, h))
        px = pattern.load()
        s = _CHECKER_SIZE
        light = (200, 200, 200)
        dark  = (144, 144, 144)
        for y in range(h):
            for x in range(w):
                even = ((x // s) + (y // s)) % 2 == 0
                px[x, y] = light if even else dark

        self._checker_photo = ImageTk.PhotoImage(pattern)
        self.create_image(0, 0, anchor="nw", image=self._checker_photo, tags="checker")
        self.tag_lower("checker")


# ---------------------------------------------------------------------------
# PreviewCanvas
# ---------------------------------------------------------------------------

class PreviewCanvas(CheckerCanvas):
    """
    Displays a PIL RGBA image centred on a checkerboard background.

    Usage
    -----
        canvas = PreviewCanvas(parent, width=256, height=256)
        canvas.update_image(pil_image)   # pass None to clear
    """

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self._preview_photo = None
        self._pil_image = None

    def update_image(self, pil_image):
        """Render *pil_image* (RGBA PIL Image or None) onto the checkerboard."""
        self._pil_image = pil_image
        self._render()

    def _render(self):
        self.redraw_checker()
        self.delete("preview")

        if self._pil_image is None:
            return

        cw = self.winfo_width()
        ch = self.winfo_height()
        if cw < 1 or ch < 1:
            return

        img = self._pil_image
        # Scale to fit within canvas while preserving aspect ratio
        iw, ih = img.size
        scale = min(cw / iw, ch / ih, 1.0)  # never upscale beyond natural size
        new_w = max(1, int(iw * scale))
        new_h = max(1, int(ih * scale))
        if (new_w, new_h) != (iw, ih):
            img = img.resize((new_w, new_h), Image.NEAREST)

        self._preview_photo = ImageTk.PhotoImage(img)
        x = (cw - new_w) // 2
        y = (ch - new_h) // 2
        self.create_image(x, y, anchor="nw", image=self._preview_photo, tags="preview")

    def _on_configure(self, event):
        super()._on_configure(event)
        self._render()


# ---------------------------------------------------------------------------
# DropZone
# ---------------------------------------------------------------------------

class DropZone(tk.Frame):
    """
    A rectangular drop target for image files.

    If tkinterdnd2 is available, accepts dragged files.
    Always shows a "Click to browse" button as fallback.

    Parameters
    ----------
    master      : parent widget
    callback    : callable(path: str) — called with the dropped/chosen file path
    filetypes   : list of (label, pattern) tuples for the file dialog
    label_text  : instructional text shown inside the zone
    """

    _BORDER_NORMAL  = "#aaaaaa"
    _BORDER_HOVER   = "#4a90d9"
    _BG             = "#f5f5f5"

    def __init__(
        self,
        master,
        callback,
        filetypes=None,
        label_text=None,
        **kwargs,
    ):
        kwargs.setdefault("relief", "flat")
        kwargs.setdefault("bd", 2)
        kwargs.setdefault("bg", self._BG)
        super().__init__(master, **kwargs)

        self._callback  = callback
        self._filetypes = filetypes or [
            ("Image files", "*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp"),
            ("All files",   "*.*"),
        ]

        if label_text is None:
            label_text = (
                "Drop image here" if DND_AVAILABLE else "Click to browse"
            )

        self._label = tk.Label(
            self,
            text=label_text,
            bg=self._BG,
            fg="#666666",
            font=("TkDefaultFont", 10),
        )
        self._label.pack(expand=True, pady=(12, 4))

        self._btn = tk.Button(
            self,
            text="Browse…",
            command=self._browse,
        )
        self._btn.pack(pady=(0, 12))

        self.configure(highlightbackground=self._BORDER_NORMAL,
                       highlightthickness=2,
                       highlightcolor=self._BORDER_HOVER)

        if DND_AVAILABLE:
            self._register_dnd()

    # ------------------------------------------------------------------
    # Drag-and-drop registration (tkinterdnd2)
    # ------------------------------------------------------------------

    def _register_dnd(self):
        try:
            self.drop_target_register(DND_FILES)
            self.dnd_bind("<<Drop>>",      self._on_drop)
            self.dnd_bind("<<DragEnter>>", self._on_drag_enter)
            self.dnd_bind("<<DragLeave>>", self._on_drag_leave)
            # Register child widgets so drops land correctly when the cursor
            # is over the label or button rather than the frame background.
            for child in (self._label, self._btn):
                try:
                    child.drop_target_register(DND_FILES)
                    child.dnd_bind("<<Drop>>",      self._on_drop)
                    child.dnd_bind("<<DragEnter>>", self._on_drag_enter)
                    child.dnd_bind("<<DragLeave>>", self._on_drag_leave)
                except Exception:
                    pass
        except Exception:
            pass  # silently degrade if DnD setup fails

    def _on_drag_enter(self, event):
        self.configure(highlightbackground=self._BORDER_HOVER)

    def _on_drag_leave(self, event):
        self.configure(highlightbackground=self._BORDER_NORMAL)

    def _on_drop(self, event):
        self.configure(highlightbackground=self._BORDER_NORMAL)
        path = self._parse_drop_data(event.data)
        if path:
            self._callback(path)

    @staticmethod
    def _parse_drop_data(data: str) -> str:
        """
        Parse the first file path from tkinterdnd2 drop data.

        Windows wraps paths-with-spaces in braces: {C:/path with spaces/file.png}
        Multiple files are space-separated (or brace-wrapped each).
        We always return just the first path.
        """
        data = data.strip()
        if data.startswith("{"):
            # Brace-wrapped path — extract content up to the matching close brace
            end = data.find("}")
            return data[1:end] if end != -1 else data[1:]
        # No braces — split on whitespace and take the first token
        return data.split()[0] if data else ""

    # ------------------------------------------------------------------
    # Browse button fallback
    # ------------------------------------------------------------------

    def _browse(self):
        path = filedialog.askopenfilename(filetypes=self._filetypes)
        if path:
            self._callback(path)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_label(self, text: str):
        self._label.configure(text=text)


# ---------------------------------------------------------------------------
# ToggleSwitch
# ---------------------------------------------------------------------------

class ToggleSwitch(tk.Canvas):
    """
    A simple on/off toggle rendered on a Canvas.

    Usage
    -----
        toggle = ToggleSwitch(parent, variable=tk.BooleanVar())
        toggle.pack()

    The supplied BooleanVar is updated on click and can be traced externally.
    If no variable is supplied, an internal one is created.
    """

    _W, _H     = 44, 22
    _ON_BG     = "#4a90d9"
    _OFF_BG    = "#aaaaaa"
    _KNOB_CLR  = "#ffffff"

    def __init__(self, master, variable: tk.BooleanVar | None = None, **kwargs):
        kwargs["width"]  = self._W
        kwargs["height"] = self._H
        kwargs.setdefault("highlightthickness", 0)
        kwargs.setdefault("bd", 0)
        super().__init__(master, **kwargs)

        self._var = variable if variable is not None else tk.BooleanVar(value=False)
        self._var.trace_add("write", self._on_var_change)

        self.bind("<Button-1>", self._on_click)
        self._draw()

    # ------------------------------------------------------------------

    def _draw(self):
        self.delete("all")
        on   = self._var.get()
        bg   = self._ON_BG if on else self._OFF_BG
        w, h = self._W, self._H
        r    = h // 2

        # Track (rounded rectangle via oval + rectangle)
        self.create_oval(0, 0, h, h, fill=bg, outline="")
        self.create_oval(w - h, 0, w, h, fill=bg, outline="")
        self.create_rectangle(r, 0, w - r, h, fill=bg, outline="")

        # Knob
        pad = 3
        if on:
            kx = w - h + pad
        else:
            kx = pad
        self.create_oval(kx, pad, kx + h - 2 * pad, h - pad,
                         fill=self._KNOB_CLR, outline="")

    def _on_click(self, event):
        self._var.set(not self._var.get())

    def _on_var_change(self, *_):
        self._draw()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def variable(self) -> tk.BooleanVar:
        return self._var

    def get(self) -> bool:
        return self._var.get()

    def set(self, value: bool):
        self._var.set(value)


# ---------------------------------------------------------------------------
# LabeledScale
# ---------------------------------------------------------------------------

class LabeledScale(tk.Frame):
    """
    A horizontal Scale with a label on the left and a live value readout.

    Usage
    -----
        scale = LabeledScale(parent, label="Padding", from_=0, to=16, variable=tk.IntVar())
    """

    def __init__(self, master, label: str, from_: int, to: int,
                 variable: tk.IntVar | None = None, **kwargs):
        super().__init__(master, **kwargs)

        self._var = variable if variable is not None else tk.IntVar(value=from_)

        tk.Label(self, text=label, width=12, anchor="w").pack(side="left")

        self._scale = tk.Scale(
            self,
            from_=from_, to=to,
            orient="horizontal",
            variable=self._var,
            showvalue=False,
            length=160,
        )
        self._scale.pack(side="left")

        self._readout = tk.Label(self, text=str(self._var.get()), width=4, anchor="e")
        self._readout.pack(side="left")

        self._var.trace_add("write", self._update_readout)

    def _update_readout(self, *_):
        self._readout.configure(text=str(self._var.get()))

    @property
    def variable(self) -> tk.IntVar:
        return self._var
