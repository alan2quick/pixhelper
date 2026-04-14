"""
core/spritesheet.py — Spritesheet assembly and Godot atlas JSON export.

All input sprites must be normalised to the same size before assembly.
Grid layout:
    x = col * (sprite_w + padding)
    y = row * (sprite_h + padding)

Auto-grouping by filename prefix: split on the last '_' before a numeric
suffix (e.g. 'warrior_walk_01' → group 'warrior_walk').
"""

import json
import re
from pathlib import Path
from PIL import Image


# ---------------------------------------------------------------------------
# Prefix grouping
# ---------------------------------------------------------------------------

_NUMERIC_SUFFIX_RE = re.compile(r"^(.+)_(\d+)$")


def group_key(stem: str) -> str:
    """
    Return the group prefix for a filename stem.

    'warrior_walk_01' → 'warrior_walk'
    'hero'            → 'hero'   (no numeric suffix → whole stem is the key)
    """
    m = _NUMERIC_SUFFIX_RE.match(stem)
    return m.group(1) if m else stem


def group_sprites(paths: list[Path]) -> dict[str, list[Path]]:
    """
    Return an ordered dict mapping group prefix → sorted list of Paths.
    Ordering within each group is by filename; group order is insertion order
    (i.e. the order in which groups first appear in *paths*).
    """
    groups: dict[str, list[Path]] = {}
    for p in paths:
        key = group_key(p.stem)
        groups.setdefault(key, []).append(p)
    # Sort within each group by stem
    for key in groups:
        groups[key].sort(key=lambda p: p.stem)
    return groups


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def assert_uniform_sizes(images: list[tuple[str, Image.Image]]) -> tuple[int, int]:
    """
    Verify all images share the same dimensions.

    Parameters
    ----------
    images : list of (name, Image) pairs

    Returns
    -------
    (sprite_w, sprite_h) — the common size

    Raises
    ------
    ValueError if sizes differ or the list is empty.
    """
    if not images:
        raise ValueError("Cannot assemble a spritesheet from an empty image list.")

    sizes = {img.size for _, img in images}
    if len(sizes) > 1:
        details = ", ".join(f"{name}={img.size}" for name, img in images)
        raise ValueError(
            f"All sprites must be the same size before assembly. "
            f"Found mixed sizes: {details}"
        )
    return next(iter(sizes))


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------

def assemble(
    images: list[tuple[str, Image.Image]],
    columns: int,
    padding: int = 0,
) -> Image.Image:
    """
    Arrange *images* into a grid and return the composited RGBA spritesheet.

    Parameters
    ----------
    images  : ordered list of (name, Image) — must all be the same size
    columns : number of columns in the grid
    padding : transparent gap between sprites (pixels)

    Returns
    -------
    RGBA Image containing the full spritesheet.
    """
    sprite_w, sprite_h = assert_uniform_sizes(images)
    n = len(images)
    rows = (n + columns - 1) // columns  # ceiling division

    sheet_w = columns * sprite_w + max(0, columns - 1) * padding
    sheet_h = rows    * sprite_h + max(0, rows    - 1) * padding

    sheet = Image.new("RGBA", (sheet_w, sheet_h), (0, 0, 0, 0))

    for idx, (_, img) in enumerate(images):
        col = idx % columns
        row = idx // columns
        x = col * (sprite_w + padding)
        y = row * (sprite_h + padding)
        sheet.paste(img, (x, y), img)

    return sheet


# ---------------------------------------------------------------------------
# Atlas JSON
# ---------------------------------------------------------------------------

def build_atlas(
    images: list[tuple[str, Image.Image]],
    columns: int,
    padding: int = 0,
    image_filename: str = "spritesheet.png",
) -> dict:
    """
    Build a Godot-compatible atlas dict for *images*.

    Schema:
    {
      "meta": {
        "sprite_size": [w, h],
        "columns": <int>,
        "padding": <int>,
        "image": "<filename>"
      },
      "frames": {
        "<name>": {"x": <int>, "y": <int>, "w": <int>, "h": <int>},
        ...
      }
    }
    """
    sprite_w, sprite_h = assert_uniform_sizes(images)

    frames = {}
    for idx, (name, _) in enumerate(images):
        col = idx % columns
        row = idx // columns
        x = col * (sprite_w + padding)
        y = row * (sprite_h + padding)
        frames[name] = {"x": x, "y": y, "w": sprite_w, "h": sprite_h}

    return {
        "meta": {
            "sprite_size": [sprite_w, sprite_h],
            "columns": columns,
            "padding": padding,
            "image": image_filename,
        },
        "frames": frames,
    }


# ---------------------------------------------------------------------------
# High-level helpers
# ---------------------------------------------------------------------------

def load_images(paths: list[Path]) -> list[tuple[str, Image.Image]]:
    """
    Open each path and return (stem, RGBA Image) pairs in the same order.
    Raises on any load failure — caller should handle per CLAUDE.md batch rules.
    """
    result = []
    for p in paths:
        img = Image.open(str(p)).convert("RGBA")
        result.append((p.stem, img))
    return result


def build_spritesheet(
    paths: list[Path],
    columns: int,
    padding: int = 0,
    group: bool = False,
    output_path: str | None = None,
    atlas_path: str | None = None,
    image_filename: str = "spritesheet.png",
) -> tuple[Image.Image, dict]:
    """
    Full spritesheet build: load → (optionally group) → assemble → (optionally save).

    Parameters
    ----------
    paths          : ordered list of normalised sprite Paths
    columns        : grid columns
    padding        : pixel gap between sprites
    group          : if True, re-sort paths by group prefix before assembly
    output_path    : if set, save the PNG here
    atlas_path     : if set, save the atlas JSON here
    image_filename : value used in atlas meta.image

    Returns
    -------
    (sheet Image, atlas dict)
    """
    if group:
        grouped = group_sprites(paths)
        ordered = [p for group_paths in grouped.values() for p in group_paths]
    else:
        ordered = list(paths)

    images = load_images(ordered)
    sheet = assemble(images, columns, padding)
    atlas = build_atlas(images, columns, padding, image_filename)

    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        sheet.save(output_path, format="PNG")

    if atlas_path:
        Path(atlas_path).parent.mkdir(parents=True, exist_ok=True)
        with open(atlas_path, "w", encoding="utf-8") as f:
            json.dump(atlas, f, indent=2)

    return sheet, atlas
