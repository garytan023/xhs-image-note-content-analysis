from scripts.features import (
    extract_features,
    tag_cta_position,
    tag_evidence,
    tag_fte_position,
    tag_structure,
)


def test_structure_problem_solution():
    title = "干皮精华怎么选不踩坑"
    lines = ["最近后台问的最多就是怎么选精华", "我整理了三条标准", "亲测三个月分享真实感受"]
    assert tag_structure(title, lines) == "问题→方案→证据→产品"


def test_structure_scene_pain():
    assert tag_structure("出差三天皮肤崩了", ["飞机干燥环境", "皮肤暗沉缺水", "FTE 救急"]) == "场景→痛点→产品→效果"


def test_structure_collection():
    assert tag_structure("30+ 必入精华合集", ["五款精华横评", "维度一: 肤感", "维度二: 持久度"]) == "合集→对比→推荐→种草"


def test_structure_story_requires_length():
    long_body = ["这几年我用了很多精华"] * 9 + ["最后留下的还是 SK-II"]
    assert tag_structure("这几年我的护肤本命", long_body) == "故事→转折→产品→记录"


def test_structure_tutorial():
    assert tag_structure("早晚护肤步骤", ["第一步 洁面", "第二步 神仙水", "第三步 精华"]) == "教程→步骤→产品→收尾"


def test_structure_unknown():
    assert tag_structure("一些日常", ["今天天气真好"]) == "其他"


def test_fte_position_opening():
    assert tag_fte_position("SK-II 神仙水真好用", ["开头就讲产品"]) == "开头"


def test_fte_position_middle():
    lines = ["场景描述"] * 4 + ["神仙水 出场", "继续聊"] * 2
    assert tag_fte_position("生活记录", lines) == "中段"


def test_fte_position_ending():
    lines = ["场景"] * 10 + ["最后一行提到 SK-II"]
    assert tag_fte_position("生活", lines) == "结尾"


def test_fte_position_missing():
    assert tag_fte_position("生活记录", ["完全没提产品"]) == "未出现"


def test_cta_position_opening_hard_sell():
    assert tag_cta_position(["链接已挂在评论区", "正文"]) == "开头硬CTA"


def test_cta_position_ending():
    lines = ["内容"] * 8 + ["最后戳链接入手"]
    assert tag_cta_position(lines) == "结尾收口"


def test_cta_position_none():
    assert tag_cta_position(["完全没有 CTA"]) == "未出现"


def test_evidence_multi_tag():
    text = "我亲测用了 28 天,皮肤前后对比明显,含 PITERA 成分"
    tags = tag_evidence(text)
    assert "真人" in tags
    assert "数据" in tags
    assert "前后对比" in tags
    assert "成分" in tags


def test_extract_features_end_to_end():
    feat = extract_features(
        title="干皮精华怎么选",
        desc="最近被问怎么选精华\n我用了 3 个月 PITERA\n前后对比明显\n戳链接入手",
        image_count=4,
    )
    assert feat.title == "干皮精华怎么选"
    assert feat.body_line_count == 4
    assert feat.image_count == 4
    assert feat.structure_tag == "问题→方案→证据→产品"
    assert "成分" in feat.evidence_tags
