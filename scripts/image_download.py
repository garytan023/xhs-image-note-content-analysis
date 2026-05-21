"""Image downloader + contact-sheet builder.

Pulls every URL in `NoteDetail.image_urls` to local disk, then composes a
3-column contact sheet for quick visual scanning in the HTML report.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image

from .collectors.base import NoteDetail


DEFAULT_TIMEOUT = 15
DEFAULT_THUMB_SIZE = (480, 480)
DEFAULT_CONTACT_COLS = 3


def download_images(detail: NoteDetail, images_root: Path) -> NoteDetail:
    """Mutate detail in-place with downloaded image paths + cover_path."""
    if not detail.is_ok or not detail.image_urls:
        return detail

    note_dir = images_root / detail.note_id
    note_dir.mkdir(parents=True, exist_ok=True)

    paths: list[Path] = []
    for idx, url in enumerate(detail.image_urls):
        suffix = _suffix_from_url(url)
        target = note_dir / f"{idx:02d}{suffix}"
        if target.exists() and target.stat().st_size > 0:
            paths.append(target)
            continue
        try:
            resp = requests.get(url, timeout=DEFAULT_TIMEOUT, stream=True)
            resp.raise_for_status()
            with target.open("wb") as fh:
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    fh.write(chunk)
            paths.append(target)
        except (requests.RequestException, OSError):
            continue

    detail.image_paths = paths
    detail.cover_path = paths[0] if paths else None
    return detail


def build_contact_sheet(
    detail: NoteDetail,
    output_dir: Path,
    cols: int = DEFAULT_CONTACT_COLS,
    thumb: tuple[int, int] = DEFAULT_THUMB_SIZE,
) -> Path | None:
    if not detail.image_paths:
        return None

    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{detail.note_id}.jpg"

    thumbs = []
    for path in detail.image_paths:
        try:
            img = Image.open(path).convert("RGB")
            img.thumbnail(thumb)
            thumbs.append(img)
        except (OSError, ValueError):
            continue

    if not thumbs:
        return None

    rows = (len(thumbs) + cols - 1) // cols
    sheet_w = cols * thumb[0]
    sheet_h = rows * thumb[1]
    sheet = Image.new("RGB", (sheet_w, sheet_h), "white")

    for idx, img in enumerate(thumbs):
        x = (idx % cols) * thumb[0]
        y = (idx // cols) * thumb[1]
        offset_x = x + (thumb[0] - img.width) // 2
        offset_y = y + (thumb[1] - img.height) // 2
        sheet.paste(img, (offset_x, offset_y))

    sheet.save(target, format="JPEG", quality=85)
    detail.contact_sheet_path = target
    return target


def _suffix_from_url(url: str) -> str:
    path = urlparse(url).path or ""
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if path.lower().endswith(ext):
            return ext
    return ".jpg"
