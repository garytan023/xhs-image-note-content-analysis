"""Extract note_id and xsec_token from a Xiaohongshu explore URL."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit


_NOTE_ID_RE = re.compile(r"/explore/([0-9a-fA-F]+)")


def parse_xhs_url(url: str) -> tuple[str, str]:
    """Return (note_id, xsec_token). Empty strings on failure."""
    if not url:
        return "", ""
    text = str(url).strip()
    note_match = _NOTE_ID_RE.search(text)
    note_id = note_match.group(1) if note_match else ""

    parts = urlsplit(text)
    query = parse_qs(parts.query or "")
    xsec_token = (query.get("xsec_token") or [""])[0]

    if not xsec_token and "xsec_token=" in text:
        # url-encoded `=` inside the path query
        m = re.search(r"xsec_token=([^&\s]+)", text)
        if m:
            xsec_token = m.group(1)

    return note_id, xsec_token
