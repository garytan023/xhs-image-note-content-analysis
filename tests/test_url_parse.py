from scripts.url_parse import parse_xhs_url


def test_explore_url_with_xsec_token():
    url = (
        "https://www.xiaohongshu.com/explore/69cb8e060000000028009034"
        "?xsec_token=MBAOYAsQu50aFsxW6-XAPKDuQS-6_EiYX2nJUpBDxH8fo=&xsec_source=pc_pgyexport"
    )
    note_id, token = parse_xhs_url(url)
    assert note_id == "69cb8e060000000028009034"
    assert token.startswith("MBAOYAsQu50")


def test_empty_url_returns_empty():
    assert parse_xhs_url("") == ("", "")


def test_url_without_token():
    note_id, token = parse_xhs_url("https://www.xiaohongshu.com/explore/abc123def")
    assert note_id == "abc123def"
    assert token == ""
