"""
gui/app.py — Root Tkinter window and tab controller.

Three tabs (Single / Batch / Spritesheet) are implemented as Frames that are
shown/hidden via pack/pack_forget — not ttk.Notebook.
"""

import tkinter as tk

from gui.widgets import DND_AVAILABLE

# Tab modules — imported here so they are initialised with the root window
from gui.tab_single import SingleTab
from gui.tab_batch import BatchTab
from gui.tab_sheet import SpritesheetTab

_APP_TITLE  = "PixelNorm"
_MIN_WIDTH  = 700
_MIN_HEIGHT = 520

_TAB_NAMES = ["Single", "Batch", "Spritesheet"]

_TAB_BTN_ACTIVE   = {"relief": "flat",   "bg": "#4a90d9", "fg": "#ffffff", "bd": 0}
_TAB_BTN_INACTIVE = {"relief": "flat",   "bg": "#e0e0e0", "fg": "#333333", "bd": 0}


def _make_root() -> tk.Tk:
    """Create and configure the root Tk window."""
    if DND_AVAILABLE:
        # tkinterdnd2 requires its own Tk subclass
        from tkinterdnd2 import TkinterDnD
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()

    root.title(_APP_TITLE)
    root.minsize(_MIN_WIDTH, _MIN_HEIGHT)
    root.geometry(f"{_MIN_WIDTH}x{_MIN_HEIGHT}")
    try:
        root.iconbitmap("assets/icon.ico")
    except Exception:
        pass  # icon is optional

    return root


class App:
    """
    Application shell.

    Attributes
    ----------
    root        : the Tk root window
    tabs        : dict mapping tab name → tab Frame instance
    active_tab  : name of the currently visible tab
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.active_tab: str = _TAB_NAMES[0]
        self._tab_buttons: dict[str, tk.Button] = {}
        self._build_ui()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        self._build_tab_bar()
        self._build_tab_frames()
        self._show_tab(self.active_tab)

    def _build_tab_bar(self):
        bar = tk.Frame(self.root, bg="#e0e0e0", height=36)
        bar.pack(side="top", fill="x")
        bar.pack_propagate(False)

        for name in _TAB_NAMES:
            btn = tk.Button(
                bar,
                text=name,
                width=12,
                cursor="hand2",
                command=lambda n=name: self._show_tab(n),
                **_TAB_BTN_INACTIVE,
            )
            btn.pack(side="left", padx=(4, 0), pady=4, ipady=4)
            self._tab_buttons[name] = btn

        if not DND_AVAILABLE:
            tk.Label(
                bar,
                text="(install tkinterdnd2 for drag-and-drop)",
                bg="#e0e0e0",
                fg="#999999",
                font=("TkDefaultFont", 8),
            ).pack(side="right", padx=8)

    def _build_tab_frames(self):
        container = tk.Frame(self.root)
        container.pack(side="top", fill="both", expand=True)

        self.tabs = {
            "Single":      SingleTab(container,      self.root),
            "Batch":       BatchTab(container,        self.root),
            "Spritesheet": SpritesheetTab(container,  self.root),
        }
        # All frames share the same grid cell; only one is visible at a time
        for tab in self.tabs.values():
            tab.grid(row=0, column=0, sticky="nsew")

        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------------
    # Tab switching
    # ------------------------------------------------------------------

    def _show_tab(self, name: str):
        self.active_tab = name
        self.tabs[name].tkraise()

        for tab_name, btn in self._tab_buttons.items():
            if tab_name == name:
                btn.configure(**_TAB_BTN_ACTIVE)
            else:
                btn.configure(**_TAB_BTN_INACTIVE)


def run():
    """Entry point — create root, build App, start mainloop."""
    root = _make_root()
    App(root)
    root.mainloop()
