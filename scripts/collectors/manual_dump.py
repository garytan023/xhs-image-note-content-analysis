"""Fallback collector — read pre-saved page dump files (the `.dump` snapshots
in the user's SKII Skill folder are produced this way).

This collector is only invoked when `--collector manual-dump` is set or when
`agent-reach` health_check fails and the user provided a dumps directory.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .base import Collector, CollectionStatus, NoteDetail


_INITIAL_STATE_RE = re.compile(
    r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});?\s*<",
    re.DOTALL,
)


class ManualDumpCollector(Collector):
    name = "manual-dump"

    def __init__(self, dumps_dir: Path):
        self.dumps_dir = Path(dumps_dir)

    def health_check(self) -> tuple[bool, str]:
        if not self.dumps_dir.exists():
            return False, f"dumps dir not found: {self.dumps_dir}"
        return True, "ok"

    def fetch(self, note_id: str, xsec_token: str) -> NoteDetail:
        detail = NoteDetail(note_id=note_id, xsec_token=xsec_token)

        if not note_id:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = "empty note_id"
            return detail

        candidates = list(self.dumps_dir.glob(f"*{note_id}*.dump")) + list(
            self.dumps_dir.glob(f"*{note_id}*.html")
        )
        if not candidates:
            detail.status = CollectionStatus.NOT_FOUND
            detail.error = f"no dump file for note_id={note_id}"
            return detail

        dump_path = candidates[0]
        try:
            text = dump_path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = f"read dump: {exc}"
            return detail

        match = _INITIAL_STATE_RE.search(text)
        if not match:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = "__INITIAL_STATE__ not found in dump"
            return detail

        try:
            state = _safe_json_loads(match.group(1))
        except ValueError as exc:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = f"json parse: {exc}"
            return detail

        note = _find_note_payload(state, note_id)
        if not note:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = "note payload not in __INITIAL_STATE__"
            return detail

        detail.title = note.get("title") or note.get("displayTitle") or ""
        detail.desc = note.get("desc") or note.get("description") or ""
        detail.note_type = note.get("type") or note.get("noteType") or ""

        image_list = note.get("imageList") or note.get("images") or []
        urls: list[str] = []
        for item in image_list:
            if isinstance(item, dict):
                url = item.get("urlDefault") or item.get("url") or ""
                if url:
                    urls.append(url)
        detail.image_urls = urls

        tags = note.get("tagList") or note.get("tags") or []
        detail.tag_list = [
            (t.get("name") if isinstance(t, dict) else str(t)) for t in tags if t
        ]

        user = note.get("user") or {}
        detail.user_nickname = user.get("nickname") or user.get("name") or ""
        detail.publish_time = str(note.get("time") or note.get("publishTime") or "")

        detail.cache_path = dump_path
        detail.status = CollectionStatus.OK
        return detail


def _safe_json_loads(text: str) -> dict:
    # __INITIAL_STATE__ can contain undefined or NaN tokens that break json.loads
    cleaned = (
        text.replace("undefined", "null")
        .replace("NaN", "null")
        .replace("Infinity", "1e308")
    )
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(str(exc)) from exc


def _find_note_payload(state: dict, note_id: str) -> dict | None:
    # Common shapes: state.note.note[note_id] or state.feed.feeds[0].noteCard
    note_root = state.get("note") or {}
    inner = note_root.get("note") if isinstance(note_root, dict) else None
    if isinstance(inner, dict) and note_id in inner and isinstance(inner[note_id], dict):
        return inner[note_id]

    feed = state.get("feed") or {}
    feeds = feed.get("feeds") if isinstance(feed, dict) else None
    if isinstance(feeds, list):
        for entry in feeds:
            card = entry.get("noteCard") if isinstance(entry, dict) else None
            if isinstance(card, dict) and (card.get("noteId") == note_id or note_id in str(card)):
                return card

    return None
