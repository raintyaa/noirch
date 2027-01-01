"""Workspace image attachment storage, sharp PNG/JPEG encoding, and cleanup helpers."""

from __future__ import annotations

import base64
import binascii
import io
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from noirch.domain.models import ImageAttachment
from noirch.tools.sandbox import resolve_workspace_path, to_posix_rel

SUPPORTED_IMAGE_EXTENSIONS: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

_FORMAT_TO_EXT_MIME: dict[str, tuple[str, str]] = {
    "PNG": (".png", "image/png"),
    "JPEG": (".jpg", "image/jpeg"),
    "WEBP": (".webp", "image/webp"),
    "GIF": (".gif", "image/gif"),
}

MAX_RAW_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_LONG_EDGE = 1920
MAX_ENCODED_IMAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGES_PER_TURN = 4

_HUMAN_IMAGE_LINE_RE = re.compile(r"(?m)^\[Image:\s*([^\]\r\n]+?)\]\s*$")
_TOOL_VIEW_IMAGE_RE = re.compile(r"^\[Tool:\s*view_image\s*·\s*OK\]\s*Inspected image\s+(.+?)\s+\(")


class VisionError(ValueError):
    """Raised when an image attachment is invalid, unsupported, or too large."""


@dataclass(frozen=True)
class SavedImage:
    """Metadata describing an uploaded image saved inside `.noirch/attachments/`."""

    id: str
    path: str
    filename: str
    media_type: str
    width: int
    height: int
    size_bytes: int


def attachments_dir(workspace_root: Path) -> Path:
    """Return the confined attachment directory inside the workspace."""
    return workspace_root.resolve() / ".noirch" / "attachments"


def _strip_data_url_prefix(raw_b64: str) -> str:
    cleaned = raw_b64.strip()
    if cleaned.startswith("data:") and "," in cleaned:
        _, payload = cleaned.split(",", 1)
        return payload.strip()
    return cleaned


def _decode_and_validate_image(data_base64: str) -> tuple[bytes, str, int, int]:
    cleaned_b64 = _strip_data_url_prefix(data_base64)
    if not cleaned_b64:
        raise VisionError("Image payload is empty.")
    try:
        raw = base64.b64decode(cleaned_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise VisionError(f"Invalid base64 image data: {exc}") from exc

    if not raw:
        raise VisionError("Decoded image payload is empty.")
    if len(raw) > MAX_RAW_IMAGE_BYTES:
        raise VisionError(
            f"Image exceeds maximum allowed size ({MAX_RAW_IMAGE_BYTES // (1024 * 1024)} MB)."
        )

    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.load()
            fmt = (img.format or "").upper()
            width, height = img.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise VisionError(f"Unsupported or corrupted image file: {exc}") from exc

    if fmt not in _FORMAT_TO_EXT_MIME:
        raise VisionError(
            f"Unsupported image format '{fmt or 'unknown'}'. Use PNG, JPEG, WEBP, or GIF."
        )
    if width <= 0 or height <= 0:
        raise VisionError("Image dimensions must be positive.")
    return raw, fmt, width, height


def save_uploaded_image(
    workspace_root: Path,
    *,
    filename: str,
    media_type: str,
    data_base64: str,
) -> SavedImage:
    """Validate and save original uploaded image bytes under `.noirch/attachments/`."""
    _ = media_type
    raw, fmt, width, height = _decode_and_validate_image(data_base64)
    ext, canonical_mime = _FORMAT_TO_EXT_MIME[fmt]

    img_id = f"img-{uuid.uuid4().hex[:12]}"
    target_dir = attachments_dir(workspace_root)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{img_id}{ext}"
    target_path.write_bytes(raw)

    safe_name = Path(filename.strip() or f"{img_id}{ext}").name
    rel_path = to_posix_rel(workspace_root, target_path)
    return SavedImage(
        id=img_id,
        path=rel_path,
        filename=safe_name,
        media_type=canonical_mime,
        width=width,
        height=height,
        size_bytes=len(raw),
    )


def _encode_image_bytes(
    img: Image.Image,
    *,
    original_format: str,
) -> tuple[bytes, str, int, int]:
    orig_w, orig_h = img.size
    long_edge = max(orig_w, orig_h)
    working = img
    if long_edge > MAX_IMAGE_LONG_EDGE:
        scale = MAX_IMAGE_LONG_EDGE / float(long_edge)
        new_w = max(1, round(orig_w * scale))
        new_h = max(1, round(orig_h * scale))
        working = img.resize(  # type: ignore[reportUnknownMemberType]
            (new_w, new_h),
            Image.Resampling.LANCZOS,
        )

    out_w, out_h = working.size
    buf = io.BytesIO()
    if original_format == "JPEG":
        rgb = working.convert("RGB") if working.mode not in ("RGB", "L") else working
        rgb.save(buf, format="JPEG", quality=92, optimize=True)
        return buf.getvalue(), "image/jpeg", out_w, out_h

    # Preserve lossless sharp PNG for screenshots, UI captures, and Remotion frames.
    working.save(buf, format="PNG", optimize=True)
    png_bytes = buf.getvalue()
    if len(png_bytes) <= MAX_ENCODED_IMAGE_BYTES:
        return png_bytes, "image/png", out_w, out_h

    # Only fall back to high-quality JPEG if lossless PNG still exceeds the payload ceiling.
    jpg_buf = io.BytesIO()
    rgb = working.convert("RGB") if working.mode != "RGB" else working
    rgb.save(jpg_buf, format="JPEG", quality=92, optimize=True)
    jpg_bytes = jpg_buf.getvalue()
    if len(jpg_bytes) <= MAX_ENCODED_IMAGE_BYTES:
        return jpg_bytes, "image/jpeg", out_w, out_h

    raise VisionError(
        f"Image remains too large after resizing (>{MAX_ENCODED_IMAGE_BYTES // (1024 * 1024)} MB)."
    )


def load_image_for_vision(
    workspace_root: Path,
    rel_path: str,
    *,
    label: str = "",
) -> ImageAttachment:
    """Load a workspace image safely and encode it sharply for vision model input."""
    resolved = resolve_workspace_path(
        workspace_root,
        rel_path,
        allow_root=False,
        forbid_state_db=True,
    )
    if not resolved.exists():
        raise VisionError(f"Image file not found: '{rel_path}'.")
    if not resolved.is_file():
        raise VisionError(f"Path is not a regular file: '{rel_path}'.")

    ext = resolved.suffix.lower()
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        raise VisionError(
            f"Unsupported image extension '{ext or '(none)'}'. Use PNG, JPEG, WEBP, or GIF."
        )

    raw_size = resolved.stat().st_size
    if raw_size <= 0:
        raise VisionError(f"Image file is empty: '{rel_path}'.")
    if raw_size > MAX_RAW_IMAGE_BYTES:
        raise VisionError(
            f"Image exceeds maximum allowed size ({MAX_RAW_IMAGE_BYTES // (1024 * 1024)} MB)."
        )

    raw = resolved.read_bytes()
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.load()
            fmt = (img.format or "").upper()
            if fmt not in _FORMAT_TO_EXT_MIME:
                raise VisionError(f"Unsupported image format '{fmt or 'unknown'}'.")
            if (
                max(img.size) <= MAX_IMAGE_LONG_EDGE
                and raw_size <= MAX_ENCODED_IMAGE_BYTES
                and fmt in ("PNG", "JPEG")
            ):
                encoded = raw
                out_mime = _FORMAT_TO_EXT_MIME[fmt][1]
                out_w, out_h = img.size
            else:
                encoded, out_mime, out_w, out_h = _encode_image_bytes(img, original_format=fmt)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        if isinstance(exc, VisionError):
            raise
        raise VisionError(f"Failed to decode image '{rel_path}': {exc}") from exc

    b64 = base64.b64encode(encoded).decode("ascii")
    posix_path = to_posix_rel(workspace_root, resolved)
    return ImageAttachment(
        path=posix_path,
        media_type=out_mime,
        data_url=f"data:{out_mime};base64,{b64}",
        width=out_w,
        height=out_h,
        label=label or posix_path,
    )


def read_workspace_image_bytes(workspace_root: Path, rel_path: str) -> tuple[bytes, str]:
    """Read raw image bytes for authenticated HTTP preview inside the workspace."""
    resolved = resolve_workspace_path(
        workspace_root,
        rel_path,
        allow_root=False,
        forbid_state_db=True,
    )
    if not resolved.exists() or not resolved.is_file():
        raise FileNotFoundError(f"Image not found: '{rel_path}'.")
    ext = resolved.suffix.lower()
    mime = SUPPORTED_IMAGE_EXTENSIONS.get(ext)
    if mime is None:
        raise VisionError(f"Unsupported image extension '{ext or '(none)'}'.")
    if resolved.stat().st_size > MAX_RAW_IMAGE_BYTES:
        raise VisionError("Image exceeds maximum preview size.")
    return resolved.read_bytes(), mime


def extract_image_paths_from_message(content: str) -> list[str]:
    """Extract attached or inspected workspace image paths from a transcript message."""
    paths: list[str] = []
    for match in _HUMAN_IMAGE_LINE_RE.finditer(content):
        candidate = match.group(1).strip()
        if candidate:
            paths.append(candidate)
    first_line = content.splitlines()[0] if content else ""
    tool_match = _TOOL_VIEW_IMAGE_RE.match(first_line)
    if tool_match:
        candidate = tool_match.group(1).strip()
        if candidate:
            paths.append(candidate)
    return paths


def cleanup_channel_attachments(workspace_root: Path, rel_paths: Sequence[str]) -> None:
    """Delete files that live strictly inside `.noirch/attachments/`."""
    att_root = attachments_dir(workspace_root).resolve()
    if not att_root.is_dir():
        return
    for rel_path in rel_paths:
        try:
            resolved = resolve_workspace_path(
                workspace_root,
                rel_path,
                allow_root=False,
                forbid_state_db=True,
            )
        except ValueError:
            continue
        if resolved.is_relative_to(att_root) and resolved.is_file():
            try:
                resolved.unlink()
            except OSError:
                continue
