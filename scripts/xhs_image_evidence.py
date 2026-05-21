#!/usr/bin/env python3
"""XHS image-note content analysis CLI.

End-to-end pipeline:
  Excel input
   → normalize columns + parse URL
   → collect evidence via agent-reach (or manual-dump fallback)
   → download images + build contact sheets
   → extract content features
   → diagnose per row × per platform (JD/TM)
   → generate per-row NextAction
   → aggregate by category and pain-cover
   → write workbook + HTML report + manifest
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

# Allow running both as `python scripts/xhs_image_evidence.py` and as
# `python -m scripts.xhs_image_evidence` by relaxing the import path.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scripts.aggregate import (  # type: ignore
        aggregate_by_category,
        aggregate_by_pain_cover,
        pick_reference_samples,
    )
    from scripts.classify import compute_thresholds, diagnose_row
    from scripts.collectors import (  # type: ignore
        AgentReachCollector,
        Collector,
        ManualDumpCollector,
        PlaywrightSafeCollector,
        SafeCollectorConfig,
    )
    from scripts.collectors.base import CollectionStatus, NoteDetail  # type: ignore
    from scripts.columns import resolve_columns
    from scripts.cover_fetch import run_cover_fetch
    from scripts.excel_output import build_formulas_table, write_workbook
    from scripts.features import extract_features
    from scripts.html_output import dump_manifest, render_report, write_report
    from scripts.category_summary import render_category_summary
    from scripts.image_download import build_contact_sheet, download_images
    from scripts.metrics import to_float, to_percent
    from scripts.nextaction import generate as generate_action
    from scripts.pre_collect import annotate_pre_collect
    from scripts.url_parse import parse_xhs_url
else:
    from .aggregate import (
        aggregate_by_category,
        aggregate_by_pain_cover,
        pick_reference_samples,
    )
    from .classify import compute_thresholds, diagnose_row
    from .collectors import (
        AgentReachCollector,
        Collector,
        ManualDumpCollector,
        PlaywrightSafeCollector,
        SafeCollectorConfig,
    )
    from .collectors.base import CollectionStatus, NoteDetail
    from .columns import resolve_columns
    from .cover_fetch import run_cover_fetch
    from .excel_output import build_formulas_table, write_workbook
    from .features import extract_features
    from .html_output import dump_manifest, render_report, write_report
    from .category_summary import render_category_summary
    from .image_download import build_contact_sheet, download_images
    from .metrics import to_float, to_percent
    from .nextaction import generate as generate_action
    from .pre_collect import annotate_pre_collect
    from .url_parse import parse_xhs_url


# ---------- Pipeline ----------

def run_pipeline(args: argparse.Namespace) -> int:
    input_path = Path(args.input).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    images_root = output_dir / "images"
    contact_root = output_dir / "contact_sheets"
    cache_root = output_dir / "metadata" / "cache"
    cache_root.mkdir(parents=True, exist_ok=True)

    rows = _read_input_rows(input_path)
    if not rows:
        print(f"[xhs-image-note] input has no rows: {input_path}", file=sys.stderr)
        return 1

    collector = _build_collector(args, cache_root)
    if collector is not None:
        ready, reason = collector.health_check()
        if not ready and not args.skip_health_check:
            print(f"[xhs-image-note] collector not ready: {reason}", file=sys.stderr)
            print("[xhs-image-note] re-run with --skip-health-check to proceed offline", file=sys.stderr)
            return 2

    benchmarks = _load_benchmarks(args.benchmarks) if args.benchmarks else None
    thresholds = compute_thresholds(rows, benchmarks=benchmarks)
    print(
        f"[xhs-image-note] thresholds ({thresholds.source}): "
        f"CTR={thresholds.ctr}, CPC={thresholds.cpc}, "
        f"JD_UV_T7={thresholds.jd_uv_t7}, JD_CPUV_T7={thresholds.jd_cpuv_t7}, "
        f"TM_UV_T7={thresholds.tm_uv_t7}, TM_CPUV_T7={thresholds.tm_cpuv_t7}"
    )

    if collector is not None and not args.no_collect:
        _collect_evidence(rows, collector, images_root, contact_root, args.concurrency)
    else:
        for r in rows:
            r.setdefault("collection_status", CollectionStatus.SKIPPED.value)
            r.setdefault("collector_name", "none")

    _attach_staged_covers(rows, images_root)
    _annotate_rows(rows, thresholds)
    annotate_pre_collect(rows)

    aggregates = {
        "overall": aggregate_by_category(rows),
        "pain_cover": aggregate_by_pain_cover(rows),
        "formulas": build_formulas_table(rows),
        "references": pick_reference_samples(rows),
    }

    workbook_path = output_dir / "xhs-image-note-analysis.xlsx"
    write_workbook(workbook_path, rows, aggregates)

    job_name = args.job_name or input_path.stem
    report_path = output_dir / "xhs-image-note-analysis-report.html"
    report_html = render_report(rows, aggregates, job_name, standalone=False, output_root=output_dir)
    write_report(report_html, report_path)

    if args.standalone:
        standalone_path = output_dir / "xhs-image-note-analysis-report-standalone.html"
        standalone_html = render_report(rows, aggregates, job_name, standalone=True, output_root=output_dir)
        write_report(standalone_html, standalone_path)
        standalone_msg = f"  · standalone: {standalone_path}\n"
    else:
        standalone_msg = ""

    # 类型聚合视图(FTE 周报式):每个内容方向一张卡 + 嵌入式 Work/No-work/Next action
    category_summary_path = output_dir / "xhs-image-note-category-summary.html"
    category_summary_html = render_category_summary(aggregates, job_name, images_root)
    write_report(category_summary_html, category_summary_path)

    manifest_path = output_dir / "metadata" / "manifest_all.json"
    dump_manifest(rows, manifest_path)

    ok = sum(1 for r in rows if r.get("collection_status") == "ok")
    failed = len(rows) - ok
    print(
        f"\n[xhs-image-note] done · {len(rows)} rows, {ok} collected ok, {failed} failed/skipped\n"
        f"  · workbook       : {workbook_path}\n"
        f"  · per-post html  : {report_path}\n"
        f"  · category summ. : {category_summary_path}\n"
        f"  · manifest       : {manifest_path}\n"
        f"{standalone_msg}"
    )
    return 0


# ---------- Input ----------

def _read_input_rows(path: Path) -> list[dict]:
    wb = load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]

    headers = [c.value for c in ws[1]]
    column_map = resolve_columns([str(h) if h else "" for h in headers])
    if column_map.required_missing():
        raise SystemExit(
            f"input workbook missing required columns: {column_map.required_missing()}"
        )

    header_index = {h: i for i, h in enumerate(headers) if h}

    rows: list[dict] = []
    for row_idx, raw in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if all(cell in (None, "") for cell in raw):
            continue
        row: dict = {"source_row": row_idx}

        for canon in (
            "kol", "category", "subcategory", "pain_point", "cover",
            "publish_date", "url",
        ):
            source = column_map[canon]
            if source and source in header_index:
                row[canon] = raw[header_index[source]]
            else:
                row[canon] = None

        for numeric_canon in (
            "spend_pct", "spend", "ctr", "cpc",
            "jd_cpuv_cum", "jd_uv_cum", "jd_cpuv_t7", "jd_uv_t7",
            "tm_cpuv_cum", "tm_uv_cum", "tm_cpuv_t7", "tm_uv_t7",
        ):
            source = column_map[numeric_canon]
            value = raw[header_index[source]] if source and source in header_index else None
            if numeric_canon in ("spend_pct", "ctr", "jd_uv_cum", "jd_uv_t7", "tm_uv_cum", "tm_uv_t7"):
                row[numeric_canon] = to_percent(value)
            else:
                row[numeric_canon] = to_float(value)

        url = str(row.get("url") or "")
        note_id, xsec_token = parse_xhs_url(url)
        row["url"] = url
        row["note_id"] = note_id
        row["xsec_token"] = xsec_token

        rows.append(row)
    return rows


def _load_benchmarks(path: str) -> dict:
    return json.loads(Path(path).expanduser().read_text(encoding="utf-8"))


# ---------- Collector ----------

def _build_collector(args: argparse.Namespace, cache_root: Path) -> Collector | None:
    if args.collector == "none":
        return None
    if args.collector == "manual-dump":
        if not args.dumps_dir:
            raise SystemExit("--dumps-dir is required when --collector=manual-dump")
        return ManualDumpCollector(Path(args.dumps_dir).expanduser().resolve())
    if args.collector == "agent-reach":
        return AgentReachCollector(cache_dir=cache_root, timeout=args.timeout)
    # default: playwright-safe (pure simulation, no MCP dependency)
    images_root = cache_root.parent.parent / "images"
    profile_dir = (
        Path(args.profile_dir).expanduser().resolve()
        if args.profile_dir
        else cache_root.parent.parent / ".xhs_profile"
    )
    cookies_storage = (
        Path(args.cookies_storage).expanduser().resolve()
        if args.cookies_storage
        else None  # SafeCollectorConfig will use its DEFAULT_LINKCHECK_STORAGE
    )
    cfg = SafeCollectorConfig(
        profile_dir=profile_dir,
        images_root=images_root,
        cache_dir=cache_root,
        cookies_storage=cookies_storage if cookies_storage else SafeCollectorConfig.__dataclass_fields__["cookies_storage"].default,
        ytdlp_enabled=not args.no_ytdlp,
        ytdlp_download_video=args.download_videos,
        risk_policy="stop",
        headless=args.headless,
    )
    return PlaywrightSafeCollector(cfg)


def _collect_evidence(
    rows: list[dict],
    collector: Collector,
    images_root: Path,
    contact_root: Path,
    concurrency: int,
) -> None:
    images_root.mkdir(parents=True, exist_ok=True)
    contact_root.mkdir(parents=True, exist_ok=True)

    def work(row: dict) -> tuple[dict, NoteDetail]:
        detail = collector.fetch(row.get("note_id") or "", row.get("xsec_token") or "")
        # PlaywrightSafeCollector 已经在 fetch 中下完图（需要 cookies + Referer）
        # 其它 collectors 只返回 URL，需要走 download_images 用普通 requests
        if detail.is_ok and detail.image_urls and not detail.image_paths:
            download_images(detail, images_root)
        if detail.image_paths and not detail.contact_sheet_path:
            build_contact_sheet(detail, contact_root)
        return row, detail

    # PlaywrightSafeCollector 必须串行（单浏览器、单 page）；其他 collector 可并行
    is_safe = getattr(collector, "name", "") == "playwright-safe"
    effective_concurrency = 1 if is_safe else max(1, concurrency)

    try:
        with ThreadPoolExecutor(max_workers=effective_concurrency) as pool:
            futures = [pool.submit(work, row) for row in rows]
            for fut in as_completed(futures):
                row, detail = fut.result()
                row["collection_status"] = detail.status.value
                row["collector_name"] = collector.name
                row["note_type"] = detail.note_type or ""
                row["title"] = detail.title or ""
                row["desc"] = detail.desc or ""
                row["image_urls"] = list(detail.image_urls)
                row["image_paths"] = [str(p) for p in detail.image_paths]
                row["cover_path"] = str(detail.cover_path) if detail.cover_path else ""
                row["contact_sheet_path"] = str(detail.contact_sheet_path) if detail.contact_sheet_path else ""
                row["cache_path"] = str(detail.cache_path) if detail.cache_path else ""
                row["collection_error"] = detail.error
    finally:
        if hasattr(collector, "close"):
            try:
                collector.close()
            except Exception:
                pass


def _attach_staged_covers(rows: list[dict], images_root: Path) -> None:
    """Pick up covers staged by the `covers` subcommand even when analyze runs
    with --no-collect."""
    for r in rows:
        if r.get("cover_path"):
            continue
        nid = r.get("note_id")
        if not nid:
            continue
        cover = images_root / nid / "cover.jpg"
        if cover.exists() and cover.stat().st_size > 0:
            r["cover_path"] = str(cover)


def _annotate_rows(rows: list[dict], thresholds) -> None:
    for row in rows:
        title = row.get("title") or ""
        desc = row.get("desc") or ""
        image_count = len(row.get("image_urls") or [])
        features = extract_features(title, desc, image_count)
        row["features"] = features.as_dict()

        diag_jd = diagnose_row(row, thresholds, "jd")
        diag_tm = diagnose_row(row, thresholds, "tm")
        primary = _pick_primary_diagnosis(diag_jd, diag_tm, row)
        row["diagnosis"] = primary.as_dict()
        row["diagnosis_jd"] = diag_jd.as_dict()
        row["diagnosis_tm"] = diag_tm.as_dict()
        row["action"] = generate_action(primary, features).as_dict()


def _pick_primary_diagnosis(jd, tm, row):
    """SK-II priority: prefer the platform that actually has data,
    fall back to the better conclusion when both have data."""
    if row.get("jd_uv_t7") is not None and row.get("tm_uv_t7") is None:
        return jd
    if row.get("tm_uv_t7") is not None and row.get("jd_uv_t7") is None:
        return tm
    # both present — pick the more decisive verdict (双优 > 跑量 > 待修 > 高危 > 不足)
    order = ["双优", "跑量", "后端待修", "前端待修", "低效", "样本不足"]
    def rank(d) -> int:
        c = d.conclusion or ""
        for i, key in enumerate(order):
            if key in c:
                return i
        return 99
    return jd if rank(jd) <= rank(tm) else tm


# ---------- CLI ----------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="xhs_image_evidence")
    sub = parser.add_subparsers(dest="command", required=True)

    analyze = sub.add_parser("analyze", help="run full image-note analysis pipeline")
    analyze.add_argument("--input", required=True, help="source Excel workbook path")
    analyze.add_argument("--output-dir", required=True, help="output directory")
    analyze.add_argument("--collector", default="playwright-safe",
                         choices=("playwright-safe", "agent-reach", "manual-dump", "none"),
                         help="evidence collector; default playwright-safe (pure simulation, no MCP)")
    analyze.add_argument("--dumps-dir", default=None, help="manual-dump source dir")
    analyze.add_argument("--benchmarks", default=None, help="threshold benchmarks JSON")
    analyze.add_argument("--standalone", action="store_true",
                         help="also write a standalone HTML with data-URI images")
    analyze.add_argument("--no-collect", action="store_true",
                         help="skip live collection (analytics scaffold only)")
    analyze.add_argument("--skip-health-check", action="store_true",
                         help="bypass collector health checks")
    analyze.add_argument("--concurrency", type=int, default=4,
                         help="parallel collectors (forced to 1 for playwright-safe)")
    analyze.add_argument("--timeout", type=int, default=30,
                         help="per-request timeout in seconds (agent-reach only)")
    analyze.add_argument("--profile-dir", default=None,
                         help="playwright-safe: persistent Chrome profile dir "
                              "(default: <output>/.xhs_profile)")
    analyze.add_argument("--cookies-storage", default=None,
                         help="playwright-safe: path to a Playwright storage_state JSON to seed cookies"
                              " (default: linkcheck/xhs_v3_storage.json)")
    analyze.add_argument("--no-ytdlp", action="store_true",
                         help="playwright-safe: disable yt-dlp video-note fallback")
    analyze.add_argument("--download-videos", action="store_true",
                         help="playwright-safe: download .mp4 too (default: thumbnail only)")
    analyze.add_argument("--headless", action="store_true",
                         help="playwright-safe: run Chrome headless (NOT recommended — "
                              "XHS detects headless aggressively)")
    analyze.add_argument("--job-name", default=None,
                         help=f"report title (default: input file stem, current = {datetime.now():%Y-%m-%d})")

    covers = sub.add_parser("covers", help="stage cover images via agent-reach (decoupled from analyze)")
    covers.add_argument("--input", required=True, help="source Excel workbook path")
    covers.add_argument("--output-dir", required=True, help="output directory (shared with analyze)")
    covers.add_argument("--concurrency", type=int, default=4)
    covers.add_argument("--timeout", type=int, default=30)
    covers.add_argument("--skip-health-check", action="store_true",
                        help="proceed even if agent-reach doctor reports xhs offline")
    covers.add_argument("--refetch", action="store_true",
                        help="retry every entry, including ones marked ok")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "analyze":
        return run_pipeline(args)
    if args.command == "covers":
        run_cover_fetch(
            input_path=Path(args.input).expanduser().resolve(),
            output_dir=Path(args.output_dir).expanduser().resolve(),
            concurrency=args.concurrency,
            timeout=args.timeout,
            skip_health_check=args.skip_health_check,
            only_pending=not args.refetch,
        )
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
