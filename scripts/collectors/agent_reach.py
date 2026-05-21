"""Agent-Reach collector — wraps `mcporter call xiaohongshu.get_feed_detail`."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .base import Collector, CollectionStatus, NoteDetail


MCPORTER_BIN = "mcporter"
AGENT_REACH_BIN = "agent-reach"
DEFAULT_TIMEOUT = 30  # seconds


class AgentReachCollector(Collector):
    name = "agent-reach"

    def __init__(self, cache_dir: Path | None = None, timeout: int = DEFAULT_TIMEOUT):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.timeout = timeout
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def health_check(self) -> tuple[bool, str]:
        if shutil.which(MCPORTER_BIN) is None:
            return False, "mcporter binary not on PATH; install agent-reach first"
        if shutil.which(AGENT_REACH_BIN) is None:
            return False, "agent-reach binary not on PATH"

        # First gate: probe mcporter for xhs server registration.
        try:
            ls = subprocess.run(
                [MCPORTER_BIN, "list"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            ls_out = (ls.stdout or "") + (ls.stderr or "")
        except subprocess.TimeoutExpired:
            # mcporter list can hang when an offline server is being probed.
            # Treat as offline rather than crash the run.
            return False, (
                "mcporter list timed out (>30s) — xiaohongshu MCP likely offline; "
                "restart xiaohongshu-mcp service or run `agent-reach setup`"
            )
        if "xiaohongshu" not in ls_out:
            return False, "mcporter does not have xiaohongshu MCP registered; run `agent-reach setup`"
        if "xiaohongshu (offline" in ls_out:
            return False, "mcporter shows xiaohongshu MCP offline; restart xiaohongshu-mcp service"

        # Second gate: agent-reach doctor should confirm xhs channel.
        try:
            proc = subprocess.run(
                [AGENT_REACH_BIN, "doctor"],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return False, "agent-reach doctor timed out"
        output = (proc.stdout or "") + (proc.stderr or "")
        if "小红书笔记" in output and ("MCP 已配置" in output or "完整可用" in output):
            if "连接异常" in output or "offline" in output.lower():
                return False, "agent-reach reports xiaohongshu channel offline"
            return True, "ok"
        return False, "agent-reach doctor did not confirm xiaohongshu channel"

    def fetch(self, note_id: str, xsec_token: str) -> NoteDetail:
        detail = NoteDetail(note_id=note_id, xsec_token=xsec_token)

        if not note_id:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = "empty note_id"
            return detail

        cache_path = self._cache_path_for(note_id)
        if cache_path and cache_path.exists():
            try:
                payload = json.loads(cache_path.read_text(encoding="utf-8"))
                self._populate_from_payload(detail, payload)
                detail.cache_path = cache_path
                detail.status = CollectionStatus.OK
                return detail
            except (json.JSONDecodeError, KeyError):
                # fall through to live fetch
                pass

        cmd = [
            MCPORTER_BIN,
            "call",
            f'xiaohongshu.get_feed_detail(feed_id: "{note_id}", xsec_token: "{xsec_token}")',
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired:
            detail.status = CollectionStatus.MCP_OFFLINE
            detail.error = "mcporter timeout"
            return detail
        except FileNotFoundError:
            detail.status = CollectionStatus.MCP_OFFLINE
            detail.error = "mcporter not installed"
            return detail

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()

        # mcporter exits 0 even on platform errors like 'Unknown MCP server';
        # the real signal lives in the stdout/stderr text.
        blob_lower = (stdout + "\n" + stderr).lower()

        def _detect_failure() -> CollectionStatus | None:
            if "unknown mcp server" in blob_lower:
                return CollectionStatus.MCP_OFFLINE
            if "offline" in blob_lower or "unable to reach" in blob_lower:
                return CollectionStatus.MCP_OFFLINE
            if "auth" in blob_lower or "login" in blob_lower or "cookie" in blob_lower:
                return CollectionStatus.AUTH_REQUIRED
            if "not found" in blob_lower or "404" in blob_lower or "deleted" in blob_lower:
                return CollectionStatus.NOT_FOUND
            return None

        failure = _detect_failure()
        if failure is not None:
            detail.status = failure
            detail.error = stderr or stdout or "mcporter call failed"
            return detail

        if proc.returncode != 0 or not stdout:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = stderr or stdout or "mcporter returned no output"
            return detail

        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError as exc:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = f"json decode: {exc}"
            return detail

        try:
            self._populate_from_payload(detail, payload)
        except (KeyError, TypeError) as exc:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = f"payload shape: {exc}"
            return detail

        detail.status = CollectionStatus.OK

        if cache_path:
            cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            detail.cache_path = cache_path

        return detail

    def _cache_path_for(self, note_id: str) -> Path | None:
        if not self.cache_dir or not note_id:
            return None
        return self.cache_dir / f"{note_id}.json"

    @staticmethod
    def _populate_from_payload(detail: NoteDetail, payload: dict) -> None:
        # The mcporter response may wrap the actual data under `data` or `result`.
        # Walk through known shapes.
        data = payload
        for key in ("data", "result", "feed", "note"):
            if isinstance(data, dict) and key in data and isinstance(data[key], dict):
                data = data[key]

        title = data.get("title") or data.get("display_title") or ""
        desc = data.get("desc") or data.get("description") or data.get("content") or ""
        note_type = data.get("note_type") or data.get("type") or ""

        image_urls: list[str] = []
        image_list = data.get("image_list") or data.get("images") or []
        if isinstance(image_list, list):
            for item in image_list:
                if isinstance(item, str):
                    image_urls.append(item)
                elif isinstance(item, dict):
                    url = (
                        item.get("url_size_large")
                        or item.get("url_default")
                        or item.get("url")
                        or item.get("info_list", [{}])[0].get("url") if item.get("info_list") else None
                    )
                    if url:
                        image_urls.append(url)

        tag_list: list[str] = []
        for raw in data.get("tag_list") or data.get("tags") or []:
            if isinstance(raw, str):
                tag_list.append(raw)
            elif isinstance(raw, dict):
                name = raw.get("name") or raw.get("title")
                if name:
                    tag_list.append(name)

        user = data.get("user") or {}
        nickname = user.get("nickname") or user.get("name") or ""

        publish_time = data.get("time") or data.get("publish_time") or data.get("created_at") or ""

        detail.title = title
        detail.desc = desc
        detail.note_type = note_type
        detail.image_urls = image_urls
        detail.tag_list = tag_list
        detail.user_nickname = nickname
        detail.publish_time = str(publish_time)
