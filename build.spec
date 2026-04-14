# build.spec — PyInstaller spec for PixelNorm
#
# Standard build:
#   pyinstaller build.spec
#
# One-off rebuild from scratch:
#   pyinstaller --clean build.spec

import sys
from pathlib import Path

block_cipher = None

ROOT = Path(SPECPATH)

# ---------------------------------------------------------------------------
# Data files bundled into the app
# ---------------------------------------------------------------------------

datas = [
    # (source_glob_or_path, dest_dir_inside_bundle)
    (str(ROOT / "assets"), "assets"),
]

# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------

hidden_imports = [
    # Pillow format plugins — PIL lazy-loads these; PyInstaller misses them
    "PIL._imaging",
    "PIL.PngImagePlugin",
    "PIL.JpegImagePlugin",
    "PIL.BmpImagePlugin",
    "PIL.GifImagePlugin",
    "PIL.TiffImagePlugin",
    "PIL.WebPImagePlugin",
    "PIL.IcoImagePlugin",
    # tkinter support modules
    "tkinter",
    "tkinter.filedialog",
    "tkinter.messagebox",
    # Optional DnD — include if installed; no-op if absent
    "tkinterdnd2",
]

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Keep the bundle lean — nothing from these is needed at runtime
        "matplotlib",
        "numpy",
        "scipy",
        "pandas",
        "IPython",
        "jupyter",
        "pytest",
        "setuptools",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# ---------------------------------------------------------------------------
# One-file executable
# ---------------------------------------------------------------------------

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="PixelNorm",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,          # compress if UPX is on PATH; silently skipped if not
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,     # --windowed: no terminal window on Windows/macOS
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icon.ico"),
)
