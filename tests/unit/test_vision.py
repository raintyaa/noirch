"""Unit tests for workspace image storage, sharp resizing, path confinement, and cleanup."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest
from PIL import Image

from noirch.tools.sandbox import ToolSecurityError
from noirch.workspace.vision import (
    VisionError,
    cleanup_channel_attachments,
    extract_image_paths_from_message,
    load_image_for_vision,
    read_workspace_image_bytes,
    save_uploaded_image,
)


def _make_png_bytes(width: int, height: int, color: tuple[int, int, int] = (32, 128, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def test_save_uploaded_image_preserves_original_bytes_and_rejects_corrupt(tmp_path: Path) -> None:
    png_bytes = _make_png_bytes(320, 180)
    data_url = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")

    saved = save_uploaded_image(
        tmp_path,
        filename="frame-01.png",
        media_type="image/png",
        data_base64=data_url,
    )
    assert saved.path.startswith(".noirch/attachments/img-")
    assert saved.path.endswith(".png")
    assert saved.width == 320
    assert saved.height == 180
    assert (tmp_path / saved.path).read_bytes() == png_bytes

    with pytest.raises(VisionError):
        save_uploaded_image(
            tmp_path,
            filename="bad.png",
            media_type="image/png",
            data_base64=base64.b64encode(b"not an image").decode("ascii"),
        )


def test_load_image_keeps_1080x1920_png_untouched_and_downscales_4k(tmp_path: Path) -> None:
    frame_dir = tmp_path / "out"
    frame_dir.mkdir()
    hd_path = frame_dir / "remotion-vertical.png"
    hd_bytes = _make_png_bytes(1080, 1920)
    hd_path.write_bytes(hd_bytes)

    att_hd = load_image_for_vision(tmp_path, "out/remotion-vertical.png")
    assert att_hd.media_type == "image/png"
    assert (att_hd.width, att_hd.height) == (1080, 1920)
    b64_hd = att_hd.data_url.split(",", 1)[1]
    assert base64.b64decode(b64_hd) == hd_bytes

    uhd_path = frame_dir / "capture-4k.png"
    uhd_path.write_bytes(_make_png_bytes(3840, 2160))
    att_uhd = load_image_for_vision(tmp_path, "out/capture-4k.png")
    assert att_uhd.media_type == "image/png"
    assert max(att_uhd.width, att_uhd.height) == 1920
    assert (att_uhd.width, att_uhd.height) == (1920, 1080)


def test_path_traversal_blocked_and_cleanup_spares_project_assets(tmp_path: Path) -> None:
    secret = tmp_path.parent / "outside.png"
    secret.write_bytes(_make_png_bytes(64, 64))

    with pytest.raises(ToolSecurityError):
        load_image_for_vision(tmp_path, "../outside.png")

    with pytest.raises(ToolSecurityError):
        read_workspace_image_bytes(tmp_path, "../outside.png")

    # Save an uploaded attachment and a project asset.
    saved = save_uploaded_image(
        tmp_path,
        filename="shot.png",
        media_type="image/png",
        data_base64=base64.b64encode(_make_png_bytes(64, 64)).decode("ascii"),
    )
    proj_img = tmp_path / "out" / "keep.png"
    proj_img.parent.mkdir()
    proj_img.write_bytes(_make_png_bytes(64, 64))

    cleanup_channel_attachments(tmp_path, [saved.path, "out/keep.png"])
    assert not (tmp_path / saved.path).exists()
    assert proj_img.exists()


def test_extract_image_paths_from_human_and_tool_messages() -> None:
    human = "Tolong cek layout ini\n\n[Image: .noirch/attachments/img-aaa.png]\n[Image: out/f1.png]"
    assert extract_image_paths_from_message(human) == [
        ".noirch/attachments/img-aaa.png",
        "out/f1.png",
    ]
    tool_msg = (
        "[Tool: view_image · OK] Inspected image out/frame-03s.png (1080x1920, image/png)\n"
        "Image attached for visual inspection: out/frame-03s.png"
    )
    assert extract_image_paths_from_message(tool_msg) == ["out/frame-03s.png"]
