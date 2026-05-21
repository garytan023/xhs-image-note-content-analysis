"""Standalone cover-image staging via agent-reach.

Decoupled from analysis so it can run on its own schedule. If the xhs MCP
channel is currently offline, the requests are queued in `cover_queue.json`
and re-attempted on the next run — no rework needed once MCP comes back online.

Per row:
  1. Parse note_id + xsec_token from the URL.
  2. mcporter call xiaohongshu.get_feed_detail → cache the JSON.
  3. Download image_list[0] to images/<note_id>/cover.jpg
  4. Mark status in cover_queue.json.

Failure modes:
  - mcp_offline       : MCP channel down, retry next run
  - auth_required     : cookie expired
  - not_found         : note deleted / private
  - parse_error       : MCP response shape unexpected
  - download_failed   : image URL unreachable
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Sequence

import requests
from openpyxl import load_workbook

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scripts.collectors.agent_reach import AgentReachCollector  # type: ignore
    from scripts.collectors.base import CollectionStatus  # type: ignore
    from scripts.columns import resolve_columns
    from scripts.url_parse import parse_xhs_url
else:
    from .collectors.agent_reach import AgentReachCollector
    from .collectors.base import CollectionStatus
    from .columns import resolve_columns
    from .url_parse import parse_xhs_url


DEFAULT_TIMEOUT = 15


@dataclass
class CoverQueueEntry:
    note_id: str
    xsec_token: str
    url: str
    kol: str = ""
    source_row: int = 0
    status: str = "pending"
    cover_path: str = ""
    image_count: int = 0
    error: str = ""
    last_attempt: str = ""

    def as_dict(self) -> dict:
        return {
            "note_id": self.note_id,
            "xsec_token": self.xsec_token,
            "url": self.url,
            "kol": self.kol,
            "source_row": self.source_row,
            "status": self.status,
            "cover_path": self.cover_path,
            "image_count": self.image_count,
            "error": self.error,
            "last_attempt": self.last_attempt,
        }


@dataclass
class CoverFetchReport:
    total: int = 0
    ok: int = 0
    pending: int = 0
    auth_required: int = 0
    not_found: int = 0
    parse_error: int = 0
    mcp_offline: int = 0
    download_failed: int = 0
    skipped_cached: int = 0
    entries: list[CoverQueueEntry] = field(default_factory=list)


# ---------- Public API ----------

def run_cover_fetch(
    input_path: Path,
    output_dir: Path,
    concurrency: int = 4,
    timeout: int = 30,
    skip_health_check: bool = False,
    only_pending: bool = True,
) -> CoverFetchReport:
    output_dir = Path(output_dir).expanduser().resolve()
    images_root = output_dir / "images"
    cache_root = output_dir / "metadata" / "cache"
    queue_path = output_dir / "metadata" / "cover_queue.json"
    images_root.mkdir(parents=True, exist_ok=True)
    cache_root.mkdir(parents=True, exist_ok=True)
    queue_path.parent.mkdir(parents=True, exist_ok=True)

    queue = _load_or_init_queue(queue_path, input_path)
    _save_queue(queue_path, queue)        # persist the queue even before MCP check
    collector = AgentReachCollector(cache_dir=cache_root, timeout=timeout)

    if not skip_health_check:
        ready, reason = collector.health_check()
        if not ready:
            print(f"[cover-fetch] MCP not ready: {reason}")
            print(f"[cover-fetch] {len(queue)} entries queued in {queue_path}")
            print("[cover-fetch] re-run this command once MCP is back online; cached responses will be reused")
            return _build_report(queue)

    targets = [e for e in queue if (e.status == "pending" if only_pending else True)]
    if not targets:
        print("[cover-fetch] nothing pending; use --refetch to retry succeeded entries")
        return _build_report(queue)

    print(f"[cover-fetch] starting · {len(targets)} pending / {len(queue)} total")

    def work(entry: CoverQueueEntry) -> CoverQueueEntry:
        return _fetch_one(entry, collector, images_root)

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(work, e) for e in targets]
        for fut in as_completed(futures):
            entry = fut.result()
            entry.last_attempt = datetime.now().isoformat(timespec="seconds")

    _save_queue(queue_path, queue)
    report = _build_report(queue)
    _print_summary(report, queue_path)
    return report


# ---------- Per-row work ----------

def _fetch_one(
    entry: CoverQueueEntry,
    collector: AgentReachCollector,
    images_root: Path,
) -> CoverQueueEntry:
    if not entry.note_id:
        entry.status = "parse_error"
        entry.error = "empty note_id"
        return entry

    note_dir = images_root / entry.note_id
    cover_path = note_dir / "cover.jpg"
    if cover_path.exists() and cover_path.stat().st_size > 0:
        entry.status = "ok"
        entry.cover_path = str(cover_path)
        return entry

    detail = collector.fetch(entry.note_id, entry.xsec_token)
    if detail.status != CollectionStatus.OK:
        entry.status = detail.status.value
        entry.error = detail.error or ""
        return entry

    entry.image_count = len(detail.image_urls)
    if not detail.image_urls:
        entry.status = "not_found"
        entry.error = "no images in response"
        return entry

    note_dir.mkdir(parents=True, exist_ok=True)
    cover_url = detail.image_urls[0]
    try:
        resp = requests.get(cover_url, timeout=DEFAULT_TIMEOUT, stream=True)
        resp.raise_for_status()
        with cover_path.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                fh.write(chunk)
    except (requests.RequestException, OSError) as exc:
        entry.status = "download_failed"
        entry.error = str(exc)
        return entry

    entry.status = "ok"
    entry.cover_path = str(cover_path)
    return entry


# ---------- Queue file ----------

def _load_or_init_queue(queue_path: Path, input_path: Path) -> list[CoverQueueEntry]:
    if queue_path.exists():
        try:
            data = json.loads(queue_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {"entries": []}
        existing = {e["note_id"]: CoverQueueEntry(**e) for e in data.get("entries", []) if e.get("note_id")}
    else:
        existing = {}

    new_rows = _read_input_rows(input_path)
    queue: list[CoverQueueEntry] = []
    for row in new_rows:
        nid = row["note_id"]
        if not nid:
            continue
        if nid in existing:
            entry = existing[nid]
            # update url/token in case the source workbook refreshed the xsec_token
            entry.url = row["url"]
            entry.xsec_token = row["xsec_token"] or entry.xsec_token
            entry.kol = row["kol"] or entry.kol
            entry.source_row = row["source_row"]
        else:
            entry = CoverQueueEntry(
                note_id=nid,
                xsec_token=row["xsec_token"],
                url=row["url"],
                kol=row["kol"],
                source_row=row["source_row"],
            )
        queue.append(entry)
    return queue


def _save_queue(queue_path: Path, queue: Sequence[CoverQueueEntry]) -> None:
    payload = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "entries": [e.as_dict() for e in queue],
    }
    queue_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_input_rows(path: Path) -> list[dict]:
    wb = load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    headers = [c.value for c in ws[1]]
    column_map = resolve_columns([str(h) if h else "" for h in headers])
    header_index = {h: i for i, h in enumerate(headers) if h}

    url_col = column_map["url"]
    kol_col = column_map["kol"]
    if not url_col:
        raise SystemExit("input workbook missing required column: 链接/URL")

    rows: list[dict] = []
    for row_idx, raw in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if all(cell in (None, "") for cell in raw):
            continue
        url = str(raw[header_index[url_col]] or "")
        note_id, xsec_token = parse_xhs_url(url)
        if not note_id:
            continue
        kol = str(raw[header_index[kol_col]]) if kol_col else ""
        rows.append({
            "source_row": row_idx,
            "url": url,
            "note_id": note_id,
            "xsec_token": xsec_token,
            "kol": kol,
        })
    return rows


# ---------- Report ----------

def _build_report(queue: Sequence[CoverQueueEntry]) -> CoverFetchReport:
    report = CoverFetchReport(total=len(queue), entries=list(queue))
    for e in queue:
        if e.status == "ok":
            report.ok += 1
        elif e.status == "mcp_offline":
            report.mcp_offline += 1
        elif e.status == "auth_required":
            report.auth_required += 1
        elif e.status == "not_found":
            report.not_found += 1
        elif e.status == "parse_error":
            report.parse_error += 1
        elif e.status == "download_failed":
            report.download_failed += 1
        else:
            report.pending += 1
    return report


def _print_summary(report: CoverFetchReport, queue_path: Path) -> None:
    print(
        f"\n[cover-fetch] done · {report.total} total · "
        f"ok={report.ok} pending={report.pending} "
        f"mcp_offline={report.mcp_offline} auth={report.auth_required} "
        f"not_found={report.not_found} parse_error={report.parse_error} "
        f"download_failed={report.download_failed}"
    )
    print(f"[cover-fetch] queue: {queue_path}")
    if report.mcp_offline or report.pending:
        print("[cover-fetch] re-run this command once MCP is back online (cached responses will be reused)")
