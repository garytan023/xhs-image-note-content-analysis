"""Column-name resolver tests."""

from scripts.columns import resolve_columns


def test_basic_canonical_mapping():
    headers = [
        "KOL Name", "内容分类", "内容细分", "痛点场景", "封面",
        "上线时间", "链接", "消费%", "消费", "CTR", "CPC",
        "JD CPUV累计", "JD UV%累计", "JD CPUV T7", "JD UV% T7",
        "TM CPUV累计", "TM UV%累计", "TM CPUV T7", "TM UV% T7",
    ]
    column_map = resolve_columns(headers)
    assert column_map["kol"] == "KOL Name"
    assert column_map["category"] == "内容分类"
    assert column_map["subcategory"] == "内容细分"
    assert column_map["pain_point"] == "痛点场景"
    assert column_map["cover"] == "封面"
    assert column_map["url"] == "链接"
    assert column_map["ctr"] == "CTR"
    assert column_map["jd_cpuv_t7"] == "JD CPUV T7"
    assert column_map["tm_uv_t7"] == "TM UV% T7"
    assert column_map["jd_uv_cum"] == "JD UV%累计"
    assert column_map.required_missing() == []


def test_url_alias_with_zhuanlianjie():
    column_map = resolve_columns(["转链接", "CTR"])
    assert column_map["url"] == "转链接"


def test_missing_url_is_required():
    column_map = resolve_columns(["KOL", "CTR"])
    assert column_map.required_missing() == ["url"]
