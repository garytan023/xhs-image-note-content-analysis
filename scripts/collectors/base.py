"""Collector protocol for Xiaohongshu image-note evidence.

A Collector takes a `note_id + xsec_token` and returns a `NoteDetail` carrying
structured fields plus a collection status. All collectors must be safe to call
in parallel and must never raise on platform-side failures (return a status row
instead).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Protocol


class CollectionStatus(str, Enum):
    OK = "ok"
    MCP_OFFLINE = "mcp_offline"
    AUTH_REQUIRED = "auth_required"
    NOT_FOUND = "not_found"
    PARSE_ERROR = "parse_error"
    SKIPPED = "skipped"


@dataclass
class NoteDetail:
    """Structured evidence for one Xiaohongshu image-note.

    Facts only — analysis tags (quadrant, structure tag, FTE position, ...)
    live on the analysis layer, not here.
    """

    note_id: str
    xsec_token: str = ""
    status: CollectionStatus = CollectionStatus.SKIPPED
    error: str = ""

    # Parsed content (populated when status == OK)
    title: str = ""
    desc: str = ""
    note_type: str = ""          # "normal" (image) | "video" | "" (unknown)
    image_urls: list[str] = field(default_factory=list)
    tag_list: list[str] = field(default_factory=list)
    user_nickname: str = ""
    publish_time: str = ""        # ISO-ish, as returned by source

    # Local artifacts (populated by downstream image downloader, not the collector itself)
    image_paths: list[Path] = field(default_factory=list)
    cover_path: Path | None = None
    contact_sheet_path: Path | None = None
    cache_path: Path | None = None      # path to the raw MCP / dump cache

    @property
    def is_ok(self) -> bool:
        return self.status == CollectionStatus.OK

    @property
    def is_evidence(self) -> bool:
        """True when we have at least title+desc or at least one image URL."""
        return self.is_ok and (bool(self.title) or bool(self.desc) or bool(self.image_urls))


class Collector(Protocol):
    """Protocol every collector must implement."""

    name: str

    def fetch(self, note_id: str, xsec_token: str) -> NoteDetail:
        """Return a NoteDetail. Must never raise on platform errors."""
        ...

    def health_check(self) -> tuple[bool, str]:
        """Return (ready, reason). Called once before a job starts."""
        ...
