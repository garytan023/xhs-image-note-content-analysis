---
name: xhs-image-note-content-analysis
description: Evidence-backed Xiaohongshu/XHS 图文笔记 (image-note) content-direction analysis for SK-II / FTE / beauty-brand weekly reports. Use when the user provides an Excel workbook of image-note links with KOL/内容分类/内容细分/痛点场景/封面/CTR/CPC/JD/TM CPUV/UV% columns and wants per-post diagnosis, 痛点场景 × 封面 cross-tabs, "Work / No work" reusable formulas, 逐篇 NextAction (改 / 不改 / 不要改什么), or a shareable HTML decision report. Now ships with a built-in **playwright-safe** collector (pure-simulation Chrome + linkcheck cookie injection + yt-dlp video fallback) so analysis no longer depends on the xiaohongshu MCP being online. Companion skill to xhs-video-content-analysis — choose this skill when input is image-note heavy or when the user references FTE 周报式 deliverables (Overall 内容方向 / ByPost 数据诊断 / ByPost 内容特征 / 类型内容做法总结 / 逐篇 NextAction).
---

# XHS Image-Note Content Analysis

Analyze Xiaohongshu **图文笔记** (image-note) campaigns for SK-II / FTE / beauty brands. Evidence first, decision second, action third. Produces the same shape of deliverable as a hand-built FTE 周报: a ten-sheet workbook plus a shareable HTML decision report.

## Default Collection Mode: `playwright-safe` (pure simulation)

Since 2026-05, the skill collects evidence by **driving a real Chromium via Playwright** instead of going through the Xiaohongshu MCP. This is the same architecture used by `linkcheck-v5` for FTE 周报 production. Three properties matter:

- **No MCP dependency** — works even when `agent-reach doctor` reports xiaohongshu offline.
- **Account-safe pacing** — random viewport / UA / 25-55s inter-link interval / 12-18s page-stable wait / 4-7s human-like warmup (mouse + scroll) before any DOM read.
- **Risk-aware** — detects visible login modal / captcha / 访问过于频繁 text in the top 800 chars of body, and **stops the whole batch** on first signal (`risk_policy="stop"`). Snapshots the offending page to `images/_risk_<ts>_<note_id>.png` for postmortem.

For video notes, it falls back to `yt-dlp --cookies-from-browser chrome --write-all-thumbnails` to retrieve the real publisher-uploaded cover (and optionally the .mp4).

The previous `agent-reach` and `manual-dump` collectors are still selectable via `--collector`, but are no longer the default.

## Core Rule

Do not present title-only or cover-only guesses as image-note analysis. A row is evidence-backed only after at least one of these is true:

- the note's images were successfully downloaded to `images/<note_id>/cover_*.png` by the `playwright-safe` collector, or
- the note was an `agent-reach` cache hit with parsed `image_list[]`, or
- a `.dump` page snapshot was parsed and structured fields were extracted, or
- the row is explicitly marked with a collection failure status (`mcp_offline`, `auth_required`, `not_found`, `parse_error`).

Separate facts from analysis:

- **Facts**: source workbook metrics, note URL, downloaded images (`image_paths`), parsed title / desc / tag_list / note_type, collection status.
- **Analysis**: hook quality, structure order, FTE position, CTA position, evidence features, 4-quadrant classification, reusable formula, brand action.

## Quick Start

Input: an Excel workbook with at minimum a link column (`链接` / `URL` / `笔记链接`). All other columns are matched by fuzzy alias.

```bash
python scripts/xhs_image_evidence.py analyze \
  --input "/path/to/0501-0517 FTE superiority data.xlsx" \
  --output-dir "/path/to/output/xhs_image_analysis_FTE_<date>" \
  --standalone
```

Defaults:
- `--collector playwright-safe`
- `--concurrency` forced to **1** when the safe collector is in play (single shared browser)
- `--ytdlp` enabled (video-note thumbnails); `--download-videos` off (don't pull MP4 bytes unless asked)
- Cookies seeded from `linkcheck/xhs_v3_storage.json` if present, else first run will require the user to log in once in the visible Chrome window

For metrics/report scaffold only (no live collection), use `--collector none`.

To force a benchmark instead of sample medians: `--benchmarks /path/to/benchmarks.json`.

### Flag reference (playwright-safe specific)

| Flag | Default | Purpose |
|---|---|---|
| `--profile-dir <path>` | `<output>/.xhs_profile` | Persistent Chromium user-data-dir (preserves login state) |
| `--cookies-storage <path>` | linkcheck/xhs_v3_storage.json | Playwright storage_state JSON to inject `web_session` on first run |
| `--no-ytdlp` | (off) | Disable video-note fallback entirely |
| `--download-videos` | (off) | Also save `.mp4` to `images/<note_id>/videos/cover.mp4` |
| `--headless` | (off) | Run headless — **not recommended**, XHS detects headless aggressively |
| `--skip-health-check` | (off) | Don't run `collector.health_check()` pre-flight |

### Fallback collectors

```bash
# Old MCP-based path (still works when xiaohongshu MCP is online)
--collector agent-reach

# Static dump files (no network)
--collector manual-dump --dumps-dir /path/to/dumps

# No collection — analytics scaffold only, no images
--collector none --no-collect
```

## Workflow

1. **Preserve the source workbook** — never overwrite.
2. **Read & normalize** — fuzzy-match column names; extract `note_id` and `xsec_token` from each `/explore/<note_id>?xsec_token=...` URL.
3. **Normalize metrics**:
   - `CTR` → `CTR%`
   - `CPC` (raw)
   - `JD CPUV T7` / `JD UV% T7` / `JD CPUV 累计` / `JD UV% 累计`
   - `TM CPUV T7` / `TM UV% T7` / `TM CPUV 累计` / `TM UV% 累计`
4. **Collect evidence** — `playwright-safe` per row (default):
   - Random viewport, random UA, persistent Chrome profile in `<output>/.xhs_profile/`
   - On first run: inject `web_session` cookies from `linkcheck/xhs_v3_storage.json`
   - Navigate → wait 12-18s → human warmup (mouse + scroll) → risk detect → metadata + DOM carousel extract
   - Strategy cascade per note: ① `__INITIAL_STATE__` metadata URLs → ② main-carousel DOM (`.swiper` scored by bullets × slides × imgs) → ③ video → yt-dlp thumbnail → ④ container `element.screenshot()` final fallback
   - Download via `page.context.request.get()` with proper `Referer` + `Origin` + `Sec-Fetch-*` (reuses the cookie context — bypasses xhscdn 403)
   - Save downloaded files to `images/<note_id>/cover_NN.png` and structured metadata to `metadata/cache/<note_id>.json`
   - On risk-signal trigger: snapshot the page to `images/_risk_<ts>_<note_id>.png` and stop the whole batch
5. **Build contact sheets** at `contact_sheets/<note_id>.jpg` (3-col grid from downloaded images).
6. **Extract content features** per row:
   - `标题`, `前3行`, `正文总行数`, `内图数量`
   - `正文结构顺序` (问题→方案→证据→产品 / 场景→痛点→产品→效果 / ...)
   - `产品证明占比` (rows containing SK-II / 神仙水 / PITERA / 前后对比 / 实拍 ÷ total rows)
   - `FTE 位置` (开头 / 中段 / 结尾)
   - `CTA 位置` + `CTA 行数/位置`
   - `证据特征` (前后对比 / 实拍 / 数据 / 真人 / 成分 / 场景 / 口碑)
7. **Classify per row** — 4 quadrants using sample medians unless `--benchmarks` is provided:
   - High CTR + high backend UV% → `双优素材`
   - High CTR + low backend UV% → `点击陷阱`
   - Low CTR + high backend UV% → `精准潜力`
   - Low CTR + low backend UV% → `低效高危`
   - JD and TM are scored **separately**, not merged.
8. **Aggregate** across three dimensions:
   - `内容分类` + `内容细分`
   - `痛点场景` × `封面` cross-tab
   - `本轮参考样本` (auto-pick Top双优 per 内容分类)
9. **Produce decisions**:
   - `类型内容做法总结` — per 内容分类: `Work: 可复用公式` and `No work: 应规避公式`
   - `逐篇 NextAction` — per post: `是否需要改` / `Next action` / `参考样本` / `不要改什么`
10. **Render outputs** (4 deliverables, every run):
    - `xhs-image-note-analysis.xlsx` — ten sheets matching FTE 周报 shape (data layer)
    - `xhs-image-note-analysis-report.html` — **per-post** decision report; one card per note, sorted 双优 → 跑量 → 待修 → 高危; embedded covers (file-path or data-URI with `--standalone`)
    - `xhs-image-note-category-summary.html` — **per-category aggregate** report (FTE 周报式) with:
      - Hero: top-2 Top-sample covers (data-URI)
      - Overview table: one row per `内容分类 / 内容细分`
      - Per-category cards: KPI chips + 痛点场景表现 + 封面影响因素 + 参考样本 (4-thumb strip per ref) + **embedded** Work / No-work / Next action dark block
      - Standalone 本轮参考样本 grid: full data-URI hero per reference
      - Always standalone — images embedded as data URIs (~5MB for ~12 cards)
    - `xhs-image-note-analysis-report-standalone.html` (only when `--standalone` is set) — per-post view with data-URI images
    - `metadata/manifest_all.json` — full index of notes, statuses, paths

The **per-post** view answers "what should I do with note X?"; the **per-category** view answers "what's the working pattern for content type Y?". They share the same data layer (`aggregates`).

## Account-Safety Constants (playwright-safe)

Defined in `scripts/collectors/playwright_safe.py`. Tighten if you start seeing risk signals.

| Constant | Default | Why |
|---|---|---|
| `MAX_LINKS_PER_RUN` | 25 | Soft cap before recommending a break |
| `LINK_INTERVAL` | `(25, 55)`s | Random pause between notes |
| `PAGE_STABLE_WAIT` | `(12, 18)`s | Settle after `domcontentloaded` |
| `HUMAN_WARMUP_WAIT` | `(4, 7)`s | Pre-action human pause |
| `RISK_TEXT_KEYWORDS` | "验证码", "请求过于频繁", ... | Stop signals — must appear in title or first 800 chars of body |
| `risk_policy` | `"stop"` | Hard-stops the batch; switch to `"skip"` only if account-safety is genuinely not a concern |

## Analysis Checklist

For every row, inspect and record:

- whether the first image / cover matches the 痛点场景 promise
- whether the image sequence builds a use case, comparison, routine, or lifestyle proof
- where the product first appears (title / 前3行 / 中段 / 结尾)
- whether the product is a necessary reason or a tag-on mention
- where the CTA sits and whether it feels native vs hard-sell
- how CTR and backend UV% (JD / TM separately) agree or diverge
- what SK-II / FTE should copy, change, or avoid
- for 双优素材, explicitly record what **NOT** to change (protect the asset)

For detailed judgment rules and quadrant thresholds, read `references/analysis-framework.md`.
For SK-II-specific reusable formula patterns, read `references/skii-content-formulas.md`.

## Output Expectations

Final deliverables should be direct and shareable:

- State how many rows were processed, how many successfully collected, how many failed by which failure mode.
- Treat parse-success-with-images rows as full evidence rows; treat parse-failure or risk-stop rows as collection failures, not analysis rows.
- Link **all four** artifacts: workbook, per-post HTML, **category summary HTML** (this is usually the most shareable one), and manifest.
- Mention whether per-post HTML is standalone (images embedded as data URIs); category summary is **always** standalone.
- Call out caveats: small sample size per cell, JD/TM divergence, missing 痛点场景 / 封面 labels in source data, xsec_token expiry, account-safety stop events.
- When sharing externally, prefer `xhs-image-note-category-summary.html` — it is self-contained (data-URI images, no external paths) and shows the strategic picture without per-post noise.

## Guardrails

- Do not run with `--headless` unless explicitly asked — XHS profile-fingerprint detection is much stricter against headless Chromium.
- Do not raise concurrency above 1 when using `playwright-safe` — one browser, one page; the runner will silently force concurrency=1 anyway.
- Do not embed large image folders into HTML; embed only the cover and 2-3 representative inner images per row.
- Do not invent metrics that were not in the source workbook. Mark blanks as `—`.
- Do not infer causality from small samples; phrase metric reads as evidence-backed hypotheses.
- Do not merge JD and TM into one conclusion unless the user explicitly asks.
- Do not overwrite the user's source workbook.
- For 双优素材, always populate `不要改什么` — protecting working assets is part of the deliverable.
- When the safe collector lands a `_risk_<ts>.png` snapshot, **inspect it first**. Don't just rerun — diagnose whether it's a real captcha (stop and rotate cookies) or a false positive (relax the keyword list).

## Companion Skills

- **xhs-video-content-analysis** — Use when the input is video-heavy. Shares quadrant definitions but uses ASR + keyframes for evidence. The two skills share the **same** yt-dlp invocation pattern for video downloads.
- **xhs-ad-analyst** — Use for ad-account 调控 (budget / bid / scaling). Shares 4-quadrant + 3-layer attribution language but operates on campaign tables, not content tables.
- **agent-reach** — Optional MCP-based collector, kept as fallback. Run `agent-reach doctor` before using `--collector agent-reach`. No longer required for the default workflow.
- **linkcheck-v5** (`/Users/garytan/Library/CloudStorage/OneDrive-insidemedia.net/GT Mac office/AI/linkcheck/`) — Source of the `xhs_v3_storage.json` cookie state. Re-run `linkcheck` once a month to refresh `web_session` if it expires.
