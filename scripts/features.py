"""Content-feature extraction from a parsed NoteDetail.

Turns the raw `title` + `desc` + `image_urls` into the columns the FTE
`ByPost内容特征` sheet expects: 标题 / 前3行 / 正文总行数 / 内图数量 /
正文结构顺序 / 产品证明占比 / FTE位置 / CTA位置 / 证据特征.

v1 is keyword-rule driven. The `--llm` flag (Phase 6 / v2) will swap
`tag_structure` and `tag_cta_position` for an LLM call without touching
the rest of the pipeline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


# ---------- Product / brand vocabulary ----------

FTE_PRODUCT_KEYWORDS = (
    "SK-II", "SKII", "SK ll", "SKll",
    "神仙水", "PITERA", "Pitera",
    "Facial Treatment Essence", "FTE",
    "大红瓶", "小灯泡", "小银瓶", "精华水",
)

EVIDENCE_TAGS = {
    "前后对比": ("前后对比", "前后", "对比图", "before", "after", "用之前", "用了之后"),
    "实拍": ("实拍", "出镜", "出片", "真实", "in the moment"),
    "数据": ("%", "倍", "提升", "改善", "测试", "天后", "用了", "持续"),
    "真人": ("我", "我的", "自己", "亲测", "本人", "亲身", "上脸"),
    "成分": ("PITERA", "烟酰胺", "神经酰胺", "VC", "377", "玻色因", "胜肽", "氨基酸"),
    "场景": ("旅行", "出差", "通勤", "拍照", "约会", "户外", "度假", "早八", "熬夜"),
    "口碑": ("回购", "本命", "用了N年", "用了几年", "持续", "无限回购", "我的本命"),
}

CTA_KEYWORDS = (
    "点击", "链接", "购入", "拼盘", "同款", "见详情", "戳", "查", "蹲", "入手",
    "链接已挂", "评论区", "私我", "下方", "购买", "买它",
)

STRUCTURE_PATTERNS = {
    "问题→方案→证据→产品": (
        "怎么选", "怎么办", "不知道", "踩坑", "选不对", "别再", "千万",
        "选什么", "为什么", "怎么挑",
    ),
    "场景→痛点→产品→效果": (
        "出差", "旅行", "通勤", "拍照", "早八", "熬夜", "度假", "户外",
        "约会", "见客户",
    ),
    "合集→对比→推荐→种草": (
        "合集", "横评", "测评", "推荐", "一篇看完", "盘点", "排雷", "5款", "6款", "几款",
    ),
    "故事→转折→产品→记录": (
        "这几年", "直到", "后来", "之前", "我的本命", "用了N年", "用了几年",
    ),
    "教程→步骤→产品→收尾": (
        "步骤", "顺序", "第一步", "第二步", "早上", "晚上", "教程", "step",
    ),
}

CTR_CTA_HARDSELL = ("链接已挂", "戳购买", "戳链接", "评论区有", "购买链接")


# ---------- Outputs ----------

@dataclass
class ContentFeatures:
    title: str = ""
    first_three_lines: str = ""
    body_line_count: int = 0
    image_count: int = 0
    structure_tag: str = "其他"
    product_evidence_ratio: float = 0.0
    fte_position: str = "未出现"
    cta_position: str = "未出现"
    cta_lines: list[int] = field(default_factory=list)
    evidence_tags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "标题": self.title,
            "前3行": self.first_three_lines,
            "正文总行数": self.body_line_count,
            "内图数量": self.image_count,
            "正文结构顺序": self.structure_tag,
            "产品证明占比": f"{self.product_evidence_ratio:.0%}",
            "FTE位置": self.fte_position,
            "CTA位置": self.cta_position,
            "CTA行数/位置": ", ".join(str(i) for i in self.cta_lines) or "—",
            "证据特征": " / ".join(self.evidence_tags) if self.evidence_tags else "—",
        }


# ---------- Extractor ----------

def extract_features(
    title: str,
    desc: str,
    image_count: int,
) -> ContentFeatures:
    lines = _split_lines(desc)
    body_count = len(lines)
    first_three = "\n".join(lines[:3])

    return ContentFeatures(
        title=title.strip(),
        first_three_lines=first_three,
        body_line_count=body_count,
        image_count=image_count,
        structure_tag=tag_structure(title, lines),
        product_evidence_ratio=tag_product_evidence_ratio(lines),
        fte_position=tag_fte_position(title, lines),
        cta_position=tag_cta_position(lines),
        cta_lines=_find_cta_line_numbers(lines),
        evidence_tags=tag_evidence(title + "\n" + desc),
    )


def tag_structure(title: str, lines: list[str]) -> str:
    """Return one of the STRUCTURE_PATTERNS keys, or `其他`."""
    head = (title + "\n" + "\n".join(lines[:3])).lower()
    body_len = len(lines)

    # 故事 needs first-person markers AND length >= 8
    if body_len >= 8 and any(m in head for m in ("我 ", "我的", "这几年", "后来", "直到")):
        for kw in STRUCTURE_PATTERNS["故事→转折→产品→记录"]:
            if kw in head:
                return "故事→转折→产品→记录"

    for tag, keywords in STRUCTURE_PATTERNS.items():
        if tag == "故事→转折→产品→记录":
            continue  # handled above
        for kw in keywords:
            if kw.lower() in head:
                return tag
    return "其他"


def tag_product_evidence_ratio(lines: list[str]) -> float:
    """Ratio of body lines that mention an FTE product OR carry an evidence tag."""
    if not lines:
        return 0.0
    hits = 0
    for line in lines:
        text = line.lower()
        if any(kw.lower() in text for kw in FTE_PRODUCT_KEYWORDS):
            hits += 1
            continue
        for tag_keywords in EVIDENCE_TAGS.values():
            if any(kw.lower() in text for kw in tag_keywords):
                hits += 1
                break
    return hits / len(lines)


def tag_fte_position(title: str, lines: list[str]) -> str:
    """Where the first FTE product mention appears."""
    if _mentions_fte(title) or any(_mentions_fte(line) for line in lines[:3]):
        return "开头"
    if not lines:
        return "未出现"

    first_mention = next((i for i, line in enumerate(lines) if _mentions_fte(line)), None)
    if first_mention is None:
        return "未出现"

    quartile = (first_mention + 1) / len(lines)
    if quartile <= 0.25:
        return "开头"
    if quartile <= 0.75:
        return "中段"
    return "结尾"


def tag_cta_position(lines: list[str]) -> str:
    """Where the CTA sits, plus a hard-sell flag if applicable."""
    if not lines:
        return "未出现"
    cta_indices = _find_cta_line_numbers(lines)
    if not cta_indices:
        return "未出现"
    if any(_is_hard_sell(lines[i - 1]) for i in cta_indices):
        if cta_indices[0] <= 3:
            return "开头硬CTA"
    if len(cta_indices) >= 3:
        return "多次重复"
    if cta_indices[0] <= 3:
        return "开头硬CTA"
    last_quartile_start = max(1, int(len(lines) * 0.75))
    if cta_indices[-1] >= last_quartile_start:
        return "结尾收口"
    return "中段引导"


def tag_evidence(text: str) -> list[str]:
    """All evidence tags that fire, in stable order."""
    found = []
    lower = text.lower()
    for tag, keywords in EVIDENCE_TAGS.items():
        for kw in keywords:
            if kw.lower() in lower:
                found.append(tag)
                break
    return found


# ---------- Internals ----------

_LINE_SPLIT_RE = re.compile(r"[\r\n]+")


def _split_lines(text: str) -> list[str]:
    if not text:
        return []
    return [line.strip() for line in _LINE_SPLIT_RE.split(text) if line.strip()]


def _mentions_fte(text: str) -> bool:
    if not text:
        return False
    return any(kw.lower() in text.lower() for kw in FTE_PRODUCT_KEYWORDS)


def _find_cta_line_numbers(lines: list[str]) -> list[int]:
    out: list[int] = []
    for i, line in enumerate(lines, start=1):
        if any(kw in line for kw in CTA_KEYWORDS):
            out.append(i)
    return out


def _is_hard_sell(line: str) -> bool:
    return any(kw in line for kw in CTR_CTA_HARDSELL)
