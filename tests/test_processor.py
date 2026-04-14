"""
tests/test_processor.py — Unit tests for core/processor.py.

All tests operate on in-memory PIL images; no disk I/O except where
load() itself is under test.
"""

import io
import pytest
from PIL import Image

from core.processor import (
    trim,
    resize,
    pad,
    normalize,
    remove_background,
    apply_offset,
    validate_target_size,
    FIT_CONTAIN,
    FIT_COVER,
    FIT_STRETCH,
    WHITE_TOLERANCE,
    BG_REMOVE_NONE,
    BG_REMOVE_WHITE,
    BG_REMOVE_BLACK,
    BG_REMOVE_TOLERANCE,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def solid_rgba(width: int, height: int, color: tuple) -> Image.Image:
    """Create a solid RGBA image."""
    img = Image.new("RGBA", (width, height), color)
    return img


def save_load(img: Image.Image, path: str) -> None:
    """Save an in-memory image to a temp file for use with normalize()."""
    img.save(path)


def make_tmp_png(tmp_path, img: Image.Image, name: str = "test.png") -> str:
    p = tmp_path / name
    img.save(str(p))
    return str(p)


# ---------------------------------------------------------------------------
# validate_target_size
# ---------------------------------------------------------------------------

def test_validate_power_of_two_no_warnings():
    assert validate_target_size(64, 64) == []


def test_validate_non_power_of_two_warns():
    warnings = validate_target_size(100, 64)
    assert len(warnings) == 1
    assert "100" in warnings[0]


def test_validate_both_non_power_warns_twice():
    warnings = validate_target_size(100, 200)
    assert len(warnings) == 2


# ---------------------------------------------------------------------------
# trim()
# ---------------------------------------------------------------------------

def test_trim_removes_transparent_border():
    # 64x64 canvas, 10px opaque red square centred
    canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    canvas.paste(Image.new("RGBA", (10, 10), (255, 0, 0, 255)), (27, 27))
    result = trim(canvas)
    assert result.size == (10, 10)


def test_trim_removes_white_border():
    # 64x64 white canvas with a red square in the centre
    canvas = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    canvas.paste(Image.new("RGBA", (10, 10), (200, 50, 50, 255)), (27, 27))
    result = trim(canvas)
    assert result.size == (10, 10)


def test_trim_fully_transparent_returns_original():
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    result = trim(img)
    assert result.size == (32, 32)


def test_trim_already_tight_unchanged():
    img = Image.new("RGBA", (16, 16), (255, 0, 0, 255))
    result = trim(img)
    assert result.size == (16, 16)


# ---------------------------------------------------------------------------
# resize()
# ---------------------------------------------------------------------------

def test_resize_contain_non_square_fits_within_target():
    # 80x40 image → contain to 64x64
    img = solid_rgba(80, 40, (255, 0, 0, 255))
    result = resize(img, 64, 64, FIT_CONTAIN)
    w, h = result.size
    assert w <= 64 and h <= 64
    # aspect ratio preserved: w should be ~2×h
    assert abs(w / h - 2.0) < 0.1


def test_resize_contain_preserves_aspect_ratio():
    img = solid_rgba(100, 50, (0, 255, 0, 255))
    result = resize(img, 64, 64, FIT_CONTAIN)
    w, h = result.size
    assert abs(w / h - 2.0) < 0.1


def test_resize_cover_fills_target_exactly():
    img = solid_rgba(80, 40, (0, 0, 255, 255))
    result = resize(img, 64, 64, FIT_COVER)
    assert result.size == (64, 64)


def test_resize_stretch_forces_exact_size():
    img = solid_rgba(37, 91, (0, 255, 255, 255))
    result = resize(img, 64, 64, FIT_STRETCH)
    assert result.size == (64, 64)


def test_resize_unknown_fit_mode_raises():
    img = solid_rgba(32, 32, (0, 0, 0, 255))
    with pytest.raises(ValueError):
        resize(img, 64, 64, "unknown_mode")


# ---------------------------------------------------------------------------
# pad()
# ---------------------------------------------------------------------------

def test_pad_centres_image_in_canvas():
    img = solid_rgba(32, 32, (255, 0, 0, 255))
    result = pad(img, 64, 64)
    assert result.size == (64, 64)
    # corners should be transparent
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((63, 63))[3] == 0
    # centre pixel should be opaque red
    cx, cy = 32, 32
    r, g, b, a = result.getpixel((cx, cy))
    assert a == 255
    assert r == 255 and g == 0 and b == 0


def test_pad_output_is_rgba():
    img = solid_rgba(16, 16, (100, 100, 100, 255))
    result = pad(img, 32, 32)
    assert result.mode == "RGBA"


# ---------------------------------------------------------------------------
# remove_background()
# ---------------------------------------------------------------------------

def test_remove_background_none_is_passthrough():
    img = solid_rgba(16, 16, (255, 255, 255, 255))
    result = remove_background(img, BG_REMOVE_NONE)
    assert result.getpixel((0, 0)) == (255, 255, 255, 255)


def test_remove_white_background_makes_transparent():
    img = solid_rgba(16, 16, (255, 255, 255, 255))
    result = remove_background(img, BG_REMOVE_WHITE)
    assert result.getpixel((0, 0))[3] == 0


def test_remove_white_background_near_white():
    # Pixel just within tolerance (255 - 15 = 240)
    img = solid_rgba(16, 16, (242, 245, 241, 255))
    result = remove_background(img, BG_REMOVE_WHITE, tolerance=15)
    assert result.getpixel((0, 0))[3] == 0


def test_remove_white_background_does_not_affect_coloured_pixel():
    img = solid_rgba(16, 16, (200, 50, 50, 255))
    result = remove_background(img, BG_REMOVE_WHITE)
    assert result.getpixel((0, 0))[3] == 255


def test_remove_black_background_makes_transparent():
    img = solid_rgba(16, 16, (0, 0, 0, 255))
    result = remove_background(img, BG_REMOVE_BLACK)
    assert result.getpixel((0, 0))[3] == 0


def test_remove_black_background_near_black():
    img = solid_rgba(16, 16, (10, 8, 12, 255))
    result = remove_background(img, BG_REMOVE_BLACK, tolerance=15)
    assert result.getpixel((0, 0))[3] == 0


def test_remove_black_background_does_not_affect_coloured_pixel():
    img = solid_rgba(16, 16, (200, 50, 50, 255))
    result = remove_background(img, BG_REMOVE_BLACK)
    assert result.getpixel((0, 0))[3] == 255


def test_remove_background_preserves_existing_transparency():
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    result = remove_background(img, BG_REMOVE_BLACK)
    assert result.getpixel((0, 0))[3] == 0


def test_remove_background_mixed_image():
    # Left half white, right half red
    img = Image.new("RGBA", (16, 8), (0, 0, 0, 0))
    for x in range(8):
        for y in range(8):
            img.putpixel((x, y), (255, 255, 255, 255))
    for x in range(8, 16):
        for y in range(8):
            img.putpixel((x, y), (200, 50, 50, 255))
    result = remove_background(img, BG_REMOVE_WHITE)
    # White side should be transparent
    assert result.getpixel((0, 0))[3] == 0
    # Red side should be opaque
    assert result.getpixel((8, 0))[3] == 255


def test_remove_background_unknown_mode_raises():
    img = solid_rgba(16, 16, (255, 0, 0, 255))
    with pytest.raises(ValueError):
        remove_background(img, "purple")


def test_remove_background_does_not_mutate_original():
    img = solid_rgba(16, 16, (255, 255, 255, 255))
    _ = remove_background(img, BG_REMOVE_WHITE)
    # Original alpha should be unchanged
    assert img.getpixel((0, 0))[3] == 255


# ---------------------------------------------------------------------------
# normalize() with bg_remove
# ---------------------------------------------------------------------------

def test_normalize_bg_remove_white(tmp_path):
    # Wide white canvas with a narrow tall red sprite — contain-mode will
    # leave transparent bars on the sides, confirming bg was removed + trimmed.
    img = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    # 8-wide × 32-tall red bar at centre
    for x in range(28, 36):
        for y in range(16, 48):
            img.putpixel((x, y), (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, bg_remove=BG_REMOVE_WHITE)
    assert result.size == (64, 64)
    assert result.mode == "RGBA"
    # Left edge should be transparent padding (sprite is narrow, not full-width)
    assert result.getpixel((0, 32))[3] == 0


def test_normalize_bg_remove_black(tmp_path):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 255))
    for x in range(28, 36):
        for y in range(16, 48):
            img.putpixel((x, y), (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, bg_remove=BG_REMOVE_BLACK)
    assert result.size == (64, 64)
    assert result.mode == "RGBA"
    assert result.getpixel((0, 32))[3] == 0


# ---------------------------------------------------------------------------
# normalize() — full pipeline via file
# ---------------------------------------------------------------------------

def test_normalize_non_square_input_produces_square_output(tmp_path):
    # 80×40 red rectangle, no white/transparent border — should produce 64×64
    img = solid_rgba(80, 40, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64)
    assert result.size == (64, 64)
    assert result.mode == "RGBA"


def test_normalize_already_correct_size_passthrough(tmp_path):
    img = solid_rgba(64, 64, (0, 128, 255, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64)
    assert result.size == (64, 64)


def test_normalize_white_background_trimmed(tmp_path):
    # White 64x64 canvas with small red square in centre
    canvas = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    canvas.paste(Image.new("RGBA", (8, 8), (200, 50, 50, 255)), (28, 28))
    path = make_tmp_png(tmp_path, canvas)
    result = normalize(path, 64, 64)
    assert result.size == (64, 64)
    # Centre pixel should be opaque (the red sprite content), not white background
    cx, cy = 32, 32
    r, g, b, a = result.getpixel((cx, cy))
    assert a == 255


def test_normalize_fully_transparent_no_error(tmp_path):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    path = make_tmp_png(tmp_path, img)
    # Should not raise; output is a transparent canvas
    result = normalize(path, 64, 64)
    assert result.size == (64, 64)
    assert result.mode == "RGBA"


def test_normalize_contain_correct_dimensions(tmp_path):
    img = solid_rgba(80, 40, (10, 200, 10, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, fit_mode=FIT_CONTAIN)
    assert result.size == (64, 64)


def test_normalize_cover_correct_dimensions(tmp_path):
    img = solid_rgba(80, 40, (10, 200, 10, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, fit_mode=FIT_COVER)
    assert result.size == (64, 64)


def test_normalize_stretch_correct_dimensions(tmp_path):
    img = solid_rgba(80, 40, (10, 200, 10, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, fit_mode=FIT_STRETCH)
    assert result.size == (64, 64)


def test_normalize_contain_padding_is_transparent(tmp_path):
    # Wide image → contain → horizontal bars should be transparent
    img = solid_rgba(64, 16, (255, 0, 0, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, fit_mode=FIT_CONTAIN)
    # Top-left corner should be transparent padding
    assert result.getpixel((0, 0))[3] == 0


def test_normalize_rgb_input_converted_to_rgba(tmp_path):
    img = Image.new("RGB", (32, 32), (255, 0, 0))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64)
    assert result.mode == "RGBA"


# ---------------------------------------------------------------------------
# apply_offset()
# ---------------------------------------------------------------------------

def test_apply_offset_zero_returns_equivalent():
    img = solid_rgba(64, 64, (255, 0, 0, 255))
    result = apply_offset(img, 0, 0)
    assert result.size == img.size
    assert result.getpixel((0, 0)) == (255, 0, 0, 255)


def test_apply_offset_preserves_output_size():
    img = solid_rgba(64, 64, (255, 0, 0, 255))
    for ox, oy in [(10, 0), (0, 10), (-10, 5), (100, 100)]:
        result = apply_offset(img, ox, oy)
        assert result.size == (64, 64), f"size changed for offset ({ox},{oy})"


def test_apply_offset_shift_right():
    # Red pixel at (0,0); shift right 10 → should appear at (10,0)
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    img.putpixel((0, 0), (255, 0, 0, 255))
    result = apply_offset(img, 10, 0)
    assert result.getpixel((10, 0)) == (255, 0, 0, 255)
    assert result.getpixel((0, 0))[3] == 0


def test_apply_offset_shift_down():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    img.putpixel((0, 0), (255, 0, 0, 255))
    result = apply_offset(img, 0, 15)
    assert result.getpixel((0, 15)) == (255, 0, 0, 255)
    assert result.getpixel((0, 0))[3] == 0


def test_apply_offset_shift_left():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    img.putpixel((10, 0), (255, 0, 0, 255))
    result = apply_offset(img, -10, 0)
    assert result.getpixel((0, 0)) == (255, 0, 0, 255)


def test_apply_offset_shift_up():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    img.putpixel((0, 20), (255, 0, 0, 255))
    result = apply_offset(img, 0, -20)
    assert result.getpixel((0, 0)) == (255, 0, 0, 255)


def test_apply_offset_clips_out_of_bounds():
    # Shift right by full width — everything disappears
    img = solid_rgba(64, 64, (255, 0, 0, 255))
    result = apply_offset(img, 64, 0)
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((63, 63))[3] == 0


def test_apply_offset_output_is_rgba():
    img = solid_rgba(32, 32, (0, 255, 0, 255))
    result = apply_offset(img, 5, 5)
    assert result.mode == "RGBA"


# ---------------------------------------------------------------------------
# normalize() with extra_pad
# ---------------------------------------------------------------------------

def test_normalize_extra_pad_output_correct_size(tmp_path):
    img = solid_rgba(32, 32, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, extra_pad=8)
    assert result.size == (64, 64)


def test_normalize_extra_pad_adds_transparent_border(tmp_path):
    # Solid red 32x32 → pad 8px → effective area 48x48 → sprite centred
    img = solid_rgba(32, 32, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, extra_pad=8)
    # All four corners (within 8px) should be transparent
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((63, 0))[3] == 0
    assert result.getpixel((0, 63))[3] == 0
    assert result.getpixel((63, 63))[3] == 0


def test_normalize_extra_pad_sprite_fits_inside_border(tmp_path):
    # With extra_pad=16 on a 64x64 target, sprite must fit in 32x32 centre
    img = solid_rgba(32, 32, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, extra_pad=16)
    # Pixel at (15, 32) — within the 16px left border — must be transparent
    assert result.getpixel((15, 32))[3] == 0
    # Pixel at (32, 32) — centre of canvas — must be opaque
    assert result.getpixel((32, 32))[3] == 255


def test_normalize_extra_pad_zero_unchanged(tmp_path):
    img = solid_rgba(32, 32, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    r_no_pad  = normalize(path, 64, 64, extra_pad=0)
    r_pad_zero = normalize(path, 64, 64)
    assert r_no_pad.tobytes() == r_pad_zero.tobytes()


# ---------------------------------------------------------------------------
# normalize() with offset
# ---------------------------------------------------------------------------

def test_normalize_offset_output_correct_size(tmp_path):
    img = solid_rgba(32, 32, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, offset_x=10, offset_y=-5)
    assert result.size == (64, 64)


def test_normalize_positive_offset_shifts_content(tmp_path):
    # Solid sprite fills entire target → shift right 32 → left half transparent
    img = solid_rgba(64, 64, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, offset_x=32, offset_y=0)
    assert result.getpixel((0, 32))[3] == 0      # left half empty
    assert result.getpixel((63, 32))[3] == 255    # right half filled


def test_normalize_negative_offset_shifts_content(tmp_path):
    img = solid_rgba(64, 64, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, offset_x=-32, offset_y=0)
    assert result.getpixel((63, 32))[3] == 0      # right half empty
    assert result.getpixel((0, 32))[3] == 255     # left half filled


def test_normalize_extra_pad_and_offset_combined(tmp_path):
    img = solid_rgba(32, 32, (200, 50, 50, 255))
    path = make_tmp_png(tmp_path, img)
    result = normalize(path, 64, 64, extra_pad=8, offset_x=8, offset_y=0)
    assert result.size == (64, 64)
    assert result.mode == "RGBA"
