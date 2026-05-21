"""Unit tests for PlaywrightSafeCollector pure-function helpers.

Full integration is tested manually via the FTE project — these tests cover
only what can be exercised without a live browser.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.collectors.playwright_safe import (
    PlaywrightSafeCollector,
    SafeCollectorConfig,
    _is_unwanted_src,
    _normalize_url,
)


# ── URL normalization ─────────────────────────────────────────────


def test_normalize_protocol_relative_url():
    assert _normalize_url("https://www.xiaohongshu.com/explore/abc",
                          "//sns-img-bd.xhscdn.com/foo.jpg") == \
        "https://sns-img-bd.xhscdn.com/foo.jpg"


def test_normalize_http_upgrades_to_https():
    assert _normalize_url("", "http://sns-img-bd.xhscdn.com/foo.jpg") == \
        "https://sns-img-bd.xhscdn.com/foo.jpg"


def test_normalize_data_uri_returns_empty():
    assert _normalize_url("https://x.com", "data:image/jpeg;base64,xxx") == ""


def test_normalize_blob_uri_returns_empty():
    assert _normalize_url("https://x.com", "blob:https://x.com/abc") == ""


def test_normalize_strips_fragment():
    out = _normalize_url("https://www.xiaohongshu.com/", "https://xhscdn.com/a.jpg#ignore")
    assert "#" not in out


def test_normalize_relative_url():
    out = _normalize_url("https://www.xiaohongshu.com/explore/abc", "/foo/bar.jpg")
    assert out == "https://www.xiaohongshu.com/foo/bar.jpg"


# ── unwanted-src filter ───────────────────────────────────────────


def test_unwanted_filters_avatars():
    assert _is_unwanted_src("https://sns-avatar-qc.xhscdn.com/avatar/abc.jpg") is True


def test_unwanted_filters_logos():
    assert _is_unwanted_src("https://www.xiaohongshu.com/xhslogo.png") is True


def test_unwanted_allows_main_content_image():
    assert _is_unwanted_src("https://sns-img-bd.xhscdn.com/1040g00831abc?imageView2/2/w/1080/q/75") is False


def test_unwanted_blocks_non_xhs_domain():
    assert _is_unwanted_src("https://example.com/foo.jpg") is True


# ── collector instantiation ───────────────────────────────────────


def test_collector_health_check_signals_missing_playwright_clearly(tmp_path):
    """If playwright is absent, health_check must return a clear remediation hint
    instead of crashing at fetch time."""
    cfg = SafeCollectorConfig(
        profile_dir=tmp_path / "profile",
        images_root=tmp_path / "images",
        ytdlp_enabled=False,
    )
    c = PlaywrightSafeCollector(cfg)
    ok, msg = c.health_check()
    try:
        import playwright  # noqa: F401
        # In an env where Playwright is installed, health_check must return ok.
        assert ok is True, f"expected ok, got msg={msg!r}"
    except ImportError:
        # In an env without Playwright, the error message must tell the user how
        # to fix it — never silently pass.
        assert ok is False
        assert "playwright" in msg.lower()
        assert "install" in msg.lower()


def test_collector_name():
    assert PlaywrightSafeCollector.name == "playwright-safe"


def test_collector_build_note_url(tmp_path):
    cfg = SafeCollectorConfig(profile_dir=tmp_path / "p", images_root=tmp_path / "i")
    c = PlaywrightSafeCollector(cfg)
    url = c._build_note_url("abc123", "tok456")
    assert "/explore/abc123" in url
    assert "xsec_token=tok456" in url


def test_collector_build_note_url_no_token(tmp_path):
    cfg = SafeCollectorConfig(profile_dir=tmp_path / "p", images_root=tmp_path / "i")
    c = PlaywrightSafeCollector(cfg)
    url = c._build_note_url("abc123", "")
    assert url == "https://www.xiaohongshu.com/explore/abc123"
