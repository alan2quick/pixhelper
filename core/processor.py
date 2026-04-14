"""
core/processor.py — Image normalisation pipeline.

Pipeline order (fixed, do not reorder):
  1. Load         — open + convert to RGBA
  2. Remove bg    — optionally replace white/black pixels with transparency
  3. Trim         — auto-crop transparent/white borders
  4. Resize       — scale to fit within target, NEAREST only
  5. Pad          — centre onto exact target canvas
"""

from PIL import Image, ImageChops

# Valid preset sizes and fit mode constants
PRESET_SIZES = [16, 32, 64, 128, 256]
FIT_CONTAIN = "contain"  # scale down to fit, pad remainder
FIT_COVER   = "cover"    # scale up to fill, centre-crop excess
FIT_STRETCH = "stretch"  # force exact dimensions, ignore aspect ratio

WHITE_TOLERANCE = 250  # channels >= this are considered "white"

# Background removal mode constants
BG_REMOVE_NONE  = "none"   # no background removal
BG_REMOVE_WHITE = "white"  # replace near-white pixels with transparency
BG_REMOVE_BLACK = "black"  # replace near-black pixels with transparency

BG_REMOVE_TOLERANCE = 15   # default tolerance for black/white bg removal


def is_power_of_two(n: int) -> bool:
    return n > 0 and (n & (n - 1)) == 0


def validate_target_size(width: int, height: int) -> list[str]:
    """Return a list of warning strings (empty = no warnings)."""
    warnings = []
    if not is_power_of_two(width):
        warnings.append(f"Width {width} is not a power of 2.")
    if not is_power_of_two(height):
        warnings.append(f"Height {height} is not a power of 2.")
    return warnings


# ---------------------------------------------------------------------------
# Step 1 — Load
# ---------------------------------------------------------------------------

def load(path: str) -> Image.Image:
    """Open an image from *path* and convert to RGBA."""
    img = Image.open(path)
    return img.convert("RGBA")


# ---------------------------------------------------------------------------
# Step 2 — Remove background
# ---------------------------------------------------------------------------

def remove_background(
    img: Image.Image,
    mode: str = BG_REMOVE_NONE,
    tolerance: int = BG_REMOVE_TOLERANCE,
) -> Image.Image:
    """
    Replace near-white or near-black pixels with full transparency.

    Parameters
    ----------
    img       : RGBA source image
    mode      : BG_REMOVE_WHITE | BG_REMOVE_BLACK | BG_REMOVE_NONE
    tolerance : how far from pure white (255) or pure black (0) a channel
                value may be and still qualify as background.
                White: R,G,B all >= (255 - tolerance)
                Black: R,G,B all <= tolerance

    Returns the modified image (new object; original is unchanged).
    Pixels that are already transparent are left as-is.
    """
    if mode == BG_REMOVE_NONE:
        return img

    r, g, b, a = img.split()

    if mode == BG_REMOVE_WHITE:
        threshold = 255 - tolerance
        def _qualifies(v):
            return 255 if v >= threshold else 0
    elif mode == BG_REMOVE_BLACK:
        def _qualifies(v):
            return 255 if v <= tolerance else 0
    else:
        raise ValueError(f"Unknown bg_remove mode: {mode!r}")

    # Build a mask that is 255 wherever all three channels qualify as background
    r_mask = r.point(_qualifies)
    g_mask = g.point(_qualifies)
    b_mask = b.point(_qualifies)
    bg_mask = ImageChops.multiply(ImageChops.multiply(r_mask, g_mask), b_mask)

    # Invert: 255 where NOT background → multiply with existing alpha
    not_bg = bg_mask.point(lambda v: 0 if v > 127 else 255)
    new_alpha = ImageChops.multiply(a, not_bg)

    result = img.copy()
    result.putalpha(new_alpha)
    return result


# ---------------------------------------------------------------------------
# Step 3 — Trim
# ---------------------------------------------------------------------------

def _alpha_bbox(img: Image.Image) -> tuple[int, int, int, int] | None:
    """Return bounding box of non-transparent pixels, or None if fully transparent."""
    r, g, b, a = img.split()
    return a.getbbox()


def _white_bbox(img: Image.Image, tolerance: int = WHITE_TOLERANCE) -> tuple[int, int, int, int] | None:
    """
    Return bounding box after treating near-white pixels as background.
    A pixel is background if alpha == 0 OR (R,G,B all >= tolerance AND any alpha).
    We build a mask image where background pixels are black (0) and foreground white (255),
    then use getbbox() on that mask.
    """
    r, g, b, a = img.split()

    # Build a "is foreground" mask
    # Foreground: alpha > 0 AND NOT (r>=tol AND g>=tol AND b>=tol)
    import PIL.Image as PILImage

    def channel_mask(ch):
        """Returns image where pixel=255 if ch < tolerance, else 0."""
        lut = [255 if v < tolerance else 0 for v in range(256)]
        return ch.point(lut)

    not_white = ImageChops.lighter(
        ImageChops.lighter(channel_mask(r), channel_mask(g)),
        channel_mask(b)
    )

    # Also require alpha > 0
    alpha_mask = a.point(lambda v: 255 if v > 0 else 0)

    foreground = ImageChops.multiply(not_white, alpha_mask)
    return foreground.getbbox()


def trim(img: Image.Image, white_tolerance: int = WHITE_TOLERANCE) -> Image.Image:
    """
    Auto-crop transparent and near-white borders.
    Returns the original image unchanged if it is fully transparent or
    already tightly cropped.
    """
    bbox = _white_bbox(img, white_tolerance)
    if bbox is None:
        # Fully transparent — return as-is
        return img
    return img.crop(bbox)


# ---------------------------------------------------------------------------
# Step 3 — Resize
# ---------------------------------------------------------------------------

def _resize_contain(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Scale down (or up) to fit within target, preserving aspect ratio."""
    src_w, src_h = img.size
    if src_w == 0 or src_h == 0:
        return img
    scale = min(target_w / src_w, target_h / src_h)
    new_w = max(1, round(src_w * scale))
    new_h = max(1, round(src_h * scale))
    if (new_w, new_h) == (src_w, src_h):
        return img
    return img.resize((new_w, new_h), Image.NEAREST)


def _resize_cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Scale to fill target completely, then centre-crop excess."""
    src_w, src_h = img.size
    if src_w == 0 or src_h == 0:
        return img
    scale = max(target_w / src_w, target_h / src_h)
    new_w = max(1, round(src_w * scale))
    new_h = max(1, round(src_h * scale))
    scaled = img.resize((new_w, new_h), Image.NEAREST)
    left = (new_w - target_w) // 2
    top  = (new_h - target_h) // 2
    return scaled.crop((left, top, left + target_w, top + target_h))


def _resize_stretch(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Force exact dimensions, ignoring aspect ratio."""
    if img.size == (target_w, target_h):
        return img
    return img.resize((target_w, target_h), Image.NEAREST)


def resize(
    img: Image.Image,
    target_w: int,
    target_h: int,
    fit_mode: str = FIT_CONTAIN,
) -> Image.Image:
    """Resize *img* toward *target_w* × *target_h* using the given fit mode."""
    if fit_mode == FIT_CONTAIN:
        return _resize_contain(img, target_w, target_h)
    elif fit_mode == FIT_COVER:
        return _resize_cover(img, target_w, target_h)
    elif fit_mode == FIT_STRETCH:
        return _resize_stretch(img, target_w, target_h)
    else:
        raise ValueError(f"Unknown fit_mode: {fit_mode!r}")


# ---------------------------------------------------------------------------
# Step 4 — Pad
# ---------------------------------------------------------------------------

def pad(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Centre *img* on a transparent RGBA canvas of size *target_w* × *target_h*."""
    canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    src_w, src_h = img.size
    x = (target_w - src_w) // 2
    y = (target_h - src_h) // 2
    canvas.paste(img, (x, y), img)
    return canvas


# ---------------------------------------------------------------------------
# Step 5 — Offset
# ---------------------------------------------------------------------------

def apply_offset(
    img: Image.Image,
    offset_x: int,
    offset_y: int,
) -> Image.Image:
    """
    Shift the contents of *img* by (*offset_x*, *offset_y*) pixels on a
    transparent canvas of the same dimensions.

    Positive values move right / down; negative values move left / up.
    Pixels shifted beyond the canvas boundary are discarded.
    The output is always the same size as the input.
    """
    if offset_x == 0 and offset_y == 0:
        return img

    w, h = img.size
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Region of the source image that will remain visible after the shift
    src_left   = max(0, -offset_x)
    src_top    = max(0, -offset_y)
    src_right  = min(w, w - offset_x)
    src_bottom = min(h, h - offset_y)

    if src_right <= src_left or src_bottom <= src_top:
        return canvas  # entire image shifted off the canvas

    region  = img.crop((src_left, src_top, src_right, src_bottom))
    dst_x   = max(0, offset_x)
    dst_y   = max(0, offset_y)
    canvas.paste(region, (dst_x, dst_y), region)
    return canvas


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def normalize(
    path: str,
    target_w: int,
    target_h: int,
    fit_mode: str = FIT_CONTAIN,
    white_tolerance: int = WHITE_TOLERANCE,
    bg_remove: str = BG_REMOVE_NONE,
    bg_tolerance: int = BG_REMOVE_TOLERANCE,
    extra_pad: int = 0,
    offset_x: int = 0,
    offset_y: int = 0,
) -> Image.Image:
    """
    Full normalisation pipeline:
        load → remove_background → trim → resize → pad → offset

    extra_pad  : transparent border added around the sprite (pixels).
                 Reduces the effective resize area by 2*extra_pad in each
                 dimension so the graphic appears smaller inside the canvas.
    offset_x   : shift the result right (+) or left (-) by this many pixels.
    offset_y   : shift the result down (+) or up (-) by this many pixels.

    Returns an RGBA Image of exactly (target_w, target_h).
    """
    img = load(path)
    img = remove_background(img, bg_remove, bg_tolerance)
    img = trim(img, white_tolerance)

    # Effective canvas for the sprite (reduced by extra padding on each side)
    eff_w = max(1, target_w - 2 * extra_pad)
    eff_h = max(1, target_h - 2 * extra_pad)

    # Passthrough: trimmed image already fills the effective area and no shift
    if img.size == (eff_w, eff_h) and extra_pad == 0 and offset_x == 0 and offset_y == 0:
        return img

    img = resize(img, eff_w, eff_h, fit_mode)
    img = pad(img, target_w, target_h)

    if offset_x != 0 or offset_y != 0:
        img = apply_offset(img, offset_x, offset_y)

    return img
