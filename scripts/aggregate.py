"""Aggregations for the FTE workbook sheets.

Produces three aggregations:
- by 内容分类 + 内容细分
- by 痛点场景 × 封面 (cross-tab)
- 本轮参考样本 (auto-pick double-win Top per 内容分类)

Each row passed in should already carry: category, subcategory, pain_point,
cover, ctr, cpc, jd_*, tm_*, plus a `diagnosis` dict with `数据结论` and `Top样本判断`.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import mean
from typing import Sequence

from .classify import CONCL_DOUBLE_WIN, MIN_CELL_SAMPLE, TOP_DOUBLE


def aggregate_by_category(rows: Sequence[dict]) -> list[dict]:
    """Overall content-direction view, the FTE `Overall内容方向表现` shape."""
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        key = (r.get("category") or "—", r.get("subcategory") or "—")
        buckets[key].append(r)

    raw: list[dict] = []
    for (cat, sub), bucket in sorted(buckets.items()):
        double = _count_concl(bucket, "双优")
        critical = _count_concl(bucket, "跑量")
        risk = _count_concl(bucket, "低效")
        raw.append({
            "内容分类": cat,
            "内容细分": sub,
            "#post": len(bucket),
            "SPD%": _mean_or_dash(bucket, "spend_pct"),
            "CTR": _mean_or_dash(bucket, "ctr"),
            "加权CPC": _weighted_cpc(bucket),
            "JD #post": sum(1 for r in bucket if r.get("jd_uv_t7") is not None),
            "JD CPUV T7": _mean_or_dash(bucket, "jd_cpuv_t7"),
            "JD UV% T7": _mean_or_dash(bucket, "jd_uv_t7"),
            "TM #post": sum(1 for r in bucket if r.get("tm_uv_t7") is not None),
            "TM CPUV T7": _mean_or_dash(bucket, "tm_cpuv_t7"),
            "TM UV% T7": _mean_or_dash(bucket, "tm_uv_t7"),
            "双优/潜力": double,
            "临界/待看": critical,
            "问题样本": risk,
            "类型判断": _type_signal(double, len(bucket)),
            "采集前Next step": _category_pre_step(double, critical, risk, len(bucket)),
            "内容类型结论": _type_conclusion(double, critical, risk, len(bucket)),
            "最大影响因素": _top_influence_factor(bucket),
            "_double": double, "_critical": critical, "_risk": risk,
        })

    # 综合排序: net Top signal - risk, ties broken by size
    ranked = sorted(raw, key=lambda r: (-(r["_double"] - r["_risk"]), -r["#post"]))
    for idx, row in enumerate(ranked, start=1):
        row["综合排序"] = idx

    # restore alphabetic order for sheet stability, but keep 综合排序
    raw.sort(key=lambda r: (r["内容分类"], r["内容细分"]))
    for row in raw:
        row.pop("_double", None)
        row.pop("_critical", None)
        row.pop("_risk", None)

    # Reorder keys to match FTE shape
    ordered_keys = (
        "内容分类", "内容细分", "#post", "SPD%", "CTR", "加权CPC",
        "JD #post", "JD CPUV T7", "JD UV% T7",
        "TM #post", "TM CPUV T7", "TM UV% T7",
        "双优/潜力", "临界/待看", "问题样本",
        "类型判断", "采集前Next step", "综合排序", "内容类型结论", "最大影响因素",
    )
    return [{k: r.get(k) for k in ordered_keys} for r in raw]


def _type_signal(double: int, total: int) -> str:
    if double >= 1:
        return "有Top信号"
    if total >= 5:
        return "无Top信号"
    return "样本不足"


def _category_pre_step(double: int, critical: int, risk: int, total: int) -> str:
    if double >= 1:
        return f"有{double}篇双优/潜力,优先采集这些样本看可复制点。"
    if critical >= 2:
        return f"有{critical}篇临界/待看,优先采集前端成本和承接证据。"
    if risk >= total / 2:
        return "问题样本占比偏高,先停损,挑1-2篇拆失败原因。"
    return "样本量不足或分布平淡,本周作背景观察。"


def _type_conclusion(double: int, critical: int, risk: int, total: int) -> str:
    return f"{double}/{total}篇双优/潜力,{critical}篇临界/待看,{risk}篇问题样本。"


def _top_influence_factor(bucket: Sequence[dict]) -> str:
    """Which cover or pain_point bucket dominates 双优 inside this category."""
    cover_double = defaultdict(int)
    cover_total = defaultdict(int)
    pain_double = defaultdict(int)
    pain_total = defaultdict(int)
    for r in bucket:
        diag = r.get("diagnosis") or {}
        is_top = "双优" in (diag.get("数据结论") or "")
        cover = r.get("cover") or "—"
        pain = r.get("pain_point") or "—"
        cover_total[cover] += 1
        pain_total[pain] += 1
        if is_top:
            cover_double[cover] += 1
            pain_double[pain] += 1

    notes = []
    for cover, hits in cover_double.items():
        notes.append(f"{cover}封面 {hits}/{cover_total[cover]} 双优")
    for pain, hits in pain_double.items():
        notes.append(f"{pain}痛点 {hits}/{pain_total[pain]} 双优")
    if not notes:
        return "本类暂无 Top 信号"
    return "; ".join(notes[:3])


def aggregate_by_pain_cover(rows: Sequence[dict]) -> list[dict]:
    """Marginal-effect view: roll up by 痛点场景 alone AND by 封面 alone.

    Matches the FTE shape where `维度` column distinguishes which axis is being
    rolled up — gives clearer marginal effects than a 4-way joint cube.
    """
    output: list[dict] = []
    output.extend(_roll_up_axis(rows, axis="pain_point", axis_label="痛点场景"))
    output.extend(_roll_up_axis(rows, axis="cover", axis_label="封面"))
    return output


def _roll_up_axis(rows: Sequence[dict], axis: str, axis_label: str) -> list[dict]:
    buckets: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for r in rows:
        cat = r.get("category") or "—"
        sub = r.get("subcategory") or "—"
        value = r.get(axis) or "—"
        buckets[(cat, sub, value)].append(r)

    out: list[dict] = []
    for (cat, sub, value), bucket in sorted(buckets.items()):
        double = _count_concl(bucket, "双优")
        risk = _count_concl(bucket, "低效")
        row = {
            "维度": axis_label,
            "内容分类": cat,
            "内容细分": sub,
            "痛点场景": value if axis == "pain_point" else "",
            "封面": value if axis == "cover" else "",
            "#post": len(bucket),
            "SPD%": _mean_or_dash(bucket, "spend_pct"),
            "CTR": _mean_or_dash(bucket, "ctr"),
            "加权CPC": _weighted_cpc(bucket),
            "后端平台": _dominant_platform(bucket),
            "后端CPUV T7": _platform_mean(bucket, "cpuv_t7"),
            "后端UV% T7": _platform_mean(bucket, "uv_t7"),
            "双优/潜力": double,
            "问题样本": risk,
            "组合判断": _combo_judgment(bucket),
            "判断边界": _judgment_boundary(double, risk, len(bucket)),
        }
        out.append(row)
    return out


def _judgment_boundary(double: int, risk: int, total: int) -> str:
    if total < MIN_CELL_SAMPLE:
        return f"样本不足({total}篇),仅作背景观察"
    if double >= 1 and risk == 0:
        return "有Top信号,优先放量"
    if risk >= total / 2:
        return "问题样本偏多,先停损"
    if double >= 1:
        return "Top + 问题并存,挑Top 放量并对照弱样本"
    return "无 Top 信号,作可观察组合"


def pick_reference_samples(rows: Sequence[dict], top_n_per_category: int = 2) -> list[dict]:
    """For each 内容分类, return Top双优 + 潜力参考 + 跑量调优 samples (looser net than v1).

    Mirrors FTE 本轮参考样本 sheet which includes both 双优Top and 潜力 (跑量调优).
    """
    by_cat: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        diag = r.get("diagnosis") or {}
        conclusion = diag.get("数据结论") or ""
        top_tag = diag.get("Top样本判断") or ""
        bucket_key = None
        if "双优" in conclusion:
            bucket_key = "双优Top"
        elif "跑量" in conclusion:
            bucket_key = "跑量调优"
        elif "后端成本优/前端待修" in conclusion or top_tag == "潜力参考":
            bucket_key = "潜力参考"
        if bucket_key:
            by_cat[r.get("category") or "—"][bucket_key].append(r)

    refs: list[dict] = []
    for cat, buckets in by_cat.items():
        for key in ("双优Top", "潜力参考", "跑量调优"):
            scored = sorted(
                buckets.get(key, []),
                key=lambda r: (
                    (r.get("jd_uv_t7") or 0) + (r.get("tm_uv_t7") or 0),
                    r.get("ctr") or 0,
                ),
                reverse=True,
            )
            limit = top_n_per_category if key == "双优Top" else max(1, top_n_per_category // 2)
            for r in scored[:limit]:
                refs.append({
                    "来源": "本轮自选",
                    "内容分类": r.get("category"),
                    "内容细分": r.get("subcategory"),
                    "痛点场景": r.get("pain_point"),
                    "封面": r.get("cover"),
                    "KOL": r.get("kol"),
                    "消费": r.get("spend"),
                    "CPC": r.get("cpc"),
                    "后端平台": _dominant_platform([r]),
                    "后端CPUV T7": _platform_mean([r], "cpuv_t7"),
                    "后端UV% T7": _platform_mean([r], "uv_t7"),
                    "Top样本判断": key,
                    "标题": (r.get("features") or {}).get("标题", ""),
                    "前3行": (r.get("features") or {}).get("前3行", ""),
                    "证据特征": (r.get("features") or {}).get("证据特征", ""),
                    "适用边界": _reference_scope(key),
                    "URL": r.get("url"),
                })
    return refs


def _reference_scope(top_key: str) -> str:
    if top_key == "双优Top":
        return "作为同分类参考公式锚点;可直接复用结构/封面/证据组合"
    if top_key == "潜力参考":
        return "后端成立但前端待修;参考其后端公式,前端钩子另议"
    if top_key == "跑量调优":
        return "跑量已起,作微调参考(压价/补证据);不要直接复制"
    return "—"


# ---------- internals ----------

def _mean_or_dash(rows: Sequence[dict], key: str) -> float | str:
    vals = [r.get(key) for r in rows if r.get(key) is not None]
    return mean(vals) if vals else "—"


def _weighted_cpc(rows: Sequence[dict]) -> float | str:
    total_spend = 0.0
    total_clicks = 0.0
    for r in rows:
        cpc = r.get("cpc")
        spend = r.get("spend")
        if cpc and spend and cpc > 0:
            clicks = spend / cpc
            total_spend += spend
            total_clicks += clicks
    if total_clicks <= 0:
        return _mean_or_dash(rows, "cpc")
    return total_spend / total_clicks


def _count_concl(rows: Sequence[dict], needle: str) -> int:
    n = 0
    for r in rows:
        diag = r.get("diagnosis") or {}
        if needle in (diag.get("数据结论") or ""):
            n += 1
    return n


def _dominant_platform(rows: Sequence[dict]) -> str:
    jd_present = sum(1 for r in rows if r.get("jd_uv_t7") is not None)
    tm_present = sum(1 for r in rows if r.get("tm_uv_t7") is not None)
    if jd_present and not tm_present:
        return "JD"
    if tm_present and not jd_present:
        return "TM"
    if jd_present and tm_present:
        return "JD+TM"
    return "—"


def _platform_mean(rows: Sequence[dict], suffix: str) -> float | str:
    """Mean across whichever platform a row has data on."""
    vals: list[float] = []
    for r in rows:
        for prefix in ("jd_", "tm_"):
            v = r.get(prefix + suffix)
            if v is not None:
                vals.append(v)
                break
    return mean(vals) if vals else "—"


def _combo_judgment(rows: Sequence[dict]) -> str:
    if len(rows) < MIN_CELL_SAMPLE:
        return "样本不足待观察"
    concs = [(r.get("diagnosis") or {}).get("数据结论", "") for r in rows]
    if all("双优" in c for c in concs):
        return "全双优"
    if all("低效" in c for c in concs):
        return "全低效"
    if any("双优" in c for c in concs):
        return "部分双优 / 待观察"
    if any("跑量" in c for c in concs):
        return "在跑量待优化"
    return "混合"
