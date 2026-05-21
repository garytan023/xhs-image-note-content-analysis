"""Conclusion-first HTML decision report.

Style modeled on xhs-video-content-analysis: magazine-grade hero + warm SK-II
palette + colour-coded case cards. Content is conclusion-only — no raw data
tables; the workbook owns the data layer.

Sections:
  HEADER       hero + 5 totals + 2 hero covers
  核心判断      main-takeaway + 4 reading rules
  类型公式      Work / No work per 内容分类 (dark cards)
  本轮参考样本   2-col rows with cover + title + 数据结论
  逐篇结论卡片   N cards, colour-coded by quadrant, conclusion-only fields
  FOOTER       caveats
"""

from __future__ import annotations

import base64
import html as html_lib
import json
import mimetypes
import re
from pathlib import Path
from typing import Sequence


# ---------- Palette (matches xhs-video skill) ----------

CSS = """
:root {
  --ink: #202521;
  --muted: #66716b;
  --paper: #f7f8f4;
  --line: #dce2da;
  --green: #1f6b56;
  --coral: #d95841;
  --amber: #e5a72f;
  --blue: #2d6cdf;
  --dark: #202521;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink);
  font-family: Inter, "PingFang SC", "Microsoft YaHei", Arial, sans-serif; line-height: 1.55; }
a { color: var(--green); text-decoration: none; }
img { display: block; max-width: 100%; }
header, section, footer { padding: 48px clamp(18px, 5vw, 72px); }
header { min-height: 70vh; display: grid; grid-template-columns: 1.1fr .9fr; gap: 36px; align-items: center; border-bottom: 1px solid var(--line); }
h1 { margin: 0; font-size: clamp(34px, 6vw, 76px); line-height: .98; }
h1 strong { color: var(--green); }
h2 { margin: 0 0 18px; font-size: clamp(26px, 3.5vw, 42px); line-height: 1.05; }
h3 { margin: 0 0 8px; font-size: 18px; }
p { color: var(--muted); margin: 0 0 8px; }
.hero-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.hero-grid figure { margin: 0; }
.hero-grid img { height: 280px; width: 100%; object-fit: cover; border-radius: 10px; box-shadow: 0 16px 40px rgba(32,37,33,.15); }
.hero-grid figcaption { color: var(--muted); font-size: 12px; margin-top: 6px; }
.placeholder { height: 280px; border-radius: 10px; background: repeating-linear-gradient(45deg, #eef2ec, #eef2ec 8px, #e0e6dd 8px, #e0e6dd 16px); display: grid; place-items: center; color: var(--muted); font-size: 13px; }
.stats { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-top: 30px; }
.stat { background: white; border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
.stat b { display: block; font-size: 30px; line-height: 1.05; }
.stat span { color: var(--muted); font-size: 12px; }
.summary { display: grid; grid-template-columns: 1.1fr .9fr; gap: 22px; }
.main-takeaway { background: var(--green); color: white; border-radius: 12px; padding: 32px; }
.main-takeaway h2 { color: white; }
.main-takeaway p { color: rgba(255,255,255,.85); font-size: 17px; }
.finding { background: white; border-left: 6px solid var(--coral); border-radius: 10px; padding: 18px 20px; margin-bottom: 12px; }
.finding.fg-green { border-left-color: var(--green); }
.finding.fg-blue { border-left-color: var(--blue); }
.finding.fg-amber { border-left-color: var(--amber); }
.finding h3 { color: var(--ink); }
.finding p { color: var(--muted); }
.formula-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }
.formula { background: var(--dark); color: white; border-radius: 12px; padding: 22px; min-height: 250px; display: flex; flex-direction: column; }
.formula h3 { color: white; }
.formula .tag { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; background: rgba(255,255,255,.12); margin-bottom: 8px; }
.formula .sub { color: rgba(255,255,255,.55); font-size: 12px; margin-bottom: 12px; }
.formula .block { margin-top: auto; }
.formula .block b { color: white; font-size: 12px; letter-spacing: .05em; }
.formula .block p { color: rgba(255,255,255,.82); font-size: 14px; }
.formula .work b { color: #9ee7c6; }
.formula .nowork b { color: #ffb39e; }

.ref-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 18px; }
.ref-card { background: white; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; display: flex; flex-direction: column; }
.ref-card .media { background: #111; aspect-ratio: 4/5; }
.ref-card .media img { width: 100%; height: 100%; object-fit: cover; }
.ref-card .media .placeholder { height: 100%; border-radius: 0; }
.ref-card .body { padding: 18px 20px; }
.ref-card .kol { color: var(--muted); font-size: 13px; margin-bottom: 4px; }
.ref-card .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; margin-right: 6px; background: #e6f4ee; color: #155745; }
.ref-card .pill.amber { background: #fdf2dc; color: #6b4d10; }
.ref-card .pill.blue { background: #e3edff; color: #173a7c; }
.ref-card .scope { color: var(--muted); font-size: 13px; margin-top: 8px; }

.case-grid { display: grid; grid-template-columns: 1fr; gap: 14px; }
.case-card { display: grid; grid-template-columns: minmax(260px, .8fr) minmax(360px, 1.2fr); background: white; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
.case-card.q-double { border-top: 6px solid var(--green); }
.case-card.q-volume { border-top: 6px solid var(--blue); }
.case-card.q-fix-be { border-top: 6px solid var(--coral); }
.case-card.q-fix-fe { border-top: 6px solid var(--amber); }
.case-card.q-risk { border-top: 6px solid #872a1a; }
.case-card.q-insuf { border-top: 6px solid var(--line); }
.case-media { background: #111; min-height: 280px; }
.case-media img { width: 100%; height: 100%; min-height: 280px; object-fit: cover; }
.case-body { padding: 22px 24px; }
.case-body .meta { color: var(--muted); font-size: 13px; margin-bottom: 6px; }
.case-body h3 { margin: 0 0 10px; }
.case-body .pill-row { margin: 6px 0 14px; }
.case-body .pill { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; margin-right: 6px; margin-bottom: 4px; }
.pill-green { background: #e6f4ee; color: #155745; }
.pill-blue { background: #e3edff; color: #173a7c; }
.pill-coral { background: #fde6df; color: #7a2615; }
.pill-amber { background: #fdf2dc; color: #6b4d10; }
.pill-line { background: white; border: 1px solid var(--line); color: var(--muted); }
.case-body dl { margin: 0; }
.case-body dt { font-weight: 700; font-size: 12px; letter-spacing: .04em; color: var(--muted); margin-top: 12px; text-transform: uppercase; }
.case-body dd { margin: 4px 0 0; color: var(--ink); font-size: 14px; }
.case-body ul { margin: 4px 0 0; padding-left: 20px; color: var(--ink); font-size: 14px; }
.case-body ul li { margin-bottom: 3px; }
.case-body .donot { color: #155745; }
.case-body a { font-size: 12px; word-break: break-all; }

footer { color: var(--muted); border-top: 1px solid var(--line); }
footer p { font-size: 13px; color: var(--muted); }

@media (max-width: 900px) {
  header, .summary, .case-card { grid-template-columns: 1fr; }
  .stats { grid-template-columns: repeat(2, 1fr); }
  .case-media img { min-height: 240px; }
}
"""


# ---------- Public API ----------

def render_report(
    rows: Sequence[dict],
    aggregates: dict,
    job_name: str,
    standalone: bool,
    output_root: Path,
) -> str:
    overall = aggregates.get("overall") or []
    formulas = aggregates.get("formulas") or []
    references = aggregates.get("references") or []

    stat_counts = _stat_counts(rows)
    hero_rows = _pick_hero_rows(rows)

    document = "\n".join([
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{html_lib.escape(job_name)} · 内容方向结论</title>",
        f"<style>{CSS}</style></head><body>",
        _header(job_name, stat_counts, hero_rows, output_root, standalone),
        _summary(stat_counts),
        _formulas(formulas, overall),
        _references(references, output_root, standalone),
        _case_cards(rows, output_root, standalone),
        _footer(),
        "</body></html>",
    ])
    return document


def write_report(content: str, output_path: Path) -> Path:
    output_path.write_text(content, encoding="utf-8")
    return output_path


def dump_manifest(rows: Sequence[dict], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "row_count": len(rows),
        "ok": sum(1 for r in rows if r.get("collection_status") == "ok"),
        "rows": [
            {
                "note_id": r.get("note_id"),
                "url": r.get("url"),
                "kol": r.get("kol"),
                "category": r.get("category"),
                "subcategory": r.get("subcategory"),
                "pain_point": r.get("pain_point"),
                "cover": r.get("cover"),
                "collection_status": r.get("collection_status"),
                "diagnosis": r.get("diagnosis"),
                "features": r.get("features"),
                "action": r.get("action"),
                "pre_collect": r.get("pre_collect"),
                "image_paths": [str(p) for p in (r.get("image_paths") or [])],
                "contact_sheet_path": str(r.get("contact_sheet_path") or ""),
                "cover_path": str(r.get("cover_path") or ""),
            }
            for r in rows
        ],
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


# ---------- Stats ----------

def _stat_counts(rows: Sequence[dict]) -> dict[str, int]:
    counts = {"total": len(rows), "double": 0, "volume": 0, "fix_be": 0, "fix_fe": 0, "risk": 0, "insuf": 0}
    for r in rows:
        cls = _quadrant_class((r.get("diagnosis") or {}).get("数据结论"))
        if cls == "q-double": counts["double"] += 1
        elif cls == "q-volume": counts["volume"] += 1
        elif cls == "q-fix-be": counts["fix_be"] += 1
        elif cls == "q-fix-fe": counts["fix_fe"] += 1
        elif cls == "q-risk": counts["risk"] += 1
        else: counts["insuf"] += 1
    return counts


def _pick_hero_rows(rows: Sequence[dict]) -> list[dict]:
    """Two heroes: best backend UV%, and best CTR — for the header collage."""
    by_uv = sorted(
        rows,
        key=lambda r: max((r.get("jd_uv_t7") or 0), (r.get("tm_uv_t7") or 0)),
        reverse=True,
    )
    by_ctr = sorted(rows, key=lambda r: r.get("ctr") or 0, reverse=True)
    picks = []
    for row in (by_uv[0] if by_uv else None, by_ctr[0] if by_ctr else None):
        if row and row not in picks:
            picks.append(row)
    return picks[:2]


# ---------- HEADER ----------

def _header(job_name: str, counts: dict, hero_rows: list[dict], root: Path, standalone: bool) -> str:
    hero_imgs = "\n".join(_hero_img(r, root, standalone) for r in hero_rows)
    if not hero_imgs:
        hero_imgs = '<figure><div class="placeholder">封面待 agent-reach 拉取</div></figure>'
    return f"""
<header>
  <div>
    <h1>小红书图文：<strong>结论先行，再讲做法</strong></h1>
    <p>{html_lib.escape(job_name)} · 基于 Excel 后端数据 + agent-reach 拉取的笔记图文。前端 CTR 不代表内容成立，后端 UV% 才是。</p>
    <div class="stats">
      <div class="stat"><b>{counts['total']}</b><span>本轮笔记</span></div>
      <div class="stat"><b style="color: var(--green);">{counts['double']}</b><span>双优 Top</span></div>
      <div class="stat"><b style="color: var(--blue);">{counts['volume']}</b><span>跑量调优</span></div>
      <div class="stat"><b style="color: var(--coral);">{counts['fix_be']}</b><span>点击陷阱 / 后端待修</span></div>
      <div class="stat"><b style="color: var(--amber);">{counts['fix_fe']}</b><span>精准潜力 / 前端待修</span></div>
    </div>
  </div>
  <div class="hero-grid">
    {hero_imgs}
  </div>
</header>
"""


def _hero_img(row: dict, root: Path, standalone: bool) -> str:
    src = _image_src(row.get("cover_path") or row.get("contact_sheet_path"), root, standalone)
    if not src:
        kol = html_lib.escape(str(row.get("kol") or "—"))
        return f'<figure><div class="placeholder">{kol}<br>封面待 agent-reach 拉取</div></figure>'
    caption = html_lib.escape(str(row.get("kol") or "—"))
    diag = (row.get("diagnosis") or {}).get("数据结论") or "—"
    return (
        f'<figure><img src="{html_lib.escape(src)}" alt="{caption}">'
        f'<figcaption>{caption} · {html_lib.escape(diag)}</figcaption></figure>'
    )


# ---------- SUMMARY ----------

def _summary(counts: dict) -> str:
    findings = [
        ("fg-green", "找双优,锁公式",
         f"本轮 {counts['double']} 篇双优 Top。优先拆出封面 / 标题 / 前3行 / FTE 位置 / 证据组合,锁定本周可复用公式。"),
        ("fg-blue", "跑量调优,不动结构",
         f"{counts['volume']} 篇已经跑量但成本未压实。压价测试,保留封面 / 标题不动,中段补实拍证据辅助 CPUV 下行。"),
        ("", "点击陷阱,修后端",
         f"{counts['fix_be']} 篇前端便宜带量但后端进店没跟上。把 FTE 提到中段、补前后对比 / 实拍 / 数据证据,不动封面 / 标题。"),
        ("fg-amber", "精准潜力,修前端",
         f"{counts['fix_fe']} 篇后端能转但前端贵。封面压字改具体痛点,标题钩子换用户身份 / 场景切入,不动正文结构。"),
    ]
    items = "\n".join(
        f'<article class="finding {cls}"><h3>{html_lib.escape(title)}</h3><p>{html_lib.escape(body)}</p></article>'
        for cls, title, body in findings
    )
    return f"""
<section class="summary">
  <article class="main-takeaway">
    <h2>核心判断:前端低成本只证明能买到点击,后端 UV% 才证明内容任务成立。</h2>
    <p>JD / TM 分平台打分,不合并。双优 Top 锁公式;跑量调优只压价不大改;点击陷阱修后端;精准潜力修前端;低效高危到位即止损。</p>
  </article>
  <div>
    {items}
  </div>
</section>
"""


# ---------- FORMULAS ----------

def _formulas(formulas: Sequence[dict], overall: Sequence[dict]) -> str:
    if not formulas:
        return ""
    type_signal_by_cat = {row.get("内容分类"): row.get("类型判断", "—") for row in overall}
    cards = "\n".join(_formula_card(f, type_signal_by_cat) for f in formulas)
    return f"""
<section>
  <h2>类型公式 · Work / No work / Next action</h2>
  <p>每个内容分类一张卡。绿色块 = 该分类可复用公式;橙色块 = 应规避的反例。</p>
  <div class="formula-grid">
    {cards}
  </div>
</section>
"""


def _formula_card(f: dict, signals: dict) -> str:
    cat = f.get("内容分类") or "—"
    signal = signals.get(cat, "—")
    work = f.get("Work: 可复用公式") or "—"
    nowork = f.get("No work: 应规避公式") or "—"
    action = f.get("Next action") or "—"
    n_total = f.get("样本数") or 0
    n_double = f.get("双优样本") or 0
    n_risk = f.get("问题样本") or 0
    return f"""
<article class="formula">
  <span class="tag">{html_lib.escape(signal)}</span>
  <h3>{html_lib.escape(cat)}</h3>
  <p class="sub">本轮 {n_total} 篇 · 双优 {n_double} · 问题 {n_risk}</p>
  <div class="block work">
    <b>WORK · 可复用</b>
    <p>{html_lib.escape(work).replace(chr(10), '<br>')}</p>
  </div>
  <div class="block nowork">
    <b>NO WORK · 应规避</b>
    <p>{html_lib.escape(nowork).replace(chr(10), '<br>')}</p>
  </div>
  <div class="block">
    <b>NEXT ACTION</b>
    <p>{html_lib.escape(action)}</p>
  </div>
</article>
"""


# ---------- REFERENCES ----------

def _references(refs: Sequence[dict], root: Path, standalone: bool) -> str:
    if not refs:
        return ""
    cards = "\n".join(_ref_card(r, root, standalone) for r in refs)
    return f"""
<section>
  <h2>本轮参考样本</h2>
  <p>双优 Top + 潜力参考 + 跑量调优锚点,新建素材或改稿时先看这几个。</p>
  <div class="ref-grid">
    {cards}
  </div>
</section>
"""


def _ref_card(r: dict, root: Path, standalone: bool) -> str:
    cover_src = _image_src(r.get("cover_path") or r.get("contact_sheet_path"), root, standalone)
    media = (
        f'<img src="{html_lib.escape(cover_src)}" alt="cover">' if cover_src
        else '<div class="placeholder">封面待 agent-reach 拉取</div>'
    )
    top = r.get("Top样本判断") or "—"
    pill_cls = "pill" if top == "双优Top" else ("pill amber" if top == "潜力参考" else "pill blue")
    return f"""
<article class="ref-card">
  <div class="media">{media}</div>
  <div class="body">
    <div class="kol">{html_lib.escape(str(r.get("KOL") or "—"))} · {html_lib.escape(str(r.get("内容分类") or "—"))} / {html_lib.escape(str(r.get("内容细分") or "—"))}</div>
    <h3><span class="{pill_cls}">{html_lib.escape(top)}</span> {html_lib.escape(str(r.get("标题") or "—"))}</h3>
    <div class="scope">{html_lib.escape(str(r.get("适用边界") or "—"))}</div>
    <div class="scope" style="margin-top:6px;"><a href="{html_lib.escape(str(r.get("URL") or ""))}" target="_blank">打开原笔记</a></div>
  </div>
</article>
"""


# ---------- CASE CARDS ----------

def _case_cards(rows: Sequence[dict], root: Path, standalone: bool) -> str:
    if not rows:
        return ""
    # sort: 双优 first, then 跑量, then 后端待修, then 前端待修, then 低效, then 样本不足
    order_key = {"q-double": 0, "q-volume": 1, "q-fix-be": 2, "q-fix-fe": 3, "q-risk": 4, "q-insuf": 5}
    sorted_rows = sorted(rows, key=lambda r: order_key.get(_quadrant_class((r.get("diagnosis") or {}).get("数据结论")), 9))
    cards = "\n".join(_case_card(r, root, standalone) for r in sorted_rows)
    return f"""
<section>
  <h2>逐篇结论卡片</h2>
  <p>按 数据结论 排序: 双优 → 跑量 → 后端待修 → 前端待修 → 高危。每篇只放结论与行动,不放原始数据。</p>
  <div class="case-grid">
    {cards}
  </div>
</section>
"""


def _case_card(r: dict, root: Path, standalone: bool) -> str:
    diag = r.get("diagnosis") or {}
    feat = r.get("features") or {}
    action = r.get("action") or {}
    pre = r.get("pre_collect") or {}

    cls = _quadrant_class(diag.get("数据结论"))
    cover_src = _image_src(r.get("cover_path") or r.get("contact_sheet_path"), root, standalone)
    media = (
        f'<img src="{html_lib.escape(cover_src)}" alt="cover">' if cover_src
        else f'<div class="placeholder">封面待 agent-reach 拉取<br>{html_lib.escape(str(r.get("kol") or "—"))}</div>'
    )

    actions = _split_list(action.get("Next action") or "")
    donot = _split_list(action.get("不要改什么") or "")

    pills = [
        ("pill " + _pill_for(cls), diag.get("数据结论") or "—"),
        ("pill pill-line", diag.get("Top样本判断") or "—"),
        ("pill pill-line", pre.get("采集优先级") or "—"),
        ("pill pill-line", pre.get("跑量判断") or "—"),
    ]
    pill_row = "".join(f'<span class="{c}">{html_lib.escape(text)}</span>' for c, text in pills if text and text != "—" or c == "pill " + _pill_for(cls))

    next_action_html = (
        f'<ul>{"".join(f"<li>{html_lib.escape(a)}</li>" for a in actions)}</ul>'
        if actions else "<dd>—</dd>"
    )
    donot_html = (
        f'<ul class="donot">{"".join(f"<li>{html_lib.escape(d)}</li>" for d in donot)}</ul>'
        if donot else "<dd>—</dd>"
    )

    return f"""
<article class="case-card {cls}">
  <div class="case-media">{media}</div>
  <div class="case-body">
    <div class="meta">{html_lib.escape(str(r.get("category") or "—"))} / {html_lib.escape(str(r.get("subcategory") or "—"))} · 痛点 {html_lib.escape(str(r.get("pain_point") or "—"))} · 封面 {html_lib.escape(str(r.get("cover") or "—"))} · {html_lib.escape(str(r.get("kol") or "—"))}</div>
    <h3>{html_lib.escape(feat.get("标题") or "(未采集)")}</h3>
    <div class="pill-row">{pill_row}</div>
    <dl>
      <dt>诊断描述</dt>
      <dd>{html_lib.escape(diag.get("诊断描述") or "—")}</dd>
      <dt>内容可见问题</dt>
      <dd>{html_lib.escape(action.get("内容可见问题") or "—")}</dd>
      <dt>数据能否归因到内容</dt>
      <dd>{html_lib.escape(action.get("数据能否归因到内容") or "—")}</dd>
      <dt>Next action</dt>
      {next_action_html}
      <dt>不要改什么</dt>
      {donot_html}
      <dt>参考样本</dt>
      <dd>{html_lib.escape(action.get("参考样本提示") or "—")} · {html_lib.escape(pre.get("参考样本关系") or "—")}</dd>
    </dl>
    <p style="margin-top:14px;"><a href="{html_lib.escape(str(r.get("url") or ""))}" target="_blank">打开原笔记</a></p>
  </div>
</article>
"""


# ---------- FOOTER ----------

def _footer() -> str:
    return """
<footer>
  <p>单文件版会把封面图嵌入为 data URI;原始数据 / 内容特征 / Manifest 全在配套的 Excel 工作簿,本 HTML 只承载结论。</p>
  <p>"封面待 agent-reach 拉取" 表示这条笔记的 cover 还没通过 mcporter call xiaohongshu.get_feed_detail 拿到;接通 MCP 后跑 `covers` 子命令即可补齐。</p>
</footer>
"""


# ---------- Helpers ----------

_SPLIT_RE = re.compile(r"\s*;\s*|\s*；\s*")


def _split_list(text: str) -> list[str]:
    return [t.strip() for t in _SPLIT_RE.split(text or "") if t.strip() and t.strip() != "—"]


def _quadrant_class(conclusion: str | None) -> str:
    if not conclusion:
        return "q-insuf"
    if "双优" in conclusion:
        return "q-double"
    if "前端低成本/后端待修" in conclusion:
        return "q-fix-be"
    if "后端成本优/前端待修" in conclusion:
        return "q-fix-fe"
    if "跑量" in conclusion:
        return "q-volume"
    if "低效" in conclusion:
        return "q-risk"
    return "q-insuf"


def _pill_for(cls: str) -> str:
    return {
        "q-double": "pill-green",
        "q-volume": "pill-blue",
        "q-fix-be": "pill-coral",
        "q-fix-fe": "pill-amber",
        "q-risk": "pill-coral",
    }.get(cls, "pill-line")


def _image_src(path, root: Path, standalone: bool) -> str:
    if path is None or path == "":
        return ""
    p = Path(str(path))
    if not p.exists():
        return ""
    if standalone:
        mime, _ = mimetypes.guess_type(p.name)
        mime = mime or "image/jpeg"
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}"
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)
