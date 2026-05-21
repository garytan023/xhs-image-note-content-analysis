"""Playwright-based safe collector — pure simulation, no MCP dependency.

Inherited principles from the linkcheck-v5 project (`linkcheck/link_monitor_ultimate_v4.py`)
plus the `xhs-video-content-analysis` skill:

  - Persistent Chrome profile under the workspace (`.xhs_profile/`)
  - One-shot cookie injection from a saved `web_session` storage state
  - Random viewport / UA / inter-link delays / human-like warmup
  - Risk-signal detection (visible login modal, captcha, "请求过于频繁" text)
  - 4-strategy cover capture cascade:
      ① `__INITIAL_STATE__.note.imageList` metadata
      ② Main-carousel DOM extraction (`.swiper` scored by bullets×slides×imgs)
      ③ Video notes → yt-dlp `--write-all-thumbnails --cookies-from-browser chrome`
      ④ Container `element.screenshot()` final fallback
  - Image download via `page.context.request.get()` with Referer/Origin headers
    (reuses the logged-in cookie context — bypasses xhscdn 403)

This collector implements the `Collector` protocol so it can be swapped into
`xhs_image_evidence.py` via `--collector playwright-safe` (the new default).

Unlike `AgentReachCollector` which returns URLs only, this collector
**downloads images during the page visit** (because cookies + Referer are
required for xhscdn) and populates both `image_urls` AND `image_paths`.
Downstream `image_download.py` should skip re-downloading when `image_paths`
is already populated.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse, unquote

from .base import Collector, CollectionStatus, NoteDetail

# ── 配置常量 ───────────────────────────────────────────────────────

DEFAULT_PROFILE_DIRNAME = ".xhs_profile"
DEFAULT_LINKCHECK_STORAGE = Path(
    "/Users/garytan/Library/CloudStorage/OneDrive-insidemedia.net/"
    "GT Mac office/AI/linkcheck/xhs_v3_storage.json"
)

VIEWPORTS = [(1920, 1080), (1680, 1050), (1440, 900)]
USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
]

MAX_LINKS_PER_RUN = 25
MAX_COVERS_PER_NOTE = 10
LINK_INTERVAL = (25.0, 55.0)          # 链接之间随机停顿
PAGE_STABLE_WAIT = (12.0, 18.0)        # 加载完后静默观察
SCREENSHOT_WAIT = (3.0, 6.0)
HUMAN_WARMUP_WAIT = (4.0, 7.0)
YTDLP_TIMEOUT = 120

ALLOWED_DOMAINS = (
    "xiaohongshu.com", "xhscdn.com",
    "sns-img-bd.xhscdn.com", "sns-img-qn.xhscdn.com",
    "ci.xiaohongshu.com",
)
UNWANTED_KEYWORDS = (
    "avatar", "profile", "logo", "icon", "watermark", "badge",
    "placeholder", "default_avatar", "favicon", "xhslogo", "head",
)
RISK_TEXT_KEYWORDS = (
    "验证码", "安全验证", "访问过于频繁", "请求过于频繁",
    "操作过于频繁", "账号异常", "环境异常", "请稍后再试",
)
RISK_URL_KEYWORDS = ("passport", "verify_login", "captcha")

# ── 配置对象 ───────────────────────────────────────────────────────

@dataclass
class SafeCollectorConfig:
    profile_dir: Path
    images_root: Path                      # 图片落地根目录（每 note 一个子目录）
    cache_dir: Path | None = None          # raw 元数据 JSON 缓存
    cookies_storage: Path | None = DEFAULT_LINKCHECK_STORAGE
    ytdlp_enabled: bool = True             # 视频笔记是否调用 yt-dlp
    ytdlp_download_video: bool = False     # False = 只下封面缩略图；True = 同时下 .mp4
    ytdlp_cookies_from_browser: str = "chrome"
    risk_policy: str = "stop"              # "stop" | "skip" | "continue"
    max_covers: int = MAX_COVERS_PER_NOTE
    headless: bool = False                 # XHS 对 headless 检测较敏感，建议保持 False
    link_interval: tuple[float, float] = LINK_INTERVAL


# ── 文件名 / URL 工具 ─────────────────────────────────────────────

def _normalize_url(base_url: str, url: str) -> str:
    if not url:
        return ""
    url = str(url).strip()
    if url.startswith("data:") or url.startswith("blob:"):
        return ""
    if url.startswith("//"):
        url = "https:" + url
    elif not url.startswith(("http://", "https://")):
        if not base_url:
            return ""
        url = urljoin(base_url, url)
    elif url.startswith("http://"):
        url = "https://" + url[7:]
    try:
        p = urlparse(unquote(url))
        if not p.netloc:
            return ""
        path = re.sub(r"/+", "/", p.path) or "/"
        return urlunparse(("https", p.netloc, path, "", p.query, "")).split("#")[0]
    except Exception:
        return url


def _is_unwanted_src(src: str) -> bool:
    if not src:
        return True
    low = src.lower()
    if not any(d in low for d in ALLOWED_DOMAINS):
        return True
    return any(k in low for k in UNWANTED_KEYWORDS)


# ── JS payloads (carousel + metadata + risk) ─────────────────────────

_CAROUSEL_JS = r"""(maxCount) => {
    const uniq = (a) => { const s=new Set(),o=[]; for(const u of a){if(u && !s.has(u)){s.add(u);o.push(u);}} return o; };
    const pickAttr = (el, ...names) => { if(!el) return ''; for(const n of names){const v=el.getAttribute(n); if(v) return v;} return ''; };
    const getImgSrc = (img) => {
        if(!img) return '';
        return img.currentSrc || img.src || pickAttr(img,'src','data-src','data-original','data-origin','data-lazy-src');
    };
    const isVisible = (el) => !!(el && el.offsetParent !== null);

    const candidates = Array.from(document.querySelectorAll(
        '.swiper, [class*="swiper"], [class*="Swiper"], .carousel, [class*="carousel"], [class*="Carousel"]'
    ));
    const scored = candidates.map((el) => {
        const r = el.getBoundingClientRect();
        const imgs = el.querySelectorAll('img').length;
        const slides = el.querySelectorAll('.swiper-slide').length;
        const bullets = el.querySelectorAll('.swiper-pagination-bullet').length;
        const area = Math.max(0, r.width) * Math.max(0, r.height);
        const nearTop = r.top > -200 && r.top < 1400;
        const visible = isVisible(el) && r.width > 260 && r.height > 180 && imgs > 0 && nearTop;
        const score = (visible?1:0)*1e9 + bullets*1e7 + slides*1e6 + imgs*1e5 + area;
        return { el, score, bullets, slides };
    }).sort((a,b) => b.score - a.score);

    let urls = [];
    const carousel = scored[0];
    if (carousel && carousel.el) {
        const slides = Array.from(carousel.el.querySelectorAll('.swiper-slide'));
        const indexed = slides.map((s) => {
            const idx = parseInt(s.getAttribute('data-swiper-slide-index'), 10);
            return { idx, src: getImgSrc(s.querySelector('img')) };
        }).filter(x => x.src);
        if (indexed.some(x => !Number.isNaN(x.idx))) {
            const byIdx = new Map();
            for (const x of indexed) if (!Number.isNaN(x.idx) && !byIdx.has(x.idx)) byIdx.set(x.idx, x.src);
            urls = Array.from(byIdx.entries()).sort((a,b)=>a[0]-b[0]).map(e => e[1]);
        } else {
            urls = uniq(Array.from(carousel.el.querySelectorAll('img')).map(getImgSrc).filter(Boolean));
        }
        for (const el of carousel.el.querySelectorAll('[style*="background-image"]')) {
            try {
                const m = (getComputedStyle(el).backgroundImage || '').match(/url\(["']?(.*?)["']?\)/);
                if (m && m[1]) urls.push(m[1]);
            } catch(e){}
        }
        urls = uniq(urls);
    }
    if (!urls.length) {
        const imgs = Array.from(document.querySelectorAll(
            'img[src*="sns-img"], img[src*="xhscdn"], img[src*="xiaohongshu.com"]'
        )).map(img => ({ src: getImgSrc(img), rect: img.getBoundingClientRect(), vis: isVisible(img) }))
          .filter(x => x.src && x.vis && x.rect.top > -200 && x.rect.top < 1800 && x.rect.width > 160 && x.rect.height > 160)
          .sort((a,b) => a.rect.top - b.rect.top);
        urls = uniq(imgs.map(x => x.src));
    }
    return urls.slice(0, maxCount);
}"""

_METADATA_JS = r"""() => {
    const out = [];
    const meta = { title: '', desc: '', noteType: '', nickname: '', publishTime: '', tags: [] };
    const visit = (v) => {
        if (!v) return;
        if (Array.isArray(v)) { v.forEach(visit); return; }
        if (typeof v === 'object') {
            if (v.urlDefault) out.push(v.urlDefault);
            if (v.url && typeof v.url === 'string' && /xhscdn|xiaohongshu/.test(v.url)) out.push(v.url);
            for (const k of Object.keys(v)) {
                if (/image|cover|pic|firstFrame/i.test(k)) visit(v[k]);
            }
        }
    };
    let noteData = null;
    try {
        const s = window.__INITIAL_STATE__;
        if (s) {
            visit(s);
            // try to locate the note object for metadata
            const noteDetailMap = s?.note?.noteDetailMap;
            if (noteDetailMap) {
                const first = Object.values(noteDetailMap)[0];
                noteData = first?.note;
            }
        }
    } catch(e){}
    try {
        const el = document.querySelector('script#__NEXT_DATA__');
        if (el) visit(JSON.parse(el.textContent || '{}'));
    } catch(e){}
    if (noteData) {
        meta.title = noteData.title || '';
        meta.desc = noteData.desc || '';
        meta.noteType = noteData.type || '';
        meta.nickname = noteData?.user?.nickname || '';
        meta.publishTime = String(noteData.time || '');
        meta.tags = Array.isArray(noteData.tagList) ? noteData.tagList.map(t => t?.name).filter(Boolean) : [];
    }
    // 标题兜底从 document.title
    if (!meta.title) meta.title = (document.title || '').replace(/\s*-\s*小红书\s*$/, '');
    return { urls: Array.from(new Set(out)), meta };
}"""

_RISK_JS = r"""() => {
    const isReallyVisible = (el) => {
        if (!el || el.offsetParent === null) return false;
        const r = el.getBoundingClientRect();
        if (r.width < 100 || r.height < 100) return false;
        const s = getComputedStyle(el);
        if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) < 0.1) return false;
        return r.top >= -50 && r.top <= window.innerHeight;
    };
    const visibleSel = (sel) => {
        for (const el of document.querySelectorAll(sel)) if (isReallyVisible(el)) return true;
        return false;
    };
    const bodyHead = ((document.body && document.body.innerText) || '').slice(0, 800);
    return {
        url: location.href || '',
        title: document.title || '',
        bodyHead,
        hasVisibleCaptcha: visibleSel('.captcha, [class*="captcha"]'),
        hasVisibleLoginPopup: visibleSel('.login-modal, [class*="LoginModal"], [class*="login-container"]'),
        hasVisibleBlock: visibleSel('[class*="rate-limit"], [class*="too-many"], [class*="forbidden"]'),
    };
}"""


# ── 主 Collector ─────────────────────────────────────────────────

class PlaywrightSafeCollector(Collector):
    """Pure-simulation collector. One persistent browser context across the
    whole run — the caller should reuse a single instance for batch jobs.
    """

    name = "playwright-safe"

    def __init__(self, cfg: SafeCollectorConfig):
        self.cfg = cfg
        self.cfg.profile_dir.mkdir(parents=True, exist_ok=True)
        self.cfg.images_root.mkdir(parents=True, exist_ok=True)
        if self.cfg.cache_dir:
            self.cfg.cache_dir.mkdir(parents=True, exist_ok=True)
        self._pw = None
        self._ctx = None
        self._page = None
        self._last_fetch_at: float = 0.0

    # ── lifecycle ──────────────────────────────────────────────

    def health_check(self) -> tuple[bool, str]:
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except ImportError:
            return False, "playwright not installed; run `pip install playwright && playwright install chromium`"
        if self.cfg.ytdlp_enabled and shutil.which("yt-dlp") is None:
            return False, "yt-dlp not installed; either install or set ytdlp_enabled=False"
        return True, "ok"

    def _ensure_browser(self) -> None:
        if self._ctx is not None:
            return
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        vp = random.choice(VIEWPORTS)
        ua = random.choice(USER_AGENTS)
        self._ctx = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.cfg.profile_dir),
            headless=self.cfg.headless,
            viewport={"width": vp[0], "height": vp[1]},
            user_agent=ua,
            ignore_https_errors=True,
        )
        self._ctx.set_default_timeout(60000)
        # 注入 cookies（如果有）
        if self.cfg.cookies_storage and self.cfg.cookies_storage.exists():
            try:
                storage = json.loads(self.cfg.cookies_storage.read_text())
                cookies = storage.get("cookies", [])
                for c in cookies:
                    if "sameSite" in c and isinstance(c["sameSite"], str):
                        sm = c["sameSite"].lower()
                        c["sameSite"] = sm.capitalize() if sm in ("strict", "lax", "none") else "Lax"
                self._ctx.add_cookies(cookies)
            except Exception:
                pass
        self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()

    def close(self) -> None:
        try:
            if self._ctx:
                self._ctx.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._ctx = None
        self._page = None
        self._pw = None

    def __enter__(self):
        self._ensure_browser()
        return self

    def __exit__(self, *_exc):
        self.close()

    # ── per-link pacing ─────────────────────────────────────────

    def _wait_between_links(self) -> None:
        if self._last_fetch_at == 0.0:
            return
        delta = time.time() - self._last_fetch_at
        target = random.uniform(*self.cfg.link_interval)
        if delta < target:
            time.sleep(target - delta)

    # ── main fetch ────────────────────────────────────────────

    def fetch(self, note_id: str, xsec_token: str) -> NoteDetail:
        detail = NoteDetail(note_id=note_id, xsec_token=xsec_token)
        if not note_id:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = "empty note_id"
            return detail

        # 缓存命中？只看 image_paths 是否齐
        note_dir = self.cfg.images_root / note_id
        cache_path = self._cache_path_for(note_id)
        if cache_path and cache_path.exists() and note_dir.exists():
            try:
                payload = json.loads(cache_path.read_text(encoding="utf-8"))
                self._populate_detail_from_cache(detail, payload, note_dir)
                if detail.image_paths:
                    detail.status = CollectionStatus.OK
                    return detail
            except Exception:
                pass

        # 必须在节流内
        self._wait_between_links()
        try:
            self._ensure_browser()
        except Exception as exc:
            detail.status = CollectionStatus.MCP_OFFLINE
            detail.error = f"browser launch failed: {exc}"
            return detail

        url = self._build_note_url(note_id, xsec_token)
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            detail.status = CollectionStatus.NOT_FOUND
            detail.error = f"navigation: {exc}"
            self._last_fetch_at = time.time()
            return detail

        time.sleep(random.uniform(*PAGE_STABLE_WAIT))
        self._human_warmup()

        risk = self._detect_risk()
        if risk["risk"]:
            detail.status = CollectionStatus.AUTH_REQUIRED
            detail.error = f"risk signals: {risk['signals']}"
            self._snapshot_risk(note_id, risk)
            self._last_fetch_at = time.time()
            return detail

        self._ensure_media_loaded()
        time.sleep(random.uniform(*SCREENSHOT_WAIT))

        meta_payload = self._extract_metadata()
        detail.title = meta_payload.get("meta", {}).get("title", "")
        detail.desc = meta_payload.get("meta", {}).get("desc", "")
        detail.user_nickname = meta_payload.get("meta", {}).get("nickname", "")
        detail.publish_time = meta_payload.get("meta", {}).get("publishTime", "")
        detail.tag_list = meta_payload.get("meta", {}).get("tags", []) or []
        meta_note_type = meta_payload.get("meta", {}).get("noteType", "") or ""
        # XHS 内部 type=normal 表示图文; type=video 表示视频
        is_video_dom = self._page_has_video()
        detail.note_type = meta_note_type or ("video" if is_video_dom else "normal")

        # 抽 URL 候选
        metadata_urls = self._normalize_urls(meta_payload.get("urls", []))
        dom_urls = self._normalize_urls(self._extract_dom_image_urls())
        candidates = metadata_urls or dom_urls

        note_dir.mkdir(parents=True, exist_ok=True)

        downloaded: list[Path] = []
        if candidates:
            downloaded = self._download_candidates(candidates, note_dir)

        # 视频笔记走 yt-dlp 兜底
        if not downloaded and (is_video_dom or detail.note_type == "video"):
            yt = self._fetch_via_ytdlp(url, note_dir)
            if yt.get("thumb"):
                downloaded = [Path(yt["thumb"])]
                if yt.get("video"):
                    detail.error = ""  # success
            detail.note_type = "video"
            if yt.get("video"):
                # 把 video 路径也记下，作为额外字段（cache 里持久化）
                meta_payload.setdefault("meta", {})["video_path"] = str(yt["video"])

        detail.image_urls = candidates
        detail.image_paths = downloaded
        detail.cover_path = downloaded[0] if downloaded else None

        if downloaded:
            detail.status = CollectionStatus.OK
        else:
            detail.status = CollectionStatus.PARSE_ERROR
            detail.error = detail.error or "no candidates and yt-dlp fallback failed"

        # 缓存
        if cache_path:
            payload_to_cache = {
                **meta_payload,
                "image_urls": candidates,
                "image_paths": [str(p) for p in downloaded],
                "status": detail.status.value,
                "note_id": note_id,
                "xsec_token": xsec_token,
            }
            try:
                cache_path.write_text(json.dumps(payload_to_cache, ensure_ascii=False, indent=2), encoding="utf-8")
                detail.cache_path = cache_path
            except Exception:
                pass

        self._last_fetch_at = time.time()
        return detail

    # ── private helpers ────────────────────────────────────────

    def _build_note_url(self, note_id: str, xsec_token: str) -> str:
        base = f"https://www.xiaohongshu.com/explore/{note_id}"
        if xsec_token:
            return f"{base}?xsec_token={xsec_token}&xsec_source=pc_pgyexport"
        return base

    def _cache_path_for(self, note_id: str) -> Path | None:
        if not self.cfg.cache_dir or not note_id:
            return None
        return self.cfg.cache_dir / f"{note_id}.json"

    def _populate_detail_from_cache(self, detail: NoteDetail, payload: dict, note_dir: Path) -> None:
        meta = payload.get("meta", {}) or {}
        detail.title = meta.get("title", "") or detail.title
        detail.desc = meta.get("desc", "") or detail.desc
        detail.user_nickname = meta.get("nickname", "")
        detail.publish_time = meta.get("publishTime", "")
        detail.tag_list = meta.get("tags", []) or []
        detail.note_type = meta.get("noteType", "") or detail.note_type
        detail.image_urls = payload.get("image_urls", []) or []
        cached_paths = [Path(p) for p in payload.get("image_paths", []) if Path(p).exists()]
        if not cached_paths and note_dir.exists():
            cached_paths = sorted(
                p for p in note_dir.iterdir()
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            )
        detail.image_paths = cached_paths
        detail.cover_path = cached_paths[0] if cached_paths else None

    def _human_warmup(self) -> None:
        try:
            time.sleep(random.uniform(*HUMAN_WARMUP_WAIT))
            steps = random.randint(4, 7)
            for _ in range(steps):
                self._page.mouse.wheel(0, random.randint(120, 320))
                time.sleep(random.uniform(0.4, 1.0))
            time.sleep(random.uniform(0.8, 1.5))
            for _ in range(max(0, steps - 2)):
                self._page.mouse.wheel(0, -random.randint(120, 320))
                time.sleep(random.uniform(0.3, 0.8))
            for _ in range(3):
                self._page.mouse.move(random.randint(200, 1200), random.randint(150, 700))
                time.sleep(random.uniform(0.2, 0.5))
        except Exception:
            pass

    def _ensure_media_loaded(self) -> None:
        try:
            self._page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
            self._page.wait_for_timeout(800)
            self._page.evaluate("() => window.scrollTo(0, document.body.scrollHeight/2)")
            self._page.wait_for_timeout(400)
            self._page.evaluate("() => window.scrollTo(0, 0)")
            self._page.wait_for_timeout(300)
        except Exception:
            pass

    def _detect_risk(self) -> dict:
        try:
            data = self._page.evaluate(_RISK_JS)
        except Exception:
            return {"risk": False, "signals": []}
        signals: list[str] = []
        url_l = (data.get("url") or "").lower()
        text = (data.get("title") or "") + " " + (data.get("bodyHead") or "")
        for k in RISK_URL_KEYWORDS:
            if k in url_l:
                signals.append(f"url:{k}")
        for k in RISK_TEXT_KEYWORDS:
            if k in text:
                signals.append(f"text:{k}")
        if data.get("hasVisibleCaptcha"):
            signals.append("node:captcha")
        if data.get("hasVisibleLoginPopup"):
            signals.append("node:login-popup")
        if data.get("hasVisibleBlock"):
            signals.append("node:block")
        return {"risk": bool(signals), "signals": signals, "url": data.get("url", ""), "title": data.get("title", "")}

    def _snapshot_risk(self, note_id: str, info: dict) -> None:
        try:
            snap = self.cfg.images_root / f"_risk_{int(time.time())}_{note_id}.png"
            self._page.screenshot(path=str(snap), full_page=False)
        except Exception:
            pass

    def _page_has_video(self) -> bool:
        try:
            return bool(self._page.evaluate("() => !!document.querySelector('video')"))
        except Exception:
            return False

    def _extract_metadata(self) -> dict:
        try:
            return self._page.evaluate(_METADATA_JS) or {}
        except Exception:
            return {}

    def _extract_dom_image_urls(self) -> list[str]:
        try:
            return self._page.evaluate(_CAROUSEL_JS, self.cfg.max_covers) or []
        except Exception:
            return []

    def _normalize_urls(self, raw: list[str]) -> list[str]:
        out, seen = [], set()
        page_url = ""
        try:
            page_url = self._page.url
        except Exception:
            pass
        for u in raw:
            n = _normalize_url(page_url, u)
            if n and n not in seen and not _is_unwanted_src(n):
                seen.add(n)
                out.append(n)
        return out[: self.cfg.max_covers]

    # ── 下载 ────────────────────────────────────────────────────

    def _download_candidates(self, urls: list[str], dest_dir: Path) -> list[Path]:
        # 清旧 cover_*.png/jpg
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            for old in dest_dir.glob(f"cover_*{ext}"):
                try:
                    old.unlink()
                except Exception:
                    pass
        paths: list[Path] = []
        for u in urls[: self.cfg.max_covers]:
            idx = len(paths) + 1
            p = dest_dir / f"cover_{idx:02d}.png"
            if self._download_one(u, p):
                paths.append(p)
            if len(paths) >= self.cfg.max_covers:
                break
        return paths

    def _download_one(self, image_url: str, save_path: Path) -> bool:
        headers_list = [
            {
                "Referer": self._page.url,
                "Origin": "https://www.xiaohongshu.com",
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Sec-Fetch-Dest": "image",
                "Sec-Fetch-Mode": "no-cors",
                "Sec-Fetch-Site": "cross-site",
            },
            {
                "Referer": "https://www.xiaohongshu.com/",
                "Accept": "image/jpeg,image/png,image/webp,*/*;q=0.9",
                "Accept-Language": "zh-CN,zh;q=0.9",
            },
        ]
        for attempt in range(3):
            if attempt:
                time.sleep(min(math.pow(2, attempt), 10))
            for headers in headers_list:
                try:
                    resp = self._page.context.request.get(image_url, headers=headers, timeout=30000)
                    if not resp.ok:
                        continue
                    cl = resp.headers.get("content-length")
                    if cl and int(cl) > 10 * 1024 * 1024:
                        continue
                    save_path.write_bytes(resp.body())
                    if save_path.stat().st_size > 0 and self._finalize_image(save_path):
                        return True
                except Exception:
                    continue
        # JS fetch 兜底
        try:
            data = self._page.evaluate(
                r"""async (url) => {
                    try {
                        const r = await fetch(url, { credentials: 'include', mode: 'cors', cache: 'no-store' });
                        if (!r.ok) return null;
                        const b = await r.arrayBuffer();
                        return Array.from(new Uint8Array(b));
                    } catch (e) { return null; }
                }""",
                image_url,
            )
            if data:
                save_path.write_bytes(bytes(data))
                if self._finalize_image(save_path):
                    return True
        except Exception:
            pass
        if save_path.exists():
            try:
                save_path.unlink()
            except Exception:
                pass
        return False

    @staticmethod
    def _finalize_image(path: Path, min_w: int = 100, min_h: int = 100) -> bool:
        try:
            from PIL import Image as PILImage
            with PILImage.open(path) as img:
                img.load()
                if img.width < min_w or img.height < min_h:
                    return False
                if img.mode in ("RGBA", "LA", "P") and img.info.get("transparency") is not None:
                    out = img.convert("RGBA"); fmt = "PNG"
                else:
                    out = img.convert("RGB")
                    fmt = "JPEG" if path.stat().st_size > 2 * 1024 * 1024 else "PNG"
                out.save(path, format=fmt, quality=95, optimize=True)
                return True
        except Exception:
            return path.exists() and path.stat().st_size > 0

    # ── yt-dlp 视频笔记兜底 ────────────────────────────────────

    def _fetch_via_ytdlp(self, note_url: str, dest_dir: Path) -> dict:
        if not self.cfg.ytdlp_enabled:
            return {"thumb": None, "video": None}
        videos_dir = dest_dir / "videos"
        videos_dir.mkdir(parents=True, exist_ok=True)
        out_tmpl = videos_dir / "cover.%(ext)s"

        cmd = [
            "yt-dlp",
            "--cookies-from-browser", self.cfg.ytdlp_cookies_from_browser,
            "--no-playlist",
            "--write-info-json",
            "--write-all-thumbnails",
            "--ignore-no-formats-error",
            "--no-warnings",
            "-o", str(out_tmpl),
        ]
        if self.cfg.ytdlp_download_video:
            cmd.extend(["--merge-output-format", "mp4"])
        else:
            cmd.append("--skip-download")
        cmd.append(note_url)
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=YTDLP_TIMEOUT)
        except subprocess.TimeoutExpired:
            return {"thumb": None, "video": None}
        except FileNotFoundError:
            return {"thumb": None, "video": None}

        video = next(iter(sorted(videos_dir.glob("cover.mp4"))), None)
        thumbs = [
            p for p in videos_dir.iterdir()
            if p.is_file() and p.stem.startswith("cover")
            and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        ]
        chosen_thumb: Path | None = None
        if thumbs:
            biggest = max(thumbs, key=lambda x: x.stat().st_size)
            chosen_thumb = dest_dir / f"cover_video{biggest.suffix.lower()}"
            try:
                shutil.copy2(biggest, chosen_thumb)
            except Exception:
                chosen_thumb = biggest
            for t in thumbs:
                if t != biggest:
                    try:
                        t.unlink()
                    except Exception:
                        pass
        return {
            "thumb": str(chosen_thumb) if chosen_thumb else None,
            "video": str(video) if video else None,
        }
