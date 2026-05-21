"""SK-II / FTE four-axis diagnosis for image-notes.

Reverse-engineered from the FTE `ByPost数据诊断` sheet vocabulary. The real
SK-II model is not a 2×2 quadrant — it is two independent 4-state diagnoses
(frontend CTR×CPC, backend UV%×CPUV per platform) cross-mapped to a final
`数据结论` and a Top sample judgement.

Scored independently for JD and TM. Do NOT merge platforms.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence


MIN_CATEGORY_SAMPLE = 5      # min rows per 内容分类 to trust per-category medians
MIN_CELL_SAMPLE = 3           # min rows per (内容分类 × 痛点场景 × 封面) cell for cell-level recs
CPC_CRITICAL_BAND = 0.10      # ±10% around the CPC median counts as 临界
CPUV_CRITICAL_BAND = 0.10     # ±10% around the CPUV median counts as 临界


# ---------- Diagnosis labels ----------

FE_LOW_CPC_HIGH_CTR     = "低CPC高CTR"
FE_HIGH_CTR_HIGH_CPC    = "高CTR但CPC贵"
FE_LOW_CPC_WEAK_CTR     = "低CPC但CTR弱"
FE_EXPENSIVE            = "前端偏贵"
FE_BORDER_HIGH_CTR      = "CPC临界但CTR高"
FE_INSUFFICIENT         = "前端样本不足"

BE_LOW_CPUV_HIGH_UV     = "低CPUV高UV"
BE_HIGH_UV_HIGH_CPUV    = "高UV但CPUV贵"
BE_LOW_CPUV_WEAK_UV     = "低CPUV但UV弱"
BE_EXPENSIVE            = "后端偏贵"
BE_INSUFFICIENT         = "后端样本不足"

CONCL_DOUBLE_WIN        = "双优素材"
CONCL_FE_WIN_BE_FIX     = "前端低成本/后端待修"
CONCL_BE_WIN_FE_FIX     = "后端成本优/前端待修"
CONCL_VOLUME_COST_FIX   = "跑量成本待优化"
CONCL_HIGH_RISK         = "低效高危"
CONCL_INSUFFICIENT      = "样本不足"

TOP_DOUBLE              = "双优Top"
TOP_REFERENCE           = "潜力参考"
TOP_NONE                = "非Top"
TOP_INSUFFICIENT        = "样本不足"


@dataclass
class Thresholds:
    ctr: float | None
    cpc: float | None
    jd_uv_t7: float | None
    jd_cpuv_t7: float | None
    tm_uv_t7: float | None
    tm_cpuv_t7: float | None
    source: str = "overall_median"

    def uv_for(self, platform: str) -> float | None:
        return self.jd_uv_t7 if platform == "jd" else self.tm_uv_t7

    def cpuv_for(self, platform: str) -> float | None:
        return self.jd_cpuv_t7 if platform == "jd" else self.tm_cpuv_t7


@dataclass
class Diagnosis:
    frontend: str = FE_INSUFFICIENT
    backend: str = BE_INSUFFICIENT
    conclusion: str = CONCL_INSUFFICIENT
    top_judgment: str = TOP_INSUFFICIENT
    description: str = ""
    platform: str = ""

    def as_dict(self) -> dict:
        return {
            "前端诊断": self.frontend,
            "后端诊断": self.backend,
            "数据结论": self.conclusion,
            "Top样本判断": self.top_judgment,
            "诊断描述": self.description,
            "平台": self.platform,
        }


# ---------- Thresholds ----------

def compute_thresholds(
    rows: Sequence[dict],
    benchmarks: dict[str, float] | None = None,
) -> Thresholds:
    if benchmarks:
        return Thresholds(
            ctr=benchmarks.get("CTR"),
            cpc=benchmarks.get("CPC"),
            jd_uv_t7=benchmarks.get("JD_UV%_T7"),
            jd_cpuv_t7=benchmarks.get("JD_CPUV_T7"),
            tm_uv_t7=benchmarks.get("TM_UV%_T7"),
            tm_cpuv_t7=benchmarks.get("TM_CPUV_T7"),
            source="user_benchmark",
        )
    return Thresholds(
        ctr=_median_present(rows, "ctr"),
        cpc=_median_present(rows, "cpc"),
        jd_uv_t7=_median_present(rows, "jd_uv_t7"),
        jd_cpuv_t7=_median_present(rows, "jd_cpuv_t7"),
        tm_uv_t7=_median_present(rows, "tm_uv_t7"),
        tm_cpuv_t7=_median_present(rows, "tm_cpuv_t7"),
        source="overall_median",
    )


def compute_category_thresholds(rows: Sequence[dict]) -> dict[str, Thresholds]:
    overall = compute_thresholds(rows)
    by_category: dict[str, list[dict]] = {}
    for r in rows:
        cat = (r.get("category") or "").strip()
        if cat:
            by_category.setdefault(cat, []).append(r)

    out: dict[str, Thresholds] = {"": overall}
    for cat, cat_rows in by_category.items():
        if len(cat_rows) < MIN_CATEGORY_SAMPLE:
            out[cat] = overall
        else:
            t = compute_thresholds(cat_rows)
            t.source = "category_median"
            out[cat] = t
    return out


# ---------- Front-end diagnosis ----------

def score_frontend(
    ctr: float | None,
    cpc: float | None,
    ctr_threshold: float | None,
    cpc_threshold: float | None,
) -> str:
    """CTR×CPC → one of the 5 frontend labels (or 前端样本不足).

    Note: high CTR is good. Low CPC is good. So 双优前端 = 高CTR + 低CPC.
    The 'CPC临界但CTR高' band is ±CPC_CRITICAL_BAND around the CPC median.
    """
    if ctr is None or ctr_threshold is None:
        return FE_INSUFFICIENT
    if cpc is None or cpc_threshold is None:
        return FE_INSUFFICIENT

    ctr_high = ctr >= ctr_threshold
    cpc_low = cpc <= cpc_threshold
    cpc_border = abs(cpc - cpc_threshold) / cpc_threshold <= CPC_CRITICAL_BAND if cpc_threshold > 0 else False

    if cpc_border and ctr_high:
        return FE_BORDER_HIGH_CTR
    if ctr_high and cpc_low:
        return FE_LOW_CPC_HIGH_CTR
    if ctr_high and not cpc_low:
        return FE_HIGH_CTR_HIGH_CPC
    if not ctr_high and cpc_low:
        return FE_LOW_CPC_WEAK_CTR
    return FE_EXPENSIVE


# ---------- Back-end diagnosis ----------

def score_backend(
    uv_t7: float | None,
    cpuv_t7: float | None,
    uv_threshold: float | None,
    cpuv_threshold: float | None,
) -> str:
    """UV%×CPUV → one of the 4 backend labels (or 后端样本不足).

    Note: high UV% is good. Low CPUV is good. So 双优后端 = 高UV% + 低CPUV.
    UV%==0 with a known threshold is treated as 'low' (real failure signal),
    not as 'missing data'.
    """
    if uv_threshold is None or cpuv_threshold is None:
        return BE_INSUFFICIENT
    if uv_t7 is None and cpuv_t7 is None:
        return BE_INSUFFICIENT

    if uv_t7 is None:
        # UV% missing but CPUV present — incomplete, mark insufficient
        return BE_INSUFFICIENT
    if cpuv_t7 is None and uv_t7 == 0:
        # explicit zero with no CPUV — treat as 后端偏贵 / dead row
        return BE_EXPENSIVE
    if cpuv_t7 is None:
        return BE_INSUFFICIENT

    uv_high = uv_t7 >= uv_threshold
    cpuv_low = cpuv_t7 <= cpuv_threshold

    if uv_high and cpuv_low:
        return BE_LOW_CPUV_HIGH_UV
    if uv_high and not cpuv_low:
        return BE_HIGH_UV_HIGH_CPUV
    if not uv_high and cpuv_low:
        return BE_LOW_CPUV_WEAK_UV
    return BE_EXPENSIVE


# ---------- Combine ----------

# Cross-map (frontend, backend) → (conclusion, top_judgment, description)
_COMBINE_MAP: dict[tuple[str, str], tuple[str, str, str]] = {
    # 双优
    (FE_LOW_CPC_HIGH_CTR, BE_LOW_CPUV_HIGH_UV): (
        CONCL_DOUBLE_WIN, TOP_DOUBLE,
        "前端和后端都跑得出来,可以先作为参考样本",
    ),
    # 跑量成本待优化 (临界 / 高 CPC 但 backend 跑得出来)
    (FE_BORDER_HIGH_CTR, BE_HIGH_UV_HIGH_CPUV): (
        CONCL_VOLUME_COST_FIX, TOP_NONE,
        "已经跑量,且后端UV%成立、CPUV在跑量",
    ),
    (FE_HIGH_CTR_HIGH_CPC, BE_HIGH_UV_HIGH_CPUV): (
        CONCL_VOLUME_COST_FIX, TOP_NONE,
        "已经跑量,且后端UV%成立、CPUV在跑量",
    ),
    (FE_BORDER_HIGH_CTR, BE_LOW_CPUV_HIGH_UV): (
        CONCL_VOLUME_COST_FIX, TOP_REFERENCE,
        "前端临界、后端成立,可作为可调优样本",
    ),
    # 前端强后端弱 (点击陷阱)
    (FE_LOW_CPC_HIGH_CTR, BE_HIGH_UV_HIGH_CPUV): (
        CONCL_FE_WIN_BE_FIX, TOP_NONE,
        "能低成本带来点击,但进店成本没跟上",
    ),
    (FE_LOW_CPC_HIGH_CTR, BE_EXPENSIVE): (
        CONCL_FE_WIN_BE_FIX, TOP_NONE,
        "能低成本带来点击,但进店没有跟上",
    ),
    (FE_LOW_CPC_HIGH_CTR, BE_LOW_CPUV_WEAK_UV): (
        CONCL_FE_WIN_BE_FIX, TOP_NONE,
        "前端便宜带量,但进店率没立住",
    ),
    # 精准潜力 (后端强前端弱)
    (FE_EXPENSIVE, BE_LOW_CPUV_HIGH_UV): (
        CONCL_BE_WIN_FE_FIX, TOP_REFERENCE,
        "后端成本是成立的,但前端获客不够便宜",
    ),
    (FE_LOW_CPC_WEAK_CTR, BE_LOW_CPUV_HIGH_UV): (
        CONCL_BE_WIN_FE_FIX, TOP_REFERENCE,
        "后端能转,但 CTR 没立住,封面/标题待修",
    ),
    (FE_HIGH_CTR_HIGH_CPC, BE_LOW_CPUV_HIGH_UV): (
        CONCL_BE_WIN_FE_FIX, TOP_REFERENCE,
        "后端便宜成立,但前端 CPC 太贵,需要压价",
    ),
    # 低效高危
    (FE_EXPENSIVE, BE_EXPENSIVE): (
        CONCL_HIGH_RISK, TOP_NONE,
        "暂时看不到明显的数据优势;如果消耗已到位,建议停损",
    ),
    (FE_EXPENSIVE, BE_HIGH_UV_HIGH_CPUV): (
        CONCL_HIGH_RISK, TOP_NONE,
        "前端贵 + 后端贵,综合不划算",
    ),
    (FE_LOW_CPC_WEAK_CTR, BE_EXPENSIVE): (
        CONCL_HIGH_RISK, TOP_NONE,
        "前端CTR上不去 + 后端进店成本高,整体跑不动",
    ),
    (FE_LOW_CPC_WEAK_CTR, BE_HIGH_UV_HIGH_CPUV): (
        CONCL_FE_WIN_BE_FIX, TOP_NONE,
        "前端便宜但 CTR 弱,后端进店率还行但 CPUV 贵",
    ),
    (FE_HIGH_CTR_HIGH_CPC, BE_EXPENSIVE): (
        CONCL_HIGH_RISK, TOP_NONE,
        "前端贵 + 后端贵,综合不划算",
    ),
    (FE_HIGH_CTR_HIGH_CPC, BE_LOW_CPUV_WEAK_UV): (
        CONCL_HIGH_RISK, TOP_NONE,
        "前端贵 + 后端进店率没立住",
    ),
    (FE_LOW_CPC_WEAK_CTR, BE_LOW_CPUV_WEAK_UV): (
        CONCL_HIGH_RISK, TOP_NONE,
        "前后端都没立住,但成本都不算贵——重新立题",
    ),
    (FE_BORDER_HIGH_CTR, BE_EXPENSIVE): (
        CONCL_FE_WIN_BE_FIX, TOP_NONE,
        "前端临界 + 后端贵,优先修后端",
    ),
    (FE_BORDER_HIGH_CTR, BE_LOW_CPUV_WEAK_UV): (
        CONCL_FE_WIN_BE_FIX, TOP_NONE,
        "前端临界 + 后端进店率弱,重点修后端落地",
    ),
}


def combine(frontend: str, backend: str) -> tuple[str, str, str]:
    """Return (数据结论, Top样本判断, 诊断描述)."""
    if frontend == FE_INSUFFICIENT or backend == BE_INSUFFICIENT:
        return CONCL_INSUFFICIENT, TOP_INSUFFICIENT, "样本不足,待数据补齐"
    return _COMBINE_MAP.get(
        (frontend, backend),
        (CONCL_INSUFFICIENT, TOP_NONE, f"罕见组合:{frontend} + {backend},需人工标注"),
    )


def diagnose_row(
    row: dict,
    thresholds: Thresholds,
    platform: str,
) -> Diagnosis:
    """End-to-end per-row, per-platform diagnosis."""
    if platform not in ("jd", "tm"):
        raise ValueError(f"platform must be 'jd' or 'tm', got {platform!r}")

    ctr = row.get("ctr")
    cpc = row.get("cpc")
    uv_t7 = row.get(f"{platform}_uv_t7")
    cpuv_t7 = row.get(f"{platform}_cpuv_t7")

    fe = score_frontend(ctr, cpc, thresholds.ctr, thresholds.cpc)
    be = score_backend(uv_t7, cpuv_t7, thresholds.uv_for(platform), thresholds.cpuv_for(platform))
    conclusion, top, desc = combine(fe, be)

    return Diagnosis(
        frontend=fe,
        backend=be,
        conclusion=conclusion,
        top_judgment=top,
        description=desc,
        platform=platform.upper(),
    )


# ---------- Helpers ----------

def _median_present(rows: Iterable[dict], key: str) -> float | None:
    values = [r.get(key) for r in rows if r.get(key) is not None]
    if not values:
        return None
    values.sort()
    n = len(values)
    mid = n // 2
    if n % 2 == 0:
        return (values[mid - 1] + values[mid]) / 2.0
    return values[mid]
