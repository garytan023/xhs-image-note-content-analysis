"""Pre-collection triage fields (mirrors the FTE 采集前Next step / 采集目的 / 采集优先级 columns).

These are decided BEFORE the heavy image-note collection so the analyst can
prioritize which rows to actually fetch from agent-reach. v1 uses deterministic
rules; v2 may inject LLM-generated narrative.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, date
from typing import Sequence


@dataclass
class PreCollectFields:
    days_active: int | str = "—"
    spend_status: str = "—"              # 已跑量 / 未跑量 / 新发
    reference_relation: str = "—"
    collect_priority: str = "P3观察"      # P1采集验证 / P2参考 / P3观察
    pre_next_step: str = "—"
    collect_purpose: str = "—"


def annotate_pre_collect(rows: list[dict], today: date | None = None) -> None:
    today = today or date.today()
    cats_with_top = _categories_with_top(rows)

    for row in rows:
        diag = row.get("diagnosis") or {}
        conclusion = diag.get("数据结论") or ""

        fields = PreCollectFields()
        fields.days_active = _days_active(row.get("publish_date"), today)
        fields.spend_status = _spend_status(row)
        fields.reference_relation = _reference_relation(row, cats_with_top)
        fields.collect_priority = _collect_priority(conclusion, fields.spend_status)
        fields.pre_next_step, fields.collect_purpose = _next_step_and_purpose(
            conclusion, fields.spend_status
        )

        row["pre_collect"] = {
            "投放天数": fields.days_active,
            "跑量判断": fields.spend_status,
            "参考样本关系": fields.reference_relation,
            "采集优先级": fields.collect_priority,
            "采集前Next step": fields.pre_next_step,
            "采集目的": fields.collect_purpose,
        }


# ---------- helpers ----------

def _days_active(publish_value, today: date) -> int | str:
    if not publish_value:
        return "—"
    if isinstance(publish_value, datetime):
        return (today - publish_value.date()).days
    if isinstance(publish_value, date):
        return (today - publish_value).days
    try:
        parsed = datetime.fromisoformat(str(publish_value)).date()
        return (today - parsed).days
    except (ValueError, TypeError):
        return "—"


def _spend_status(row: dict) -> str:
    spend = row.get("spend") or 0
    spend_pct = row.get("spend_pct") or 0
    if spend >= 1000 or spend_pct >= 0.01:
        return "已跑量"
    if spend > 0:
        return "未跑量"
    return "新发"


def _categories_with_top(rows: Sequence[dict]) -> set[str]:
    out: set[str] = set()
    for r in rows:
        diag = r.get("diagnosis") or {}
        if "双优" in (diag.get("数据结论") or ""):
            cat = r.get("category") or ""
            if cat:
                out.add(cat)
    return out


def _reference_relation(row: dict, cats_with_top: set[str]) -> str:
    cat = row.get("category") or ""
    diag = row.get("diagnosis") or {}
    if "双优" in (diag.get("数据结论") or ""):
        return "本身即 Top 样本,锁定为参考"
    if cat in cats_with_top:
        return f"有同分类 Top 样本,可参考其痛点/封面公式"
    return "本轮分类无 Top 样本,需跨分类找近邻"


def _collect_priority(conclusion: str, spend_status: str) -> str:
    if "双优" in conclusion:
        return "P1采集验证(锁定公式)"
    if "跑量" in conclusion:
        return "P1采集验证(临界微调)"
    if "前端低成本/后端待修" in conclusion:
        return "P2参考(修后端)"
    if "后端成本优/前端待修" in conclusion:
        return "P2参考(修前端)"
    if "低效" in conclusion and spend_status == "已跑量":
        return "P3观察(止损)"
    if "低效" in conclusion:
        return "P3观察(暂不采集)"
    return "P3观察"


def _next_step_and_purpose(conclusion: str, spend_status: str) -> tuple[str, str]:
    if "双优" in conclusion:
        return (
            "这篇已是 Top,优先采集内容拆出可复制变量(封面 / 标题 / 前3行 / FTE位置 / 证据组合)。",
            "锁定本周可复用公式,作为同分类弱样本的参考锚点。",
        )
    if "跑量" in conclusion:
        return (
            "这篇已经跑量,且后端UV%成立、CPUV在跑量放宽区间内;不建议直接判差,优先看前端成本和内容承接能否小修。",
            "数据已经接近 Top,先采集内容看是轻微承接问题,还是成本自然波动。",
        )
    if "前端低成本/后端待修" in conclusion:
        return (
            "前端成本便宜带得动点击,但后端进店没跟上;不改封面/标题,采集正文看 FTE 位置 + 证据组合。",
            "确认是后端承接问题(中段缺证据 / FTE 出现偏晚),而不是前端命中错了人群。",
        )
    if "后端成本优/前端待修" in conclusion:
        return (
            "后端成本是成立的,前端获客不够便宜;不动正文结构,采集封面/标题看是否可换钩子。",
            "确认是封面 / 标题钩子可优化,后端公式可继续放量。",
        )
    if "低效" in conclusion:
        if spend_status == "已跑量":
            return (
                "前后端数据都没立住,若消耗已到位,先停损,不重投。",
                "拉对照样本验证是否本痛点 / 封面整体在本周不成立,而不是单篇问题。",
            )
        return (
            "数据较弱,且尚未跑量,先观察是否给到流量再判。",
            "暂不重点采集,作为本周弱样本背景记录。",
        )
    if "样本不足" in conclusion:
        return ("等数据补齐后再判,本周作背景记录。", "暂不采集,下周复盘。")
    return ("—", "—")
