"""Per-row NextAction generator.

Turns a (Diagnosis, ContentFeatures) pair into a NextAction record:
- 是否需要改 (yes / no / 视后端数据)
- Next action — brief-style instructions for creators / content teams
- 不要改什么 — protect-the-asset list for 双优素材
- 参考样本 — pointer for non-Top rows to imitate

Action language follows ad-analyst rules: instructions, not slogans.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .classify import (
    CONCL_BE_WIN_FE_FIX,
    CONCL_DOUBLE_WIN,
    CONCL_FE_WIN_BE_FIX,
    CONCL_HIGH_RISK,
    CONCL_INSUFFICIENT,
    CONCL_VOLUME_COST_FIX,
    Diagnosis,
)
from .features import ContentFeatures


@dataclass
class NextAction:
    needs_revision: str = "—"       # "yes" / "no" / "视后端数据"
    actions: list[str] = field(default_factory=list)
    do_not_change: list[str] = field(default_factory=list)
    reference_sample_hint: str = ""
    visible_issue: str = ""
    data_attribution: str = ""

    def as_dict(self) -> dict:
        return {
            "内容可见问题": self.visible_issue or "—",
            "数据能否归因到内容": self.data_attribution or "—",
            "是否需要改": self.needs_revision,
            "Next action": "; ".join(self.actions) if self.actions else "—",
            "不要改什么": "; ".join(self.do_not_change) if self.do_not_change else "—",
            "参考样本提示": self.reference_sample_hint or "—",
        }


def generate(diag: Diagnosis, feat: ContentFeatures) -> NextAction:
    if diag.conclusion == CONCL_DOUBLE_WIN:
        return _protect_double_win(feat)
    if diag.conclusion == CONCL_FE_WIN_BE_FIX:
        return _fix_backend(feat)
    if diag.conclusion == CONCL_BE_WIN_FE_FIX:
        return _fix_frontend(feat)
    if diag.conclusion == CONCL_VOLUME_COST_FIX:
        return _tune_volume_cost(feat)
    if diag.conclusion == CONCL_HIGH_RISK:
        return _rebuild_or_stop(feat)
    if diag.conclusion == CONCL_INSUFFICIENT:
        return NextAction(needs_revision="视后端数据", actions=["等数据补齐后再判"])
    return NextAction()


# ---------- Strategy: protect 双优 ----------

def _protect_double_win(feat: ContentFeatures) -> NextAction:
    do_not = ["封面构图与压字", "标题钩子", "前3行节奏"]
    if feat.fte_position in ("中段", "结尾"):
        do_not.append(f"FTE 出现位置({feat.fte_position})")
    if feat.evidence_tags:
        do_not.append("证据特征组合(" + " / ".join(feat.evidence_tags) + ")")
    do_not.append("KOL 人设语气")

    return NextAction(
        needs_revision="no",
        actions=["锁定为本周参考样本; 同 KOL / 同痛点场景可复用公式"],
        do_not_change=do_not,
        reference_sample_hint="本身就是参考样本",
        visible_issue="无明显内容问题,作公式锚点。",
        data_attribution="数据双优,内容是主要解释因素;直接复用结构。",
    )


# ---------- Strategy: 点击陷阱 = 修后端 ----------

def _fix_backend(feat: ContentFeatures) -> NextAction:
    actions = ["不动封面 / 标题 / 前3行(前端在跑)"]

    issues = []
    if feat.fte_position == "未出现" or feat.fte_position == "结尾":
        actions.append("把 FTE 提到正文中段,变成使用步骤的必要一步,不要堆到结尾")
        issues.append(f"FTE 出现偏晚({feat.fte_position}),读者前半段不一定知道为什么要看神仙水")
    if "前后对比" not in feat.evidence_tags:
        actions.append("正文补一组前后对比 + 实拍图,而不是单纯文字描述")
        issues.append("缺前后对比 / 实拍证据")
    if "数据" not in feat.evidence_tags:
        actions.append("加一个可量化的使用周期或浓度说明(用了 N 天 / 含 X% PITERA)")
        issues.append("缺可量化证据(使用周期/成分浓度)")
    if feat.cta_position == "开头硬CTA":
        actions.append("CTA 从前 3 行挪到结尾收口,降低硬卖感")
        issues.append("CTA 出现过早,带硬卖感")
    if feat.product_evidence_ratio < 0.3:
        issues.append(f"产品证明占比偏低({feat.product_evidence_ratio:.0%})")

    return NextAction(
        needs_revision="yes",
        actions=actions,
        do_not_change=["封面构图", "标题钩子", "前3行节奏"],
        reference_sample_hint="参考同分类的双优样本中段 FTE + 前后对比组合",
        visible_issue="; ".join(issues) if issues else "后端承接弱,但可见结构问题不明显",
        data_attribution="前端在跑,后端弱;内容可作为辅助解释,主因是中段承接证据不足。",
    )


# ---------- Strategy: 精准潜力 = 修前端 ----------

def _fix_frontend(feat: ContentFeatures) -> NextAction:
    actions = ["不动正文结构(后端在跑)"]
    issues = []

    actions.append("封面压字改成具体痛点表达(从产品介绍 → 场景痛点)")
    actions.append("标题钩子从产品功效 → 用户身份/场景切入(干皮/30+/出差三天/拍照前一晚)")
    issues.append("封面 / 标题钩子不够具体,前端获客成本压不下来")
    if feat.structure_tag == "其他":
        actions.append("首图首屏增加单一焦点,去除产品堆叠")
        issues.append("首图首屏构图分散,缺单一视觉焦点")

    return NextAction(
        needs_revision="yes",
        actions=actions,
        do_not_change=["正文结构", "FTE 位置", "证据特征组合"],
        reference_sample_hint="参考同分类双优样本的封面构图 + 标题模板",
        visible_issue="; ".join(issues),
        data_attribution="后端在跑,前端弱;内容可见问题集中在封面/标题层,正文结构无需动。",
    )


# ---------- Strategy: 跑量成本待优化 ----------

def _tune_volume_cost(feat: ContentFeatures) -> NextAction:
    actions = [
        "前端已经跑量,优先压价测试(出价 -5% ~ -10%,观察 CTR 衰减)",
        "保留封面 / 标题不动",
    ]
    issues = ["前后端均已成立,主要瓶颈在 CPC / CPUV 还在压价区间"]
    if "前后对比" not in feat.evidence_tags:
        actions.append("中段补一组使用场景实拍,辅助后端转化")
        issues.append("中段实拍证据可补,辅助后端进店成本下行")
    return NextAction(
        needs_revision="视后端数据",
        actions=actions,
        do_not_change=["封面构图与压字", "标题钩子", "正文结构"],
        reference_sample_hint="同分类已跑量 + 双优 Top 的中段证据组合",
        visible_issue="; ".join(issues),
        data_attribution="数据已接近 Top,内容可作为辅助解释;不建议直接判差或大改,看是承接问题还是成本自然波动。",
    )


# ---------- Strategy: 低效高危 = 重做 / 停损 ----------

def _rebuild_or_stop(feat: ContentFeatures) -> NextAction:
    actions = [
        "如果消耗已到位,先停损,不再追投",
        "若要重做:参照同痛点场景的 Top 双优样本,重新立题",
        "封面 / 标题 / 首图首屏整体重做(不要在原素材上小修小补)",
    ]
    issues = ["前后端数据均未立住,内容整体可见问题需逐项排查"]
    if feat.fte_position in ("未出现", "结尾"):
        issues.append(f"FTE 出现位置 {feat.fte_position}, 全篇产品理由不清")
    if not feat.evidence_tags:
        issues.append("证据特征几乎缺失")
    if feat.structure_tag == "其他":
        issues.append("正文结构未匹配任何已知模板")
    return NextAction(
        needs_revision="yes",
        actions=actions,
        reference_sample_hint="必须参照同痛点场景的双优 Top 重做",
        visible_issue="; ".join(issues),
        data_attribution="数据弱且内容多处问题,内容是主要解释因素之一;但需对照同分类样本确认不是流量/人群层面问题。",
    )
