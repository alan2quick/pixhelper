"""
tests/test_batch.py — Unit tests for core/batch.py.
"""

import os
from pathlib import Path
from PIL import Image
import pytest

from core.batch import (
    collect_files,
    process_batch,
    OUT_SAME_FOLDER,
    OUT_SUBFOLDER,
    OUT_CUSTOM,
    SUPPORTED_EXTENSIONS,
)
from core.processor import FIT_CONTAIN, FIT_COVER, FIT_STRETCH


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_png(path: Path, size=(80, 40), color=(200, 50, 50, 255)) -> Path:
    img = Image.new("RGBA", size, color)
    img.save(str(path))
    return path


def make_png_exact(path: Path, size=(64, 64)) -> Path:
    """Create a PNG that already matches the target size."""
    return make_png(path, size=size)


# ---------------------------------------------------------------------------
# collect_files()
# ---------------------------------------------------------------------------

def test_collect_files_from_directory(tmp_path):
    make_png(tmp_path / "a.png")
    make_png(tmp_path / "b.png")
    (tmp_path / "ignore.txt").write_text("not an image")
    files = collect_files(tmp_path)
    names = {f.name for f in files}
    assert names == {"a.png", "b.png"}


def test_collect_files_single_file(tmp_path):
    p = make_png(tmp_path / "sprite.png")
    files = collect_files(p)
    assert len(files) == 1
    assert files[0].name == "sprite.png"


def test_collect_files_from_list(tmp_path):
    a = make_png(tmp_path / "a.png")
    b = make_png(tmp_path / "b.png")
    files = collect_files([str(a), str(b)])
    assert len(files) == 2


def test_collect_files_nonexistent_returns_empty(tmp_path):
    files = collect_files(tmp_path / "ghost.png")
    assert files == []


def test_collect_files_supported_extensions(tmp_path):
    # PNG supports RGBA; JPEG/BMP require RGB
    Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(str(tmp_path / "img.png"))
    Image.new("RGB",  (8, 8), (255, 0, 0)).save(str(tmp_path / "img.jpg"))
    Image.new("RGB",  (8, 8), (255, 0, 0)).save(str(tmp_path / "img.jpeg"))
    Image.new("RGB",  (8, 8), (255, 0, 0)).save(str(tmp_path / "img.bmp"))
    (tmp_path / "doc.pdf").write_text("nope")
    files = collect_files(tmp_path)
    assert all(f.suffix.lower() in SUPPORTED_EXTENSIONS for f in files)
    assert not any(f.suffix == ".pdf" for f in files)


# ---------------------------------------------------------------------------
# process_batch() — output modes
# ---------------------------------------------------------------------------

def test_batch_out_subfolder_creates_normalized_dir(tmp_path):
    make_png(tmp_path / "sprite.png")
    results = process_batch(tmp_path, 64, 64, out_mode=OUT_SUBFOLDER)
    assert len(results) == 1
    assert results[0]["status"] == "OK"
    assert (tmp_path / "normalized").is_dir()
    assert Path(results[0]["output"]).exists()


def test_batch_out_same_folder(tmp_path):
    make_png(tmp_path / "sprite.png")
    results = process_batch(tmp_path, 64, 64, out_mode=OUT_SAME_FOLDER)
    assert results[0]["status"] == "OK"
    out = Path(results[0]["output"])
    assert out.parent == tmp_path
    assert out.name == "norm_sprite.png"


def test_batch_out_custom_dir(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    out_dir = tmp_path / "out"
    make_png(src_dir / "sprite.png")
    results = process_batch(
        src_dir, 64, 64, out_mode=OUT_CUSTOM, out_dir=str(out_dir)
    )
    assert results[0]["status"] == "OK"
    assert Path(results[0]["output"]).parent == out_dir


# ---------------------------------------------------------------------------
# process_batch() — skip logic
# ---------------------------------------------------------------------------

def test_batch_skips_already_correct_size(tmp_path):
    make_png_exact(tmp_path / "exact.png", size=(64, 64))
    results = process_batch(tmp_path, 64, 64, skip_existing=True)
    assert results[0]["status"] == "SKIPPED"


def test_batch_no_skip_processes_correct_size(tmp_path):
    make_png_exact(tmp_path / "exact.png", size=(64, 64))
    results = process_batch(tmp_path, 64, 64, skip_existing=False)
    assert results[0]["status"] == "OK"


# ---------------------------------------------------------------------------
# process_batch() — output correctness
# ---------------------------------------------------------------------------

def test_batch_output_is_correct_size(tmp_path):
    make_png(tmp_path / "wide.png", size=(128, 32))
    results = process_batch(tmp_path, 64, 64)
    out = Image.open(results[0]["output"])
    assert out.size == (64, 64)


def test_batch_output_is_rgba_png(tmp_path):
    make_png(tmp_path / "sprite.png", size=(80, 40))
    results = process_batch(tmp_path, 64, 64)
    out = Image.open(results[0]["output"])
    assert out.mode == "RGBA"
    assert results[0]["output"].endswith(".png")


def test_batch_prefix_applied(tmp_path):
    make_png(tmp_path / "hero.png")
    results = process_batch(tmp_path, 64, 64, out_mode=OUT_SAME_FOLDER, prefix="out_")
    assert Path(results[0]["output"]).name == "out_hero.png"


def test_batch_never_overwrites_source(tmp_path):
    src = make_png(tmp_path / "norm_sprite.png")
    # prefix="norm_" + stem="norm_sprite" would produce norm_norm_sprite.png
    results = process_batch(
        src, 64, 64, out_mode=OUT_SAME_FOLDER, prefix="norm_"
    )
    if results[0]["status"] == "OK":
        assert Path(results[0]["output"]).resolve() != src.resolve()


# ---------------------------------------------------------------------------
# process_batch() — error isolation
# ---------------------------------------------------------------------------

def test_batch_continues_after_per_file_error(tmp_path):
    (tmp_path / "corrupt.png").write_bytes(b"not an image")
    make_png(tmp_path / "good.png")
    results = process_batch(tmp_path, 64, 64)
    statuses = {r["status"] for r in results}
    assert "OK" in statuses
    assert "ERROR" in statuses
    # Error entry has a reason
    errors = [r for r in results if r["status"] == "ERROR"]
    assert all(r["reason"] for r in errors)


def test_batch_error_has_reason_string(tmp_path):
    (tmp_path / "bad.png").write_bytes(b"\x00\x01\x02")
    results = process_batch(tmp_path, 64, 64)
    assert results[0]["status"] == "ERROR"
    assert isinstance(results[0]["reason"], str)
    assert len(results[0]["reason"]) > 0


# ---------------------------------------------------------------------------
# process_batch() — progress callback
# ---------------------------------------------------------------------------

def test_batch_progress_callback_called_for_each_file(tmp_path):
    for i in range(3):
        make_png(tmp_path / f"sprite_{i}.png")
    calls = []
    process_batch(tmp_path, 64, 64, progress_callback=lambda cur, tot, e: calls.append((cur, tot)))
    assert len(calls) == 3
    assert calls[-1] == (3, 3)


# ---------------------------------------------------------------------------
# process_batch() — fit modes
# ---------------------------------------------------------------------------

def test_batch_all_fit_modes_produce_correct_size(tmp_path):
    for mode in (FIT_CONTAIN, FIT_COVER, FIT_STRETCH):
        sub = tmp_path / mode
        sub.mkdir()
        make_png(sub / "sprite.png", size=(80, 40))
        results = process_batch(sub, 64, 64, fit_mode=mode)
        out = Image.open(results[0]["output"])
        assert out.size == (64, 64), f"fit_mode={mode} produced wrong size"


# ---------------------------------------------------------------------------
# process_batch() — multiple files summary
# ---------------------------------------------------------------------------

def test_batch_returns_one_result_per_file(tmp_path):
    for i in range(5):
        make_png(tmp_path / f"s{i}.png")
    results = process_batch(tmp_path, 64, 64)
    assert len(results) == 5


def test_batch_result_contains_required_keys(tmp_path):
    make_png(tmp_path / "sprite.png")
    results = process_batch(tmp_path, 64, 64)
    for entry in results:
        assert "path" in entry
        assert "status" in entry
        assert "output" in entry
        assert "reason" in entry
