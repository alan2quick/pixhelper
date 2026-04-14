"""
tests/test_spritesheet.py — Unit tests for core/spritesheet.py.
"""

import json
from pathlib import Path
from PIL import Image
import pytest

from core.spritesheet import (
    group_key,
    group_sprites,
    assert_uniform_sizes,
    assemble,
    build_atlas,
    load_images,
    build_spritesheet,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def solid(size=(64, 64), color=(255, 0, 0, 255)) -> Image.Image:
    return Image.new("RGBA", size, color)


def named(name: str, size=(64, 64), color=(255, 0, 0, 255)):
    return (name, solid(size, color))


def make_sprite(path: Path, size=(64, 64), color=(255, 0, 0, 255)) -> Path:
    img = Image.new("RGBA", size, color)
    img.save(str(path))
    return path


# ---------------------------------------------------------------------------
# group_key()
# ---------------------------------------------------------------------------

def test_group_key_numeric_suffix():
    assert group_key("warrior_walk_01") == "warrior_walk"


def test_group_key_no_numeric_suffix():
    assert group_key("hero") == "hero"


def test_group_key_single_numeric_suffix():
    assert group_key("sprite_3") == "sprite"


def test_group_key_multiple_underscores():
    assert group_key("a_b_c_04") == "a_b_c"


def test_group_key_non_numeric_last_segment():
    assert group_key("warrior_walk") == "warrior_walk"


# ---------------------------------------------------------------------------
# group_sprites()
# ---------------------------------------------------------------------------

def test_group_sprites_groups_correctly(tmp_path):
    paths = [
        tmp_path / "warrior_walk_01.png",
        tmp_path / "warrior_walk_02.png",
        tmp_path / "warrior_idle_01.png",
    ]
    for p in paths:
        make_sprite(p)
    groups = group_sprites([Path(p) for p in paths])
    assert set(groups.keys()) == {"warrior_walk", "warrior_idle"}
    assert len(groups["warrior_walk"]) == 2
    assert len(groups["warrior_idle"]) == 1


def test_group_sprites_sorted_within_group(tmp_path):
    paths = [tmp_path / f"hero_{i:02d}.png" for i in [3, 1, 2]]
    for p in paths:
        make_sprite(p)
    groups = group_sprites([Path(p) for p in paths])
    stems = [p.stem for p in groups["hero"]]
    assert stems == sorted(stems)


def test_group_sprites_preserves_group_insertion_order(tmp_path):
    for name in ["b_01", "a_01", "c_01"]:
        make_sprite(tmp_path / f"{name}.png")
    paths = [tmp_path / "b_01.png", tmp_path / "a_01.png", tmp_path / "c_01.png"]
    groups = group_sprites([Path(p) for p in paths])
    assert list(groups.keys()) == ["b", "a", "c"]


# ---------------------------------------------------------------------------
# assert_uniform_sizes()
# ---------------------------------------------------------------------------

def test_assert_uniform_sizes_passes_when_equal():
    images = [named("a"), named("b"), named("c")]
    size = assert_uniform_sizes(images)
    assert size == (64, 64)


def test_assert_uniform_sizes_raises_on_mixed():
    images = [named("a", size=(64, 64)), named("b", size=(32, 32))]
    with pytest.raises(ValueError, match="mixed sizes"):
        assert_uniform_sizes(images)


def test_assert_uniform_sizes_raises_on_empty():
    with pytest.raises(ValueError, match="empty"):
        assert_uniform_sizes([])


# ---------------------------------------------------------------------------
# assemble()
# ---------------------------------------------------------------------------

def test_assemble_sheet_dimensions_no_padding():
    # 4 sprites 64x64, 2 columns → 128x128
    images = [named(f"s{i}") for i in range(4)]
    sheet = assemble(images, columns=2, padding=0)
    assert sheet.size == (128, 128)


def test_assemble_sheet_dimensions_with_padding():
    # 4 sprites 64x64, 2 columns, 2px padding
    # width  = 2*64 + 1*2 = 130
    # height = 2*64 + 1*2 = 130
    images = [named(f"s{i}") for i in range(4)]
    sheet = assemble(images, columns=2, padding=2)
    assert sheet.size == (130, 130)


def test_assemble_single_column():
    images = [named(f"s{i}") for i in range(3)]
    sheet = assemble(images, columns=1, padding=0)
    assert sheet.size == (64, 192)


def test_assemble_partial_last_row():
    # 5 sprites, 3 columns → 2 rows (3+2), sheet is 3*64 × 2*64
    images = [named(f"s{i}") for i in range(5)]
    sheet = assemble(images, columns=3, padding=0)
    assert sheet.size == (192, 128)


def test_assemble_output_is_rgba():
    images = [named("a")]
    sheet = assemble(images, columns=1)
    assert sheet.mode == "RGBA"


def test_assemble_pixel_placement():
    # First sprite is red, second is green; 2 columns, no padding
    red   = Image.new("RGBA", (32, 32), (255, 0, 0, 255))
    green = Image.new("RGBA", (32, 32), (0, 255, 0, 255))
    images = [("r", red), ("g", green)]
    sheet = assemble(images, columns=2, padding=0)
    # Top-left → red
    assert sheet.getpixel((0, 0)) == (255, 0, 0, 255)
    # Top at x=32 → green
    assert sheet.getpixel((32, 0)) == (0, 255, 0, 255)


def test_assemble_raises_on_mixed_sizes():
    images = [named("a", size=(64, 64)), named("b", size=(32, 32))]
    with pytest.raises(ValueError):
        assemble(images, columns=2)


def test_assemble_padding_pixels_are_transparent():
    red = Image.new("RGBA", (32, 32), (255, 0, 0, 255))
    images = [("a", red), ("b", red)]
    sheet = assemble(images, columns=2, padding=4)
    # Pixel at x=32 (in the padding gap) should be transparent
    assert sheet.getpixel((32, 0))[3] == 0


# ---------------------------------------------------------------------------
# build_atlas()
# ---------------------------------------------------------------------------

def test_build_atlas_meta_fields():
    images = [named(f"s{i}") for i in range(4)]
    atlas = build_atlas(images, columns=2, padding=2, image_filename="out.png")
    meta = atlas["meta"]
    assert meta["sprite_size"] == [64, 64]
    assert meta["columns"] == 2
    assert meta["padding"] == 2
    assert meta["image"] == "out.png"


def test_build_atlas_frame_count():
    images = [named(f"s{i}") for i in range(6)]
    atlas = build_atlas(images, columns=3)
    assert len(atlas["frames"]) == 6


def test_build_atlas_frame_coordinates_no_padding():
    images = [named("warrior_idle_01"), named("warrior_idle_02")]
    atlas = build_atlas(images, columns=2, padding=0)
    assert atlas["frames"]["warrior_idle_01"] == {"x": 0,  "y": 0, "w": 64, "h": 64}
    assert atlas["frames"]["warrior_idle_02"] == {"x": 64, "y": 0, "w": 64, "h": 64}


def test_build_atlas_frame_coordinates_with_padding():
    images = [named("a"), named("b")]
    atlas = build_atlas(images, columns=2, padding=2)
    assert atlas["frames"]["a"]["x"] == 0
    assert atlas["frames"]["b"]["x"] == 66  # 64 + 2


def test_build_atlas_second_row_y_offset():
    images = [named(f"s{i}") for i in range(3)]
    atlas = build_atlas(images, columns=2, padding=0)
    # s2 is on row 1, col 0
    assert atlas["frames"]["s2"]["y"] == 64
    assert atlas["frames"]["s2"]["x"] == 0


def test_build_atlas_json_serialisable():
    images = [named(f"s{i}") for i in range(4)]
    atlas = build_atlas(images, columns=2)
    # Should not raise
    json.dumps(atlas)


# ---------------------------------------------------------------------------
# build_spritesheet() — integration
# ---------------------------------------------------------------------------

def test_build_spritesheet_saves_png(tmp_path):
    paths = [make_sprite(tmp_path / f"s{i}.png") for i in range(4)]
    out_png  = str(tmp_path / "sheet.png")
    out_json = str(tmp_path / "sheet.json")
    sheet, atlas = build_spritesheet(
        paths, columns=2, output_path=out_png, atlas_path=out_json
    )
    assert Path(out_png).exists()
    assert Path(out_json).exists()


def test_build_spritesheet_output_dimensions(tmp_path):
    paths = [make_sprite(tmp_path / f"s{i}.png") for i in range(4)]
    sheet, _ = build_spritesheet(paths, columns=2, padding=0)
    assert sheet.size == (128, 128)


def test_build_spritesheet_atlas_json_valid(tmp_path):
    paths = [make_sprite(tmp_path / f"s{i}.png") for i in range(4)]
    out_json = str(tmp_path / "atlas.json")
    _, atlas = build_spritesheet(
        paths, columns=2, atlas_path=out_json, image_filename="sheet.png"
    )
    with open(out_json) as f:
        loaded = json.load(f)
    assert loaded["meta"]["image"] == "sheet.png"
    assert len(loaded["frames"]) == 4


def test_build_spritesheet_grouping_reorders(tmp_path):
    # b group comes before a group in path list; with group=True they stay in insertion order
    paths = [
        make_sprite(tmp_path / "b_01.png", color=(0, 0, 255, 255)),
        make_sprite(tmp_path / "b_02.png", color=(0, 0, 200, 255)),
        make_sprite(tmp_path / "a_01.png", color=(255, 0, 0, 255)),
    ]
    sheet, atlas = build_spritesheet(paths, columns=3, group=True)
    frame_names = list(atlas["frames"].keys())
    # b group should appear before a group
    assert frame_names.index("b_01") < frame_names.index("a_01")


def test_build_spritesheet_raises_on_mixed_sizes(tmp_path):
    p1 = make_sprite(tmp_path / "a.png", size=(64, 64))
    p2 = make_sprite(tmp_path / "b.png", size=(32, 32))
    with pytest.raises(ValueError):
        build_spritesheet([p1, p2], columns=2)
