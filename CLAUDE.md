# CLAUDE.md — PixelNorm

Godot sprite normalizer desktop tool. Converts inconsistently-sized pixel art images into standardised PNGs with transparent backgrounds, and assembles spritesheets with optional Godot atlas JSON export.

## Project structure

```
pixelnorm/
├── main.py              # Entry point, launches GUI
├── core/
│   ├── __init__.py
│   ├── processor.py     # Image pipeline: trim → resize → pad
│   ├── batch.py         # Batch processing over folders/file lists
│   └── spritesheet.py   # Spritesheet assembly + atlas JSON export
├── gui/
│   ├── __init__.py
│   ├── app.py           # Root Tkinter window, tab controller
│   ├── tab_single.py    # Single image tab
│   ├── tab_batch.py     # Batch tab
│   ├── tab_sheet.py     # Spritesheet builder tab
│   └── widgets.py       # Reusable widgets (DropZone, PreviewCanvas, ToggleSwitch)
├── tests/
│   ├── test_processor.py
│   ├── test_batch.py
│   └── test_spritesheet.py
├── assets/              # App icon, sample sprites for tests
├── CLAUDE.md
├── README.md
├── requirements.txt
└── build.spec           # PyInstaller spec file
```

## Tech stack

| Layer | Library | Version |
|---|---|---|
| Image processing | Pillow | ≥10.0 |
| GUI | Tkinter (stdlib) | — |
| Distribution | PyInstaller | ≥6.0 |
| Testing | pytest | ≥8.0 |

No other runtime dependencies. All logic lives in `core/`; GUI is a thin wrapper.

## Core image pipeline

The pipeline in `core/processor.py` runs in this fixed order. Do not reorder steps.

1. **Load** — open with `Image.open()`, convert to `RGBA` immediately
2. **Trim** — auto-crop transparent/white borders using `ImageChops` + `getbbox()`
3. **Resize** — scale to fit within target dimensions, preserving aspect ratio, using `Image.NEAREST` (never bilinear/bicubic — blurs pixel art)
4. **Pad** — paste onto a blank `RGBA` canvas of the exact target size, centred with even margins

Key rules:
- Always output `RGBA` PNG regardless of input format
- `Image.NEAREST` is mandatory for all scaling operations
- If the trimmed image already matches the target size exactly, skip resize and pad steps (copy as-is)
- Trim tolerance for "white" is configurable (default: all channels ≥ 250)

## Supported target sizes

Standard presets: `16x16`, `32x32`, `64x64`, `128x128`, `256x256`.
Custom sizes are allowed but must be powers of 2 in both dimensions — enforce this with a validator and show a warning (not a hard error) if the user enters a non-power-of-2 value.

## Fit modes

- **Contain (pad)** — scale down to fit, add transparent padding. Default and recommended.
- **Cover (crop)** — scale up to fill, centre-crop excess. Use with caution warning in UI.
- **Stretch** — force exact dimensions ignoring aspect ratio. Always show a distortion warning.

## Spritesheet assembly (`core/spritesheet.py`)

- All input sprites must be normalised to the same size before assembly — assert this and raise `ValueError` if sizes differ
- Grid layout: `x = col * (sprite_w + padding)`, `y = row * (sprite_h + padding)`
- Auto-grouping by filename prefix: split on the last `_` before a numeric suffix (e.g. `warrior_walk_01` → group `warrior_walk`)
- Output is a single RGBA PNG
- Atlas JSON schema (Godot-compatible):

```json
{
  "meta": {
    "sprite_size": [64, 64],
    "columns": 4,
    "padding": 2,
    "image": "spritesheet.png"
  },
  "frames": {
    "warrior_idle_01": { "x": 0,   "y": 0,  "w": 64, "h": 64 },
    "warrior_idle_02": { "x": 66,  "y": 0,  "w": 64, "h": 64 }
  }
}
```

## Batch processing (`core/batch.py`)

- Accept a list of file paths or a directory path
- Skip files that already match the target size (configurable, default: on)
- Output options: same folder, `./normalized/` subfolder, or user-chosen path
- Filename handling: optional prefix (default: `norm_`), never overwrite input files
- Log per-file results: `OK`, `SKIPPED`, or `ERROR: <reason>`
- Continue processing on per-file errors — never abort the whole batch

## GUI conventions (`gui/`)

- Built with Tkinter only — no ttk themes beyond the default, no third-party GUI libs
- Three tabs: Single / Batch / Spritesheet — implemented as frames swapped in/out, not a `ttk.Notebook`
- Live preview updates on every settings change (debounced, 150ms delay)
- The preview always renders on a checkerboard background to make transparency visible
- All long operations (batch, large spritesheets) run in a `threading.Thread` — never block the main thread
- Progress is reported via a queue polled by `root.after()`

## Drag and drop

Use `tkinterdnd2` if available; gracefully fall back to a "Click to browse" button if not installed. Check at import time and set a module-level `DND_AVAILABLE` flag.

## Running the project

```bash
# Install dependencies
pip install -r requirements.txt

# Run in development
python main.py

# Run tests
pytest tests/

# Build distributable
pyinstaller build.spec
```

`requirements.txt`:
```
Pillow>=10.0
pytest>=8.0
pyinstaller>=6.0
tkinterdnd2>=0.3   # optional drag-and-drop
```

## Building a distributable

```bash
pyinstaller --onefile --windowed --name PixelNorm --icon assets/icon.ico main.py
```

- `--windowed` suppresses the terminal on Windows/macOS
- Output lands in `dist/PixelNorm` (or `dist/PixelNorm.exe` on Windows)
- The `build.spec` file pins these options so `pyinstaller build.spec` is the standard build command

## Testing

Tests live in `tests/` and use pytest. Core pipeline functions must be tested independently of the GUI.

Required test cases in `test_processor.py`:
- Non-square input → correct square output with even padding
- Already-correct size → passthrough unchanged
- White-background input → trimmed before padding
- Fully transparent input → handled without error
- All three fit modes produce correct output dimensions

Run with `pytest tests/ -v`.

## Common pitfalls

**Never use bilinear scaling.** Any `Image.LANCZOS`, `Image.BILINEAR`, or `Image.BICUBIC` call on pixel art produces blurred, incorrect output. Always `Image.NEAREST`.

**Always convert to RGBA on load.** Some inputs are RGB, P (palette), or L (grayscale). Call `.convert("RGBA")` immediately after `Image.open()` before any other operation.

**Trim before resize, not after.** Trimming after resize loses precision — the padding pixels may not be perfectly uniform after scaling.

**Don't overwrite source files.** Batch output always writes to a different filename or folder. This is a hard rule.

**Threading in Tkinter.** Never call any Tkinter widget method from a worker thread. Use a `queue.Queue` and `root.after(50, poll_queue)` to push results back to the main thread.
