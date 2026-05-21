"""FTE-style category-aggregate HTML generator.

Renders the same shape as the FTE 周报 `category_summary.html`:

  HEADER              hero (top 2 covers) + 5 totals + nav
  核心判断             main-takeaway + reading rules (re-uses analytical signals from overall)
  Overview 表          condensed per-category metrics table
  各内容方向详细总结    per-category cards, each containing
                       ├─ KPI chips + verdict
                       ├─ 痛点场景表现 grid
                       ├─ 封面影响因素 chips
                       ├─ 参考样本 (with embedded thumbnails)
                       └─ EMBEDDED Work / No work / Next action dark block
  本轮参考样本         standalone grid (data-URI covers)
  FOOTER               caveats

This is a *separate* output from `html_output.render_report`, which produces
the per-post case-card view. The two views are complementary:
  - This view (category-aggregate)  = 怎么做 + 数据规模 + 凭证
  - `html_output` view (per-post)   = 每篇逐条诊断 + Next action
"""

from __future__ import annotations

import base64
import html as html_lib
import io
import re
from pathlib import Path
from typing import Sequence

try:
    from PIL import Image as PILImage  # type: ignore
except ImportError:  # pragma: no cover
    PILImage = None  # type: ignore

# ── Tunables ──────────────────────────────────────────────────────

MAX_THUMBS_PER_REF = 4
HERO_MAX_W = 900
THUMB_MAX_W = 360
_ANCHOR_RE = re.compile(r"[^\w一-鿿-]+")
_NOTE_ID_RE = re.compile(r"/explore/([a-zA-Z0-9]+)")


# ── Helpers ───────────────────────────────────────────────────────

def esc(v) -> str:
    return html_lib.escape("" if v is None else str(v).strip())


def pct(v, digits: int = 1) -> str:
    if v is None or v == "" or v == "—":
        return "—"
    try:
        return f"{float(v) * 100:.{digits}f}%"
    except (TypeError, ValueError):
        return str(v)


def num(v, digits: int = 1) -> str:
    if v is None or v == "" or v == "—":
        return "—"
    try:
        return f"{float(v):,.{digits}f}"
    except (TypeError, ValueError):
        return str(v)


def anchor_id(*parts: str) -> str:
    raw = "-".join(p for p in (esc(x) for x in parts) if p)
    return _ANCHOR_RE.sub("-", raw).strip("-") or "x"


def note_id_of(url: str) -> str:
    m = _NOTE_ID_RE.search(url or "")
    return m.group(1) if m else ""


# ── Cover lookup + data URI ───────────────────────────────────────

def covers_for_note(note_id: str, images_root: Path) -> list[Path]:
    """Match what PlaywrightSafeCollector writes:
        images_root/<note_id>/cover_NN.{png,jpg}
        images_root/<note_id>/cover_video.{jpg,png}
    """
    if not note_id:
        return []
    d = images_root / note_id
    if not d.is_dir():
        return []
    paths: list[Path] = []
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        paths.extend(d.glob(f"cover_*{ext}"))

    def sort_key(p: Path) -> tuple[int, str]:
        m = re.search(r"cover_(\d+)", p.name)
        return (0, m.group(1)) if m else (1, p.name)
    return sorted(paths, key=sort_key)


def data_uri(path: Path, max_w: int = THUMB_MAX_W) -> str:
    if not path or not path.exists() or PILImage is None:
        return ""
    try:
        with PILImage.open(path) as img:
            img.load()
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGB")
            if img.width > max_w:
                ratio = max_w / img.width
                img = img.resize((max_w, int(img.height * ratio)), PILImage.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=78, optimize=True)
            return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
    except Exception:
        try:
            return f"data:image/jpeg;base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"
        except Exception:
            return ""


def cover_strip_html(url: str, images_root: Path, limit: int = MAX_THUMBS_PER_REF) -> str:
    covers = covers_for_note(note_id_of(url), images_root)[:limit]
    if not covers:
        return ""
    imgs = "".join(f'<img src="{data_uri(p, THUMB_MAX_W)}" alt="">' for p in covers if data_uri(p, THUMB_MAX_W))
    return f'<div class="ref-thumbs">{imgs}</div>' if imgs else ""


def hero_cover_html(url: str, images_root: Path) -> str:
    covers = covers_for_note(note_id_of(url), images_root)
    if not covers:
        return ""
    uri = data_uri(covers[0], HERO_MAX_W)
    return f'<img src="{uri}" alt="">' if uri else ""


# ── CSS ───────────────────────────────────────────────────────────

CSS = """
:root {
  --ink:#202521; --muted:#66716b; --paper:#f7f8f4; --line:#dce2da;
  --green:#1f6b56; --coral:#d95841; --amber:#e5a72f; --blue:#2d6cdf; --dark:#202521;
  --soft-green:#e6f4ee; --soft-blue:#e3edff; --soft-coral:#fde6df; --soft-amber:#fdf2dc;
}
* { box-sizing: border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
  font-family: Inter,"PingFang SC","Microsoft YaHei",Arial,sans-serif; line-height:1.55; }
a { color:var(--green); text-decoration:none; }
img { display:block; max-width:100%; }

header {
  min-height:60vh; display:grid; grid-template-columns:1.1fr .9fr;
  gap:36px; align-items:center; padding:48px clamp(18px,5vw,72px);
  border-bottom:1px solid var(--line);
}
.eyebrow { margin:0 0 8px; color:var(--coral); font-weight:700; font-size:13px; letter-spacing:.05em; }
h1 { margin:0; font-size:clamp(34px,5vw,64px); line-height:1.02; max-width:900px; }
h1 strong { color:var(--green); }
.lead { max-width:900px; color:var(--muted); margin:12px 0 0; font-size:16px; }
.stats { display:grid; grid-template-columns:repeat(5,1fr); gap:12px; margin-top:30px; max-width:760px; }
.stat { background:white; border:1px solid var(--line); border-radius:10px; padding:14px 16px; }
.stat b { display:block; font-size:30px; line-height:1.05; }
.stat span { color:var(--muted); font-size:12px; }
.hero-covers { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
.hero-covers .placeholder {
  height:260px; border-radius:10px;
  background: repeating-linear-gradient(45deg,#eef2ec,#eef2ec 8px,#e0e6dd 8px,#e0e6dd 16px);
  display:grid; place-items:center; color:var(--muted); font-size:13px; text-align:center;
  box-shadow:0 16px 40px rgba(32,37,33,.15);
}
.hero-cover-card {
  border-radius:10px; overflow:hidden; background:#111;
  box-shadow:0 16px 40px rgba(32,37,33,.15); position:relative;
}
.hero-cover-card img { display:block; width:100%; height:320px; object-fit:cover; }
.hero-cover-label {
  position:absolute; left:0; right:0; bottom:0;
  padding:10px 14px; font-size:13px; color:#fff;
  background:linear-gradient(to top, rgba(0,0,0,.75), rgba(0,0,0,0));
}
.hero-cover-label small { color:rgba(255,255,255,.7); }
nav.toc { display:flex; flex-wrap:wrap; gap:8px; margin-top:18px; }
nav.toc a {
  padding:6px 14px; border:1px solid var(--line); border-radius:999px;
  background:#fff; color:#333; font-size:13px;
}
nav.toc a:hover { background:var(--soft-green); text-decoration:none; border-color:var(--green); }

main { padding: 24px clamp(18px,5vw,72px) 48px; }

.sec-title { margin:32px 0 6px; }
.sec-title h2 { margin:0; font-size:clamp(26px,3.5vw,42px); line-height:1.05; }
.sec-title p { margin:8px 0 0; color:var(--muted); font-size:15px; max-width:760px; }

.overview-table {
  width:100%; border-collapse:collapse; background:white;
  border:1px solid var(--line); border-radius:10px; overflow:hidden; margin-top:14px;
}
.overview-table th, .overview-table td {
  padding:10px 14px; text-align:left; border-bottom:1px solid var(--line);
  font-size:14px; vertical-align:top;
}
.overview-table th { background:#f0f2f4; font-weight:700; color:#333; }
.overview-table tr:last-child td { border-bottom:none; }
.tag { display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; font-weight:600; }
.tag-green { background:var(--soft-green); color:#155745; }
.tag-blue { background:var(--soft-blue); color:#173a7c; }
.tag-coral { background:var(--soft-coral); color:#7a2615; }
.tag-amber { background:var(--soft-amber); color:#6b4d10; }
.tag-line { background:#f0f2f4; color:var(--muted); }

.cat-card {
  background:white; border:1px solid var(--line); border-radius:12px;
  margin-top:18px; overflow:hidden;
}
.cat-head {
  display:grid; grid-template-columns:1fr minmax(280px,360px); gap:18px;
  padding:20px 22px 16px; border-bottom:1px solid var(--line); align-items:start;
}
.cat-head h3 { margin:0; font-size:22px; line-height:1.2; }
.cat-head .sub { color:var(--muted); font-size:14px; margin-top:4px; }
.cat-kpi { display:flex; flex-wrap:wrap; gap:8px; margin-top:8px; }
.cat-kpi .kpi { padding:4px 10px; border-radius:6px; background:#f5f6f3; font-size:13px; }
.cat-kpi .kpi b { color:var(--coral); }
.cat-verdict {
  background:var(--soft-green); border-left:4px solid var(--green);
  padding:12px 16px; border-radius:8px; font-size:14px; line-height:1.55;
}
.cat-verdict p { margin:6px 0 0; }

.cat-painpoints, .cat-cover, .cat-ref { padding:14px 22px; border-top:1px solid var(--line); }
.cat-painpoints { background:#fafbfa; }
.cat-cover { background:#fff; }
.cat-ref { background:#fafbfa; }
.cat-painpoints h4, .cat-cover h4, .cat-ref h4 { margin:0 0 8px; font-size:14px; }

.pp-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:8px; }
.pp-item { padding:10px 12px; background:white; border:1px solid var(--line); border-radius:8px; font-size:13px; }
.pp-label { font-weight:600; }
.pp-metrics { color:var(--muted); font-size:12px; margin-top:2px; }

.cover-chips { display:flex; flex-wrap:wrap; gap:6px; }
.cover-chip { padding:6px 12px; background:#f5f6f3; border-radius:6px; font-size:13px; }
.cover-chip b { color:var(--ink); }

.ref-row { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
.ref-block {
  padding:10px 14px; background:#fff; border:1px solid var(--line);
  border-radius:8px; font-size:13px; line-height:1.55;
}
.ref-block.top { border-left:4px solid var(--green); }
.ref-block.weak { border-left:4px solid var(--coral); }
.ref-block h5 { margin:0 0 4px; font-size:13px; }
.ref-block .metrics { color:var(--blue); font-weight:600; font-size:12px; margin-top:4px; }
.ref-thumbs {
  display:grid; grid-template-columns:repeat(4,1fr); gap:4px; margin:8px 0 6px;
}
.ref-thumbs img {
  width:100%; aspect-ratio:3/4; object-fit:cover; border-radius:6px; background:#f0f2f4;
}

/* 嵌入式 Work/No work/Next action 深色块 */
.cat-formula-embed { background:var(--dark); color:white; border-top:1px solid rgba(255,255,255,.06); }
.cat-formula-embed .cfe-head {
  padding:16px 22px 6px;
  display:flex; align-items:baseline; gap:12px; flex-wrap:wrap;
}
.cat-formula-embed .cfe-head h4 { margin:0; font-size:15px; color:white; letter-spacing:.02em; }
.cat-formula-embed .cfe-head .cfe-sub { color:rgba(255,255,255,.5); font-size:12px; }
.cat-formula-embed .cfe-box {
  display:grid; grid-template-columns:1fr 1fr; gap:10px; padding:8px 22px 14px;
}
.cat-formula-embed .cfe-item {
  background:rgba(255,255,255,.04); border-radius:10px; padding:12px 16px; min-height:120px;
}
.cat-formula-embed .cfe-item h5 { margin:0 0 6px; font-size:12px; letter-spacing:.05em; }
.cat-formula-embed .cfe-item p { margin:0; color:rgba(255,255,255,.85); font-size:13px; line-height:1.55; }
.cat-formula-embed .work-label { color:#6ee7b7; }
.cat-formula-embed .nowork-label { color:#fca5a5; }
.cat-formula-embed .grey-label { color:rgba(255,255,255,.45); }
.cat-formula-embed .cfe-action {
  padding:12px 22px 18px; border-top:1px solid rgba(255,255,255,.08);
}
.cat-formula-embed .cfe-action h5 {
  margin:0 0 4px; font-size:11px; letter-spacing:.08em; color:rgba(255,255,255,.45);
}
.cat-formula-embed .cfe-action p { margin:0; color:rgba(255,255,255,.85); font-size:14px; line-height:1.55; }

.ref-card-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(340px,1fr)); gap:18px; margin-top:14px; }
.ref-card { background:white; border:1px solid var(--line); border-radius:12px; overflow:hidden; display:flex; flex-direction:column; }
.ref-card .media { background:#111; min-height:200px; }
.ref-card .media img { width:100%; height:100%; object-fit:cover; }
.ref-card .media .placeholder {
  height:200px;
  background: repeating-linear-gradient(45deg,#eef2ec,#eef2ec 8px,#e0e6dd 8px,#e0e6dd 16px);
  display:grid; place-items:center; color:var(--muted); font-size:13px;
}
.ref-card .body { padding:18px 20px; }
.ref-card .rc-top { display:flex; justify-content:space-between; align-items:center; gap:8px; }
.ref-card .rc-kol { color:var(--muted); font-size:13px; }
.ref-card h4 { margin:6px 0 8px; font-size:15px; line-height:1.35; }
.ref-card .rc-meta { font-size:13px; color:var(--muted); line-height:1.5; }
.ref-card .rc-evidence { margin-top:6px; font-size:12px; color:var(--blue); }

footer {
  padding:24px clamp(18px,5vw,72px) 40px;
  color:var(--muted); font-size:13px; line-height:1.6; border-top:1px solid var(--line);
}
footer p { margin:4px 0; }

@media (max-width: 900px) {
  header { grid-template-columns:1fr; min-height:auto; }
  .cat-head, .ref-row, .cat-formula-embed .cfe-box { grid-template-columns:1fr; }
  .stats { grid-template-columns:repeat(2,1fr); }
  .hero-covers { grid-template-columns:1fr; }
  .ref-card-grid { grid-template-columns:1fr; }
}
"""


# ── Section builders ──────────────────────────────────────────────

def build_header(
    overall: Sequence[dict],
    references: Sequence[dict],
    job_name: str,
    images_root: Path,
) -> str:
    total_posts = sum(int(r.get("#post") or 0) for r in overall)
    total_double = sum(int(r.get("双优/潜力") or 0) for r in overall)
    total_problem = sum(int(r.get("问题样本") or 0) for r in overall)
    total_categories = len({r.get("内容分类") for r in overall if r.get("内容分类")})

    # Hero: pick first 2 Top references with URL
    hero_picks: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for r in references:
        top = esc(r.get("Top样本判断"))
        kol = esc(r.get("KOL"))
        url = esc(r.get("URL"))
        if "双优Top" in top and kol not in seen:
            hero_picks.append((kol, top, url))
            seen.add(kol)
        if len(hero_picks) >= 2:
            break
    if len(hero_picks) < 2:
        for r in references:
            kol = esc(r.get("KOL"))
            if kol and kol not in seen:
                hero_picks.append((kol, esc(r.get("Top样本判断")), esc(r.get("URL"))))
                seen.add(kol)
            if len(hero_picks) >= 2:
                break

    def _hero_card(kol: str, top: str, url: str) -> str:
        h = hero_cover_html(url, images_root)
        if h:
            return (
                f'<div class="hero-cover-card">{h}'
                f'<div class="hero-cover-label">{kol} · <small>{top}</small></div></div>'
            )
        return f'<div class="placeholder">{kol}<br><small>{top}</small><br>封面未抓取</div>'

    hero_html = "\n".join(_hero_card(k, t, u) for k, t, u in hero_picks) or \
        '<div class="placeholder">封面未抓取</div>'

    cats: list[str] = []
    for r in overall:
        c = esc(r.get("内容分类"))
        if c and c not in cats:
            cats.append(c)
    # 找每个 cat 的第一个 anchor
    first_anchor: dict[str, str] = {}
    for r in overall:
        c = esc(r.get("内容分类"))
        s = esc(r.get("内容细分"))
        if c and c not in first_anchor:
            first_anchor[c] = anchor_id(c, s)
    nav_links = "\n".join(
        f'<a href="#cat-{first_anchor.get(c, anchor_id(c))}">{c}</a>' for c in cats
    )

    return f"""
<header>
  <div>
    <p class="eyebrow">{esc(job_name)} · 内容方向总结</p>
    <h1>先看<strong>内容分类</strong>,<br>再看每类最值得学的做法</h1>
    <p class="lead">按内容分类聚合展示,不逐篇铺排。每个分类给出:数据规模、前端/后端表现、痛点/封面影响因素、参考样本、嵌入式 Work/No-work/Next action 公式。全量逐篇诊断留在 Excel + 逐篇结论卡。</p>
    <div class="stats">
      <div class="stat"><b>{total_posts}</b><span>总笔记数</span></div>
      <div class="stat"><b style="color:var(--green);">{total_double}</b><span>双优/潜力</span></div>
      <div class="stat"><b style="color:var(--coral);">{total_problem}</b><span>问题样本</span></div>
      <div class="stat"><b>{total_categories}</b><span>内容方向</span></div>
      <div class="stat"><b>{len(references)}</b><span>参考样本</span></div>
    </div>
    <nav class="toc">{nav_links}</nav>
  </div>
  <div class="hero-covers">{hero_html}</div>
</header>
"""


def build_overview_table(overall: Sequence[dict]) -> str:
    if not overall:
        return ""
    rows_html = []
    for r in overall:
        judgment = esc(r.get("类型判断"))
        if "Top" in judgment:
            tag_cls = "tag-green"
        elif "无Top" in judgment:
            tag_cls = "tag-coral"
        else:
            tag_cls = "tag-line"
        rows_html.append(f"""
<tr>
  <td>{esc(r.get("内容分类"))} / {esc(r.get("内容细分"))}</td>
  <td>{esc(r.get("#post"))}</td>
  <td>{pct(r.get("CTR"))}</td>
  <td>{num(r.get("加权CPC"))}</td>
  <td>{num(r.get("JD CPUV T7"))}</td>
  <td>{pct(r.get("JD UV% T7"))}</td>
  <td>{num(r.get("TM CPUV T7"))}</td>
  <td>{pct(r.get("TM UV% T7"))}</td>
  <td>{esc(r.get("双优/潜力"))} / {esc(r.get("临界/待看"))} / {esc(r.get("问题样本"))}</td>
  <td><span class="tag {tag_cls}">{judgment}</span></td>
</tr>""")
    return f"""
<section>
  <div class="sec-title">
    <h2>Overview · 各分类一行数据</h2>
    <p>按 内容分类 / 内容细分 排;最后一列是该类的 Top 信号判断。</p>
  </div>
  <table class="overview-table">
    <thead><tr>
      <th>分类</th><th>#post</th><th>CTR</th><th>CPC</th>
      <th>JD CPUV T7</th><th>JD UV% T7</th><th>TM CPUV T7</th><th>TM UV% T7</th>
      <th>双优/临界/问题</th><th>类型判断</th>
    </tr></thead>
    <tbody>{"".join(rows_html)}</tbody>
  </table>
</section>
"""


def build_category_cards(
    overall: Sequence[dict],
    pain_cover: Sequence[dict],
    references: Sequence[dict],
    formulas: Sequence[dict],
    images_root: Path,
) -> str:
    if not overall:
        return ""
    formula_by_cat = {f.get("内容分类"): f for f in formulas}
    cards = "\n".join(
        _category_card(r, pain_cover, references, formula_by_cat, images_root) for r in overall
    )
    return f"""
<section>
  <div class="sec-title">
    <h2>各内容方向详细总结</h2>
    <p>每个内容方向一张卡片,数据 + 痛点/封面 + 参考样本 + Work/No-work/Next action 嵌入式公式。</p>
  </div>
  {cards}
</section>
"""


def _category_card(
    cr: dict,
    pain_cover: Sequence[dict],
    references: Sequence[dict],
    formula_by_cat: dict,
    images_root: Path,
) -> str:
    cat = esc(cr.get("内容分类"))
    subcat = esc(cr.get("内容细分"))
    judgment = esc(cr.get("类型判断"))
    conclusion = esc(cr.get("内容类型结论"))
    anchor = anchor_id(cat, subcat)

    if "Top" in judgment and "无Top" not in judgment:
        tag_cls = "tag-green"
    elif "无Top" in judgment:
        tag_cls = "tag-coral"
    else:
        tag_cls = "tag-line"

    # 痛点场景
    pp_items = [r for r in pain_cover if r.get("维度") == "痛点场景"
                and esc(r.get("内容分类")) == cat]
    pp_html = ""
    if pp_items:
        pp_cards = []
        for pp in pp_items:
            pp_cards.append(f"""
<div class="pp-item">
  <div class="pp-label">{esc(pp.get("痛点场景")) or '(未标注)'}</div>
  <div class="pp-metrics">CTR {pct(pp.get("CTR"))} · CPC {num(pp.get("加权CPC"))} · CPUV {num(pp.get("后端CPUV T7"))} · UV {pct(pp.get("后端UV% T7"))}</div>
</div>""")
        pp_html = f"""
<div class="cat-painpoints">
  <h4>痛点场景表现</h4>
  <div class="pp-grid">{"".join(pp_cards)}</div>
</div>"""

    # 封面影响因素
    cover_items = [r for r in pain_cover if r.get("维度") == "封面"
                   and esc(r.get("内容分类")) == cat]
    cover_html = ""
    if cover_items:
        chips = []
        for cv in cover_items:
            cv_signal = esc(cv.get("组合判断") or "")
            chip_cls = "tag-green" if "Top" in cv_signal else "tag-line"
            chips.append(
                f'<div class="cover-chip"><b>{esc(cv.get("封面"))}</b> '
                f'CTR {pct(cv.get("CTR"))} CPC {num(cv.get("加权CPC"))} · '
                f'<span class="tag {chip_cls}">{cv_signal or "—"}</span></div>'
            )
        cover_html = f"""
<div class="cat-cover">
  <h4>封面影响因素</h4>
  <div class="cover-chips">{"".join(chips)}</div>
</div>"""

    # 参考样本
    refs = [r for r in references if esc(r.get("内容分类")) == cat]
    ref_html = ""
    if refs:
        ref_blocks = []
        for ri in refs[:4]:
            r_top = esc(ri.get("Top样本判断"))
            is_top = "双优" in r_top
            block_cls = "top" if is_top else "weak"
            pill_cls = "tag-green" if is_top else "tag-amber"
            thumbs = cover_strip_html(esc(ri.get("URL")), images_root)
            ref_blocks.append(f"""
<div class="ref-block {block_cls}">
  <h5><span class="tag {pill_cls}">{r_top}</span> {esc(ri.get("KOL"))}</h5>
  {thumbs}
  <div>{esc(ri.get("标题"))}</div>
  <div class="metrics">{esc(ri.get("后端平台"))} CPUV {num(ri.get("后端CPUV T7"))} · UV {pct(ri.get("后端UV% T7"))} · CPC {num(ri.get("CPC"))}</div>
  <div>痛点 {esc(ri.get("痛点场景"))} · 封面 {esc(ri.get("封面"))}</div>
  {f'<a href="{esc(ri.get("URL"))}" target="_blank">打开原笔记</a>' if ri.get("URL") else ''}
</div>""")
        ref_html = f"""
<div class="cat-ref">
  <h4>参考样本</h4>
  <div class="ref-row">{"".join(ref_blocks)}</div>
</div>"""

    # 嵌入式 Work / No work / Next action
    formula = formula_by_cat.get(cr.get("内容分类")) or {}
    work = formula.get("Work: 可复用公式") or formula.get("Work：可复用公式") or "—"
    nowork = formula.get("No work: 应规避公式") or formula.get("No work：应规避公式") or "—"
    action = formula.get("Next action") or "—"
    is_insuf = "insufficient" in str(work).lower() or "grey" in str(work).lower() or work == "—"
    nowork_insuf = "insufficient" in str(nowork).lower() or "grey" in str(nowork).lower() or nowork == "—"
    formula_block = f"""
<div class="cat-formula-embed">
  <div class="cfe-head">
    <h4>Work / No work / Next action</h4>
    <span class="cfe-sub">该类型可复用公式 + 应规避反例 + 下一步动作</span>
  </div>
  <div class="cfe-box">
    <div class="cfe-item">
      <h5 class="{'grey-label' if is_insuf else 'work-label'}">{'样本不足,暂不提炼' if is_insuf else 'Work · 可复用'}</h5>
      <p>{esc(work)}</p>
    </div>
    <div class="cfe-item">
      <h5 class="{'grey-label' if nowork_insuf else 'nowork-label'}">{'样本不足,暂不提炼' if nowork_insuf else 'No work · 应规避'}</h5>
      <p>{esc(nowork)}</p>
    </div>
  </div>
  <div class="cfe-action">
    <h5>NEXT ACTION</h5>
    <p>{esc(action)}</p>
  </div>
</div>"""

    return f"""
<div class="cat-card" id="cat-{anchor}">
  <div class="cat-head">
    <div>
      <h3>{cat} / {subcat}</h3>
      <div class="sub">本轮 {esc(cr.get("#post"))} 篇 · 综合排序 {esc(cr.get("综合排序"))}</div>
      <div class="cat-kpi">
        <div class="kpi">CTR {pct(cr.get("CTR"))}</div>
        <div class="kpi">CPC {num(cr.get("加权CPC"))}</div>
        <div class="kpi">JD CPUV T7 {num(cr.get("JD CPUV T7"))}</div>
        <div class="kpi">JD UV% T7 {pct(cr.get("JD UV% T7"))}</div>
        <div class="kpi">TM CPUV T7 {num(cr.get("TM CPUV T7"))}</div>
        <div class="kpi">TM UV% T7 {pct(cr.get("TM UV% T7"))}</div>
        <div class="kpi">双优 <b>{esc(cr.get("双优/潜力"))}</b> / 临界 {esc(cr.get("临界/待看"))} / 问题 {esc(cr.get("问题样本"))}</div>
      </div>
    </div>
    <div class="cat-verdict">
      <span class="tag {tag_cls}">{judgment}</span>
      <p>{conclusion}</p>
    </div>
  </div>
  {pp_html}
  {cover_html}
  {ref_html}
  {formula_block}
</div>
"""


def build_reference_grid(references: Sequence[dict], images_root: Path) -> str:
    if not references:
        return ""
    cards = []
    for r in references:
        url = esc(r.get("URL"))
        hero = hero_cover_html(url, images_root)
        media = f'<div class="media">{hero}</div>' if hero \
            else '<div class="media"><div class="placeholder">封面未抓取</div></div>'
        top = esc(r.get("Top样本判断"))
        pill_cls = "tag-green" if "双优" in top else ("tag-amber" if "潜力" in top else "tag-blue")
        title_text = esc(r.get("标题")) or "(未采集)"
        front3 = esc(r.get("前3行") or "")
        if len(front3) > 120:
            front3 = front3[:120] + "..."
        cards.append(f"""
<div class="ref-card">
  {media}
  <div class="body">
    <div class="rc-top">
      <span class="rc-kol">{esc(r.get("内容分类"))} / {esc(r.get("内容细分"))} · 痛点 {esc(r.get("痛点场景"))} · 封面 {esc(r.get("封面"))}</span>
      <span class="tag {pill_cls}">{top}</span>
    </div>
    <h4>{title_text}</h4>
    <div class="rc-meta">
      <b>{esc(r.get("KOL"))}</b> · {esc(r.get("后端平台"))} CPUV {num(r.get("后端CPUV T7"))} · UV {pct(r.get("后端UV% T7"))} · CPC {num(r.get("CPC"))}
    </div>
    <div class="rc-meta" style="margin-top:4px;">前3行:{front3}</div>
    <div class="rc-evidence">证据特征:{esc(r.get("证据特征"))} · 适用边界:{esc(r.get("适用边界"))}</div>
    {f'<a href="{url}" target="_blank">打开原笔记</a>' if url else ''}
  </div>
</div>""")
    return f"""
<section>
  <div class="sec-title">
    <h2>本轮参考样本</h2>
    <p>双优 Top + 潜力参考 + 跑量调优锚点,新建素材或改稿时先看这几个。</p>
  </div>
  <div class="ref-card-grid">{"".join(cards)}</div>
</section>
"""


# ── Top-level entry ───────────────────────────────────────────────

def render_category_summary(
    aggregates: dict,
    job_name: str,
    images_root: Path,
) -> str:
    """Render the FTE-style category-aggregate HTML from in-memory aggregates."""
    overall = list(aggregates.get("overall") or [])
    pain_cover = list(aggregates.get("pain_cover") or [])
    references = list(aggregates.get("references") or [])
    formulas = list(aggregates.get("formulas") or [])

    return "\n".join([
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{esc(job_name)} · 内容方向总结</title>",
        f"<style>{CSS}</style></head><body>",
        build_header(overall, references, job_name, images_root),
        "<main>",
        build_overview_table(overall),
        build_category_cards(overall, pain_cover, references, formulas, images_root),
        build_reference_grid(references, images_root),
        "</main>",
        "<footer><p>由 xhs-image-note-content-analysis skill 自动生成。痛点 × 封面是边际表现,不是因果。</p></footer>",
        "</body></html>",
    ])
