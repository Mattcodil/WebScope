"""خزنده BFS محدود به یک سایت، با رعایت robots.txt."""
import time
from collections import deque
from urllib import robotparser
from urllib.parse import urldefrag, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from security import (
    REDIRECT_CODES, USER_AGENT, make_session, read_limited, safe_get, validate_public_url,
)

MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_ROBOTS_BYTES = 512 * 1024
MAX_REDIRECTS = 5
MAX_LINKS_PER_PAGE = 500
MAX_TEXT_CHARS = 100_000
MAX_CRAWL_DELAY = 10


def normalize_url(url):
    """حذف fragment و پورت پیش‌فرض؛ برای آدرس نامعتبر None."""
    try:
        url, _ = urldefrag((url or "").strip())
        parsed = urlparse(url)
        scheme, port = parsed.scheme.lower(), parsed.port
    except ValueError:
        return None
    if scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if (scheme, port) in (("https", 443), ("http", 80)):
        port = None
    netloc = host if port is None else f"{host}:{port}"
    return urlunparse((scheme, netloc, parsed.path or "/", "", parsed.query, ""))


def site_key(url):
    """example.com و www.example.com یک سایت حساب می‌شوند."""
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def parse_html(url, html, status_code, total_bytes, depth, encoding=None):
    if isinstance(html, bytes):
        soup = BeautifulSoup(html, "html.parser", from_encoding=encoding)
    else:
        soup = BeautifulSoup(html or "", "html.parser")

    title_tag = soup.find("title")
    title_text = title_tag.get_text(" ", strip=True) if title_tag else ""
    title = title_text
    if not title and soup.find("h1"):
        title = soup.find("h1").get_text(" ", strip=True)

    metas = {}
    for tag in soup.find_all("meta"):
        key = (tag.get("name") or tag.get("property") or "").strip().lower()
        content = (tag.get("content") or "").strip()
        if key and content:
            metas.setdefault(key, content)
    description = metas.get("description") or metas.get("og:description") or ""

    base_url = url
    base_tag = soup.find("base", href=True)
    if base_tag:
        base_url = normalize_url(_join(url, base_tag["href"])) or url

    links, seen = [], set()
    for tag in soup.find_all("a", href=True):
        href = tag["href"].strip()
        absolute = normalize_url(_join(base_url, href)) if href else None
        if not absolute or absolute in seen or len(links) >= MAX_LINKS_PER_PAGE:
            continue
        seen.add(absolute)
        links.append({
            "text": (tag.get_text(" ", strip=True) or "بدون متن")[:200],
            "url": absolute,
            "internal": site_key(absolute) == site_key(url),
        })

    canonical_tag = soup.find("link", rel=lambda v: v and "canonical" in v.lower())
    canonical = None
    if canonical_tag and canonical_tag.get("href"):
        canonical = _join(url, canonical_tag["href"]) or None
    images = soup.find_all("img")
    html_tag = soup.find("html")
    seo = {
        "title_present": bool(title_text),
        "h1_count": len(soup.find_all("h1")),
        "canonical": canonical or "",
        "meta_robots": metas.get("robots", ""),
        "viewport": bool(metas.get("viewport")),
        "lang": (html_tag.get("lang") or "") if html_tag else "",
        "images_count": len(images),
        # alt="" برای تصاویر تزئینی درست است؛ فقط نبودن alt خطاست.
        "images_missing_alt": sum(1 for image in images if image.get("alt") is None),
    }

    for element in soup(["script", "style", "noscript", "svg", "template", "iframe"]):
        element.decompose()
    main = soup.find("main") or soup.find("article") or soup.find("body") or soup
    text = " ".join(main.get_text(" ", strip=True).split())

    return {
        "url": url,
        "depth": depth,
        "status": status_code,
        "title": title[:300],
        "description": description[:500],
        "text": text[:MAX_TEXT_CHARS],
        "links": links,
        "bytes": total_bytes,
        "word_count": len(text.split()),
        "seo": seo,
        "error": None,
    }


def _join(base, href):
    try:
        return urljoin(base, href.strip())
    except ValueError:
        return ""


def fetch_html(url, session, allowed=None):
    """دریافت HTML. خروجی: (وضعیت، حجم، بایت‌ها، encoding، آدرس نهایی)."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        with safe_get(session, current) as response:
            if response.status_code in REDIRECT_CODES:
                location = response.headers.get("Location")
                if not location:
                    raise ValueError("سرور تغییر مسیر داده اما هدر Location ندارد.")
                destination = normalize_url(_join(current, location))
                if not destination:
                    raise ValueError("مقصد تغییر مسیر معتبر نیست.")
                if site_key(destination) != site_key(url):
                    raise ValueError("تغییر مسیر به دامنه‌ای متفاوت مجاز نیست.")
                if allowed and not allowed(destination):
                    raise ValueError("مقصد تغییر مسیر در robots.txt مسدود است.")
                current = destination
                continue
            if response.status_code >= 400:
                raise ValueError(f"سرور خطای HTTP {response.status_code} برگرداند.")
            content_type = response.headers.get("Content-Type", "")
            if "html" not in content_type.lower():
                raise ValueError(f"پاسخ HTML نیست (Content-Type: {content_type[:80] or 'نامشخص'}).")
            raw = read_limited(response, MAX_HTML_BYTES)
            if not raw:
                raise ValueError("سرور پاسخ HTML خالی برگرداند.")
            charset = "charset=" in content_type.lower()
            return response.status_code, len(raw), raw, response.encoding if charset else None, current
    raise ValueError("تعداد تغییر مسیرها از حد مجاز بیشتر است.")


def load_robots(start_url, session):
    """robots.txt را می‌خواند. خروجی: (parser، هشدار یا None)."""
    parsed = urlparse(start_url)
    current = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = robotparser.RobotFileParser(current)

    def deny(reason):
        parser.parse(["User-agent: *", "Disallow: /"])
        return parser, reason

    try:
        for _ in range(MAX_REDIRECTS + 1):
            with safe_get(session, current) as response:
                status = response.status_code
                if status in REDIRECT_CODES:
                    destination = normalize_url(_join(current, response.headers.get("Location") or ""))
                    if not destination or site_key(destination) != site_key(start_url):
                        return deny("robots.txt تغییر مسیر نامعتبر دارد؛ خزیدن متوقف شد.")
                    current = destination
                    continue
                if status in (401, 403, 429) or status >= 500:
                    return deny(f"دسترسی به robots.txt ممکن نیست (HTTP {status})؛ خزیدن متوقف شد.")
                if status >= 400:  # فایل وجود ندارد
                    parser.parse([])
                    return parser, None
                raw = read_limited(response, MAX_ROBOTS_BYTES)
                parser.parse(raw.decode("utf-8-sig", errors="replace").splitlines())
                return parser, None
        return deny("تغییر مسیرهای robots.txt بیش از حد است.")
    except (requests.RequestException, ValueError, OSError) as exc:
        return deny(f"دریافت robots.txt ناموفق بود: {exc}")


def crawl_site(start_url, max_pages=20, max_depth=2, delay_seconds=1.0,
               progress_callback=None, page_callback=None):
    start_url = (start_url or "").strip()
    start_url = normalize_url(start_url if "://" in start_url else "https://" + start_url)
    if not start_url:
        raise ValueError("آدرس شروع معتبر نیست.")
    validate_public_url(start_url)

    max_pages, max_depth = max(1, int(max_pages)), max(0, int(max_depth))
    delay = max(0.0, float(delay_seconds))
    session = make_session()
    robots_cache, warnings, log = {}, [], []

    def robots_for(url):
        parsed = urlparse(url)
        origin = (parsed.scheme, parsed.netloc)
        if origin not in robots_cache:
            parser, warning = load_robots(url, session)
            robots_cache[origin] = parser
            if warning:
                warnings.append(warning)
                log.append(warning)
        return robots_cache[origin]

    def allowed(url):
        return robots_for(url).can_fetch(USER_AGENT, url)

    queue, queued = deque([(start_url, 0)]), {start_url}
    done_urls, pages, links = set(), [], []
    ok = failed = blocked = 0

    try:
        while queue and len(pages) < max_pages:
            url, depth = queue.popleft()
            if url in done_urls:
                continue
            if not allowed(url):
                blocked += 1
                log.append(f"مسدود توسط robots.txt: {url}")
                continue
            if pages and delay:
                time.sleep(delay)
            try:
                status, size, raw, encoding, final = fetch_html(url, session, allowed)
                done_urls.add(url)
                if final != url and final in done_urls:
                    continue  # دو آدرس که به یک صفحه می‌رسند
                done_urls.add(final)
                page = parse_html(final, raw, status, size, depth, encoding)
                ok += 1
                log.append(f"{status} | عمق {depth} | {final}")
                links.extend({"source_url": final, **link} for link in page["links"])
                if depth < max_depth:
                    for link in page["links"]:
                        target = link["url"]
                        if link["internal"] and target not in queued and target not in done_urls:
                            queued.add(target)
                            queue.append((target, depth + 1))
            except (requests.RequestException, ValueError, OSError) as exc:
                done_urls.add(url)
                failed += 1
                page = {"url": url, "depth": depth, "status": None, "title": "", "description": "",
                        "text": "", "links": [], "bytes": 0, "word_count": 0, "seo": {},
                        "error": str(exc)[:500]}
                log.append(f"خطا | {url} | {page['error']}")

            pages.append(page)
            if page_callback:
                page_callback(page)
            if progress_callback:
                progress_callback(len(pages), max_pages, url)

            if len(pages) == 1:
                crawl_delay = robots_for(url).crawl_delay(USER_AGENT)
                if crawl_delay:
                    delay = max(delay, min(float(crawl_delay), MAX_CRAWL_DELAY))
    finally:
        session.close()

    if blocked and not pages:
        warnings.append("robots.txt اجازه خزیدن این آدرس را نمی‌دهد.")
    return {
        "start_url": start_url, "pages": pages, "links": links,
        "pages_seen": len(pages), "pages_ok": ok, "pages_failed": failed,
        "blocked": blocked, "warnings": warnings, "debug_log": log,
        "queue_remaining": len(queue), "crawl_completed": not queue,
    }
