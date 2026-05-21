"""Fuzzy column-name resolver for FTE-style workbooks.

Source workbooks differ between weeks (累计 vs Cumulative, T7 vs 7日, CTR vs CTR%).
This module maps source column headers to a stable canonical name set so
the rest of the pipeline can speak one vocabulary.
"""

from __future__ import annotations

from dataclasses import dataclass


CANON_FIELDS = (
    "kol",
    "category",
    "subcategory",
    "pain_point",
    "cover",
    "publish_date",
    "url",
    "spend_pct",
    "spend",
    "ctr",
    "cpc",
    "jd_cpuv_cum",
    "jd_uv_cum",
    "jd_cpuv_t7",
    "jd_uv_t7",
    "tm_cpuv_cum",
    "tm_uv_cum",
    "tm_cpuv_t7",
    "tm_uv_t7",
)


_ALIASES: dict[str, tuple[str, ...]] = {
    "kol":            ("kol name", "kol", "达人", "博主"),
    "category":       ("内容分类", "类别", "category"),
    "subcategory":    ("内容细分", "细分", "subcategory"),
    "pain_point":     ("痛点场景", "场景痛点", "痛点"),
    "cover":          ("封面", "封面形式", "cover"),
    "publish_date":   ("上线时间", "上线日期", "发布时间", "publish date"),
    "url":            ("链接", "笔记链接", "url", "转链接"),
    "spend_pct":      ("消费%", "消费占比", "spend%"),
    "spend":          ("消费", "消耗", "spend"),
    "ctr":            ("ctr", "ctr%", "点击率"),
    "cpc":            ("cpc", "单次点击成本"),
    "jd_cpuv_cum":    ("jd cpuv累计", "jd cpuv 累计", "jd cumulative cpuv"),
    "jd_uv_cum":      ("jd uv%累计", "jd uv% 累计", "jd cumulative uv%"),
    "jd_cpuv_t7":     ("jd cpuv t7", "jd cpuv 7日", "jd cpuv7"),
    "jd_uv_t7":       ("jd uv% t7", "jd uv% 7日", "jd uv7"),
    "tm_cpuv_cum":    ("tm cpuv累计", "tm cpuv 累计", "tm cumulative cpuv"),
    "tm_uv_cum":      ("tm uv%累计", "tm uv% 累计", "tm cumulative uv%"),
    "tm_cpuv_t7":     ("tm cpuv t7", "tm cpuv 7日", "tm cpuv7"),
    "tm_uv_t7":       ("tm uv% t7", "tm uv% 7日", "tm uv7"),
}


@dataclass
class ColumnMap:
    """canonical_field -> source_header (or None when missing)."""

    mapping: dict[str, str | None]

    def __getitem__(self, key: str) -> str | None:
        return self.mapping.get(key)

    def required_missing(self) -> list[str]:
        """Return canonical fields without which we cannot run."""
        return [field for field in ("url",) if not self.mapping.get(field)]


def resolve_columns(source_headers: list[str]) -> ColumnMap:
    """Map source headers to canonical fields."""
    by_norm = {_normalize(h): h for h in source_headers if h}
    mapping: dict[str, str | None] = {}
    for canon, aliases in _ALIASES.items():
        mapping[canon] = None
        for alias in aliases:
            key = _normalize(alias)
            if key in by_norm:
                mapping[canon] = by_norm[key]
                break
    return ColumnMap(mapping=mapping)


def _normalize(value: str) -> str:
    return (
        str(value)
        .strip()
        .lower()
        .replace(" ", "")
        .replace("　", "")
        .replace("　", "")
    )
