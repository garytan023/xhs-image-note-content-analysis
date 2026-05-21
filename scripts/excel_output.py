"""Ten-sheet workbook writer matching the FTE 周报 deliverable shape.

Sheets:
1. 阅读导航&口径
2. Overall内容方向表现
3. 痛点场景&封面表现
4. ByPost数据诊断
5. ByPost内容特征
6. 类型内容做法总结
7. 逐篇NextAction
8. 本轮参考样本
9. 内容采集Manifest
10. 原始明细
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


HEADER_FILL = PatternFill("solid", fgColor="EEF2FF")
SECTION_FILL = PatternFill("solid", fgColor="DBEAFE")
HEADER_FONT = Font(bold=True)


def write_workbook(
    output_path: Path,
    rows: Sequence[dict],
    aggregates: dict,
) -> Path:
    wb = Workbook()
    _write_nav(wb)
    _write_overall(wb, aggregates["overall"])
    _write_pain_cover(wb, aggregates["pain_cover"])
    _write_by_post(wb, rows)
    _write_features(wb, rows)
    _write_formulas(wb, aggregates["formulas"])
    _write_next_actions(wb, rows)
    _write_references(wb, aggregates["references"])
    _write_manifest(wb, rows)
    _write_raw(wb, rows)

    # remove the default sheet openpyxl creates
    if "Sheet" in wb.sheetnames:
        wb.remove(wb["Sheet"])

    wb.save(output_path)
    return output_path


# ---------- Sheet 1: 阅读导航&口径 ----------

def _write_nav(wb: Workbook) -> None:
    ws = wb.create_sheet("阅读导航&口径")
    ws.append(["模块", "口径说明", "如何阅读"])
    rows = [
        ("Overall内容方向", "按 内容分类 + 内容细分 聚合", "看哪些方向跑得出来,哪些方向问题样本多"),
        ("痛点场景&封面", "按 内容分类 × 内容细分 × 痛点场景 × 封面 交叉", "找最稳的组合,锁定可复用配方"),
        ("ByPost数据诊断", "每篇前端/后端独立诊断 + 数据结论", "判定双优 / 跑量 / 待修 / 高危"),
        ("ByPost内容特征", "标题 / 前3行 / 结构顺序 / FTE位置 / CTA位置 / 证据特征", "对照数据结论,看内容做对/做错的细节"),
        ("类型内容做法总结", "每内容分类 Work / No work 公式", "下周作创作 brief 用"),
        ("逐篇NextAction", "是否改 / Next action / 不要改什么", "直接交给创作团队执行"),
        ("本轮参考样本", "自动挑出双优 Top", "新建素材时先看这些"),
        ("内容采集Manifest", "每篇采集状态 + 图片链接", "失败行可以回查"),
        ("原始明细", "未加工原始数据", "用于追溯和重跑"),
    ]
    for r in rows:
        ws.append(r)
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 2: Overall ----------

def _write_overall(wb: Workbook, data: Sequence[dict]) -> None:
    ws = wb.create_sheet("Overall内容方向表现")
    if not data:
        ws.append(["(无数据)"])
        return
    pct_keys = {"SPD%", "CTR", "JD UV% T7", "TM UV% T7"}
    headers = list(data[0].keys())
    ws.append(headers)
    for row in data:
        ws.append([
            _fmt_pct(row.get(h)) if h in pct_keys else _fmt(row.get(h))
            for h in headers
        ])
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 3: 痛点场景&封面 ----------

def _write_pain_cover(wb: Workbook, data: Sequence[dict]) -> None:
    ws = wb.create_sheet("痛点场景&封面表现")
    if not data:
        ws.append(["(无数据)"])
        return
    # Format SPD% / CTR / UV% as percent
    pct_keys = {"SPD%", "CTR", "后端UV% T7"}
    headers = list(data[0].keys())
    ws.append(headers)
    for row in data:
        ws.append([
            _fmt_pct(row.get(h)) if h in pct_keys else _fmt(row.get(h))
            for h in headers
        ])
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 4: ByPost 数据诊断 ----------

_BY_POST_HEADERS = (
    "内容分类", "内容细分", "痛点场景", "封面", "KOL", "上线日期", "投放天数", "跑量判断",
    "消费", "SPD%", "CTR", "CPC",
    "后端平台", "后端CPUV T7", "后端UV% T7",
    "前端诊断", "后端诊断", "内容效率象限", "Top样本判断", "数据结论",
    "参考样本关系", "采集优先级", "采集前Next step", "采集目的",
    "URL",
)


def _write_by_post(wb: Workbook, rows: Sequence[dict]) -> None:
    ws = wb.create_sheet("ByPost数据诊断")
    ws.append(list(_BY_POST_HEADERS))
    for r in rows:
        diag = r.get("diagnosis") or {}
        pre = r.get("pre_collect") or {}
        ws.append([
            r.get("category"), r.get("subcategory"), r.get("pain_point"), r.get("cover"),
            r.get("kol"), r.get("publish_date"),
            pre.get("投放天数"), pre.get("跑量判断"),
            _fmt(r.get("spend")), _fmt_pct(r.get("spend_pct")), _fmt_pct(r.get("ctr")), _fmt(r.get("cpc")),
            diag.get("平台"), _platform_value(r, "cpuv_t7"), _platform_value(r, "uv_t7", as_pct=True),
            diag.get("前端诊断"), diag.get("后端诊断"), _simple_quadrant(diag.get("数据结论")),
            diag.get("Top样本判断"),
            _conclusion_narrative(diag, pre),
            pre.get("参考样本关系"), pre.get("采集优先级"),
            pre.get("采集前Next step"), pre.get("采集目的"),
            r.get("url"),
        ])
    _style_header(ws)
    _autosize(ws)


def _conclusion_narrative(diag: dict, pre: dict) -> str:
    """Build the multi-line 数据结论 narrative the FTE workbook uses."""
    label = diag.get("数据结论") or "—"
    desc = diag.get("诊断描述") or ""
    pre_step = pre.get("采集前Next step") or ""
    if desc and pre_step and desc != pre_step:
        return f"{label} — {desc}\n{pre_step}"
    if desc:
        return f"{label} — {desc}"
    return label


def _simple_quadrant(conclusion: str | None) -> str:
    """Collapse the 7-state conclusion into the classic 4 quadrant for the dashboard column."""
    if not conclusion:
        return "—"
    if "双优" in conclusion:
        return "双优"
    if "前端低成本/后端待修" in conclusion or "后端待修" in conclusion:
        return "点击陷阱"
    if "后端成本优/前端待修" in conclusion or "前端待修" in conclusion:
        return "精准潜力"
    if "跑量" in conclusion:
        return "跑量调优"
    if "低效" in conclusion:
        return "低效高危"
    return "样本不足"


# ---------- Sheet 5: ByPost 内容特征 ----------

_FEATURE_HEADERS = (
    "内容分类", "内容细分", "痛点场景", "封面", "KOL",
    "Top样本判断", "内容采集状态", "标题", "前3行", "正文总行数", "内图数量",
    "正文结构顺序", "产品证明占比", "FTE位置", "CTA位置", "CTA行数/位置",
    "证据特征", "URL",
)


def _write_features(wb: Workbook, rows: Sequence[dict]) -> None:
    ws = wb.create_sheet("ByPost内容特征")
    ws.append(list(_FEATURE_HEADERS))
    for r in rows:
        feat = r.get("features") or {}
        diag = r.get("diagnosis") or {}
        ws.append([
            r.get("category"), r.get("subcategory"), r.get("pain_point"), r.get("cover"),
            r.get("kol"),
            diag.get("Top样本判断"),
            r.get("collection_status"),
            feat.get("标题"), feat.get("前3行"),
            feat.get("正文总行数"), feat.get("内图数量"),
            feat.get("正文结构顺序"), feat.get("产品证明占比"),
            feat.get("FTE位置"), feat.get("CTA位置"), feat.get("CTA行数/位置"),
            feat.get("证据特征"),
            r.get("url"),
        ])
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 6: 类型内容做法总结 ----------

def _write_formulas(wb: Workbook, data: Sequence[dict]) -> None:
    ws = wb.create_sheet("类型内容做法总结")
    headers = (
        "内容分类", "样本数", "双优样本", "问题样本",
        "Work: 可复用公式", "No work: 应规避公式", "Next action",
    )
    ws.append(list(headers))
    for row in data:
        ws.append([row.get(h, "—") for h in headers])
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 7: 逐篇 NextAction ----------

_ACTION_HEADERS = (
    "内容分类", "内容细分", "痛点场景", "封面", "KOL",
    "Top样本判断", "内容效率象限", "内容采集状态",
    "内容可见问题", "数据能否归因到内容",
    "是否需要改", "Next action", "参考样本", "参考样本关系", "不要改什么", "URL",
)


def _write_next_actions(wb: Workbook, rows: Sequence[dict]) -> None:
    ws = wb.create_sheet("逐篇NextAction")
    ws.append(list(_ACTION_HEADERS))
    for r in rows:
        action = r.get("action") or {}
        diag = r.get("diagnosis") or {}
        pre = r.get("pre_collect") or {}
        ws.append([
            r.get("category"), r.get("subcategory"), r.get("pain_point"), r.get("cover"),
            r.get("kol"),
            diag.get("Top样本判断"), diag.get("数据结论"),
            r.get("collection_status"),
            action.get("内容可见问题"), action.get("数据能否归因到内容"),
            action.get("是否需要改"), action.get("Next action"),
            action.get("参考样本提示"), pre.get("参考样本关系"),
            action.get("不要改什么"),
            r.get("url"),
        ])
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 8: 本轮参考样本 ----------

def _write_references(wb: Workbook, data: Sequence[dict]) -> None:
    ws = wb.create_sheet("本轮参考样本")
    if not data:
        ws.append(["(无双优样本)"])
        return
    headers = list(data[0].keys())
    ws.append(headers)
    for row in data:
        ws.append([_fmt(row.get(h)) for h in headers])
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 9: 内容采集 Manifest ----------

def _write_manifest(wb: Workbook, rows: Sequence[dict]) -> None:
    ws = wb.create_sheet("内容采集Manifest")
    headers = (
        "source_row", "note_id", "KOL", "内容采集状态", "采集来源",
        "笔记类型", "标题", "正文摘要", "内图数量", "image_url_list",
        "page_dump", "URL",
    )
    ws.append(list(headers))
    for i, r in enumerate(rows, start=1):
        feat = r.get("features") or {}
        desc = (feat.get("前3行") or "")[:80]
        ws.append([
            i, r.get("note_id"), r.get("kol"),
            r.get("collection_status"), r.get("collector_name"),
            r.get("note_type"),
            feat.get("标题"),
            desc + ("…" if desc and len(desc) >= 80 else ""),
            feat.get("内图数量"),
            "\n".join(r.get("image_urls") or []),
            r.get("cache_path") or "",
            r.get("url"),
        ])
    _style_header(ws)
    _autosize(ws)


# ---------- Sheet 10: 原始明细 ----------

def _write_raw(wb: Workbook, rows: Sequence[dict]) -> None:
    ws = wb.create_sheet("原始明细")
    headers = (
        "source_row", "KOL", "内容分类", "内容细分", "痛点场景", "封面",
        "上线日期", "URL", "消费%", "消费", "CTR", "CPC",
        "JD CPUV累计", "JD UV%累计", "JD CPUV T7", "JD UV% T7",
        "TM CPUV累计", "TM UV%累计", "TM CPUV T7", "TM UV% T7",
    )
    ws.append(list(headers))
    for i, r in enumerate(rows, start=1):
        ws.append([
            i, r.get("kol"), r.get("category"), r.get("subcategory"),
            r.get("pain_point"), r.get("cover"),
            r.get("publish_date"), r.get("url"),
            _fmt(r.get("spend_pct")), _fmt(r.get("spend")),
            _fmt(r.get("ctr")), _fmt(r.get("cpc")),
            _fmt(r.get("jd_cpuv_cum")), _fmt(r.get("jd_uv_cum")),
            _fmt(r.get("jd_cpuv_t7")), _fmt(r.get("jd_uv_t7")),
            _fmt(r.get("tm_cpuv_cum")), _fmt(r.get("tm_uv_cum")),
            _fmt(r.get("tm_cpuv_t7")), _fmt(r.get("tm_uv_t7")),
        ])
    _style_header(ws)
    _autosize(ws)


# ---------- Helpers ----------

def _platform_value(row: dict, suffix: str, as_pct: bool = False) -> str:
    for prefix, label in (("jd_", "JD"), ("tm_", "TM")):
        v = row.get(prefix + suffix)
        if v is not None:
            display = _fmt_pct(v) if as_pct else _fmt(v)
            return f"{label}: {display}"
    return "—"


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        if abs(v) < 1 and v != 0:
            return f"{v:.4f}"
        return f"{v:.2f}"
    return str(v)


def _fmt_pct(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, (int, float)):
        return f"{v * 100:.2f}%"
    return str(v)


def _style_header(ws) -> None:
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"


def _autosize(ws) -> None:
    for col_idx in range(1, ws.max_column + 1):
        letter = get_column_letter(col_idx)
        max_len = 12
        for cell in ws[letter]:
            v = cell.value
            if v is None:
                continue
            length = max((len(seg) for seg in str(v).split("\n")), default=0)
            if length > max_len:
                max_len = length
        ws.column_dimensions[letter].width = min(max(max_len + 2, 12), 60)


def build_formulas_table(rows: Sequence[dict]) -> list[dict]:
    """Group rows by 内容分类 and emit a Work / No work table from the diagnosis bucket."""
    buckets: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        buckets[r.get("category") or "—"].append(r)

    out: list[dict] = []
    for cat, bucket in sorted(buckets.items()):
        double = [r for r in bucket if "双优" in ((r.get("diagnosis") or {}).get("数据结论") or "")]
        risk = [r for r in bucket if "低效" in ((r.get("diagnosis") or {}).get("数据结论") or "")]

        work_lines = _formula_lines(double, top=True)
        avoid_lines = _formula_lines(risk, top=False)

        out.append({
            "内容分类": cat,
            "样本数": len(bucket),
            "双优样本": len(double),
            "问题样本": len(risk),
            "Work: 可复用公式": "\n".join(work_lines) if work_lines else "—",
            "No work: 应规避公式": "\n".join(avoid_lines) if avoid_lines else "—",
            "Next action": _category_next_action(double, risk),
        })
    return out


def _formula_lines(rows: Sequence[dict], top: bool) -> list[str]:
    if not rows:
        return []
    structures = defaultdict(int)
    fte_positions = defaultdict(int)
    cta_positions = defaultdict(int)
    evidence_combos = defaultdict(int)
    for r in rows:
        feat = r.get("features") or {}
        structures[feat.get("正文结构顺序") or "—"] += 1
        fte_positions[feat.get("FTE位置") or "—"] += 1
        cta_positions[feat.get("CTA位置") or "—"] += 1
        evidence_combos[feat.get("证据特征") or "—"] += 1

    pick = max
    lines = [
        f"结构: {pick(structures, key=structures.get)}",
        f"FTE 位置: {pick(fte_positions, key=fte_positions.get)}",
        f"CTA 位置: {pick(cta_positions, key=cta_positions.get)}",
        f"证据组合: {pick(evidence_combos, key=evidence_combos.get)}",
    ]
    return lines


def _category_next_action(double: Sequence[dict], risk: Sequence[dict]) -> str:
    if double and not risk:
        return "锁定双优公式,扩量"
    if risk and not double:
        return "整类暂停,参照其他分类双优重新立题"
    if double and risk:
        return "继续放量双优,问题样本停损/重做"
    return "样本不足,下周补量观察"
