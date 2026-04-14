"""
core/batch.py — Batch processing over folders or file lists.

Processes each file through the normalize pipeline and writes output to a
configurable destination. Never overwrites source files.

Log statuses per file:
  OK       — processed and saved successfully
  SKIPPED  — file already matches target size (when skip_existing=True)
  ERROR    — processing failed; reason appended
"""

import os
from pathlib import Path
from PIL import Image

from core.processor import (
    normalize,
    FIT_CONTAIN,
    WHITE_TOLERANCE,
    BG_REMOVE_NONE,
    BG_REMOVE_TOLERANCE,
    # extra_pad and offset default to 0 — no need to import constants
)

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff", ".tif", ".webp"}

# Output destination modes
OUT_SAME_FOLDER   = "same"       # write beside the source file
OUT_SUBFOLDER     = "subfolder"  # write into <source_dir>/normalized/
OUT_CUSTOM        = "custom"     # write into a user-specified directory


def collect_files(source) -> list[Path]:
    """
    Return a sorted list of image file Paths from *source*.

    *source* may be:
      - a str or Path pointing to a directory  → all supported images inside it
      - a str or Path pointing to a single file → [that file]
      - a list of str/Path                      → each item resolved as above
    """
    if isinstance(source, (str, Path)):
        source = Path(source)
        if source.is_dir():
            paths = sorted(
                p for p in source.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
            )
            return paths
        elif source.is_file():
            return [source]
        else:
            return []

    # Treat as iterable of paths
    result = []
    for item in source:
        result.extend(collect_files(item))
    return result


def _output_path(
    src: Path,
    out_mode: str,
    out_dir: str | None,
    prefix: str,
) -> Path:
    """
    Derive the output file path for *src* given the output options.
    Always writes a PNG regardless of input extension.
    Guarantees the output path != source path.
    """
    stem = src.stem
    out_name = f"{prefix}{stem}.png"

    if out_mode == OUT_SAME_FOLDER:
        dest = src.parent / out_name
    elif out_mode == OUT_SUBFOLDER:
        dest = src.parent / "normalized" / out_name
    elif out_mode == OUT_CUSTOM:
        if not out_dir:
            raise ValueError("out_dir must be set when out_mode=OUT_CUSTOM")
        dest = Path(out_dir) / out_name
    else:
        raise ValueError(f"Unknown out_mode: {out_mode!r}")

    # Safety: never point at the source file
    if dest.resolve() == src.resolve():
        dest = dest.parent / f"{prefix}_out_{stem}.png"

    return dest


def process_batch(
    source,
    target_w: int,
    target_h: int,
    fit_mode: str = FIT_CONTAIN,
    white_tolerance: int = WHITE_TOLERANCE,
    bg_remove: str = BG_REMOVE_NONE,
    bg_tolerance: int = BG_REMOVE_TOLERANCE,
    extra_pad: int = 0,
    offset_x: int = 0,
    offset_y: int = 0,
    skip_existing: bool = True,
    out_mode: str = OUT_SUBFOLDER,
    out_dir: str | None = None,
    prefix: str = "norm_",
    progress_callback=None,
) -> list[dict]:
    """
    Process all images in *source* through the normalisation pipeline.

    Parameters
    ----------
    source          : directory path, file path, or list of paths
    target_w/h      : output dimensions
    fit_mode        : FIT_CONTAIN | FIT_COVER | FIT_STRETCH
    white_tolerance : passed to normalize()
    bg_remove       : BG_REMOVE_NONE | BG_REMOVE_WHITE | BG_REMOVE_BLACK
    bg_tolerance    : passed to remove_background()
    extra_pad       : transparent border around the sprite (pixels)
    offset_x        : shift result right (+) or left (-) in pixels
    offset_y        : shift result down (+) or up (-) in pixels
    skip_existing   : skip files whose current size already matches target
    out_mode        : OUT_SAME_FOLDER | OUT_SUBFOLDER | OUT_CUSTOM
    out_dir         : required when out_mode=OUT_CUSTOM
    prefix          : filename prefix for output files (default "norm_")
    progress_callback : optional callable(current, total, entry) called after
                        each file is processed

    Returns
    -------
    list of dicts, one per input file:
        {
          "path":   str,   # absolute source path
          "status": str,   # "OK" | "SKIPPED" | "ERROR"
          "output": str,   # absolute output path (OK only, else None)
          "reason": str,   # error message (ERROR only, else None)
        }
    """
    files = collect_files(source)
    results = []
    total = len(files)

    for i, src in enumerate(files):
        entry = {
            "path":   str(src.resolve()),
            "status": None,
            "output": None,
            "reason": None,
        }

        try:
            # Check skip condition without opening the full image
            if skip_existing:
                with Image.open(src) as probe:
                    if probe.size == (target_w, target_h):
                        entry["status"] = "SKIPPED"
                        results.append(entry)
                        if progress_callback:
                            progress_callback(i + 1, total, entry)
                        continue

            # Run pipeline
            img = normalize(
                str(src),
                target_w,
                target_h,
                fit_mode=fit_mode,
                white_tolerance=white_tolerance,
                bg_remove=bg_remove,
                bg_tolerance=bg_tolerance,
                extra_pad=extra_pad,
                offset_x=offset_x,
                offset_y=offset_y,
            )

            # Determine and create output path
            dest = _output_path(src, out_mode, out_dir, prefix)
            dest.parent.mkdir(parents=True, exist_ok=True)
            img.save(str(dest), format="PNG")

            entry["status"] = "OK"
            entry["output"] = str(dest.resolve())

        except Exception as exc:
            entry["status"] = "ERROR"
            entry["reason"] = str(exc)

        results.append(entry)
        if progress_callback:
            progress_callback(i + 1, total, entry)

    return results
