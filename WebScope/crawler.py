from collections import deque
from urllib.parse import urljoin, urlparse, urldefrag, urlunparse
from urllib import robotparser
import ipaddress
import socket
import time
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
import requests
from bs4 import BeautifulSoup

USER_AGENT = "WebScope/1.0 (educational web crawler)"
MAX_HTML_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT = 15


def normalize_url(url):
    """Remove fragments and common URL noise; preserve query parameters."""
    url, _fragment = urldefrag(url.strip())
    parsed = urlparse(url)

    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None

    # Remove default ports and normalize scheme/host casing.
    scheme = parsed.scheme.lower()
    hostname = parsed.hostname.lower()
    try:
        port = parsed.port
    except ValueError:
        return None

    if (scheme == "https" and port == 443) or (scheme == "http" and port == 80):
        port = None

    netloc = hostname if port is None else f"{hostname}:{port}"
    path = parsed.path or "/"
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def validate_public_url(url):
    """Basic SSRF guard: allow only globally routable IP destinations."""
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("فقط آدرس‌های معتبر HTTP و HTTPS مجاز هستند.")

    if parsed.username or parsed.password:
        raise ValueError("آدرس‌هایی که نام کاربری یا رمز دارند مجاز نیستند.")

    host = parsed.hostname
    try:
        # Literal IP or DNS lookup.
        try:
            addresses = {str(ipaddress.ip_address(host))}
        except ValueError:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            addresses = {
                item[4][0]
                for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            }
    except (OSError, ValueError):
        raise ValueError("آدرس سایت قابل شناسایی نیست.")

    if not addresses:
        raise ValueError("آدرس سایت به IP تبدیل نشد.")

    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ValueError("دسترسی به آدرس‌های محلی و خصوصی مجاز نیست.")


def same_domain(url, base_hostname):
    parsed = urlparse(url)
    return (parsed.hostname or "").lower() == base_hostname.lower()

def parse_html(url, html, status_code, total_bytes, depth):
    soup = BeautifulSoup(html or "", "html.parser")

    title_tag = soup.find("title")
    title = title_tag.get_text(" ", strip=True) if title_tag else ""

    if not title:
        h1 = soup.find("h1")
        title = h1.get_text(" ", strip=True) if h1 else ""

    description = ""

    for tag in soup.find_all("meta"):
        name = (tag.get("name") or "").strip().lower()
        prop = (tag.get("property") or "").strip().lower()

        if name == "description" or prop == "og:description":
            description = (tag.get("content") or "").strip()
            if description:
                break

    base_tag = soup.find("base", href=True)
    base_url = url

    if base_tag:
        candidate = urljoin(url, base_tag.get("href", "").strip())
        parsed_base = urlparse(candidate)

        if (
            parsed_base.scheme in ("http", "https")
            and parsed_base.hostname
        ):
            base_url = candidate

    links = []
    seen_urls = set()

    for tag in soup.find_all("a", href=True):
        href = tag.get("href", "").strip()

        if not href:
            continue

        absolute = normalize_url(urljoin(base_url, href))

        if not absolute or absolute in seen_urls:
            continue

        parsed = urlparse(absolute)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            continue

        seen_urls.add(absolute)

        links.append({
            "text": tag.get_text(" ", strip=True) or "بدون متن",
            "url": absolute,
            "internal": same_domain(
                absolute,
                urlparse(url).hostname,
            ),
        })

    for element in soup([
        "script", "style", "noscript",
        "svg", "template", "iframe",
    ]):
        element.decompose()

    main_content = (
        soup.find("main")
        or soup.find("article")
        or soup.find("body")
        or soup
    )

    text = " ".join(main_content.get_text(" ", strip=True).split())

    body = soup.find("body")
    body_text = body.get_text(" ", strip=True) if body else ""

    h1_count = len(soup.find_all("h1"))
    heading_counts = {f"h{i}": len(soup.find_all(f"h{i}")) for i in range(1, 7)}
    canonical_tag = soup.find("link", rel=lambda value: value and "canonical" in value)
    canonical = urljoin(url, canonical_tag.get("href", "").strip()) if canonical_tag and canonical_tag.get("href") else None
    meta_robots = ""
    for meta_tag in soup.find_all("meta"):
        if (meta_tag.get("name") or "").strip().lower() == "robots":
            meta_robots = (meta_tag.get("content") or "").strip()
            break
    images_count = len(soup.find_all("img"))
    images_missing_alt = sum(1 for image in soup.find_all("img") if not (image.get("alt") or "").strip())

    diagnostics = {
        "html_chars": len(html or ""),
        "text_chars": len(text),
        "body_text_chars": len(body_text),
        "links_count": len(links),
        "has_title": bool(title),
        "has_description": bool(description),
        "possible_javascript_rendering": (
            len(text) < 100 and len(links) == 0
        ),
    }

    seo = {
        "title_present": bool(title_tag and title_tag.get_text(" ", strip=True)),
        "h1_count": h1_count,
        "heading_counts": heading_counts,
        "canonical": canonical,
        "meta_robots": meta_robots,
        "images_count": images_count,
        "images_missing_alt": images_missing_alt,
    }

    return {
        "url": url,
        "depth": depth,
        "status": status_code,
        "title": title or "عنوان ثبت نشده است",
        "description": (
            description or "توضیحاتی برای این صفحه ثبت نشده است."
        ),
        "text": text,
        "links": links,
        "bytes": total_bytes,
        "word_count": len(text.split()),
        "diagnostics": diagnostics,
        "seo": seo,
        "error": None,
    }

def fetch_html(url, session):
    """دریافت امن HTML با پشتیبانی از حداکثر ۵ تغییر مسیر."""
    validate_public_url(url)

    original_host = urlparse(url).hostname
    current_url = url

    for redirect_count in range(6):
        response = session.get(
            current_url,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
            stream=True,
            headers={"User-Agent": USER_AGENT},
        )

        try:
            # مدیریت تغییر مسیرهای HTTP
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")

                if not location:
                    raise ValueError(
                        "سرور تغییر مسیر داده اما هدر Location ندارد."
                    )

                if redirect_count >= 5:
                    raise ValueError("تعداد تغییر مسیرها از حد مجاز بیشتر است.")

                destination = urljoin(current_url, location)

                # مقصد هر تغییر مسیر باید معتبر و عمومی باشد.
                validate_public_url(destination)

                destination_host = urlparse(destination).hostname

                # اجازه نمی‌دهیم درخواست به دامنه دیگری منتقل شود.
                if destination_host != original_host:
                    raise ValueError(
                        "تغییر مسیر به دامنه‌ای متفاوت مجاز نیست."
                    )

                current_url = destination
                continue

            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type.lower():
                raise ValueError(
                    "پاسخ HTML نیست "
                    f"(Content-Type: {content_type or 'نامشخص'})."
                )

            chunks = []
            total_bytes = 0

            for chunk in response.iter_content(chunk_size=16384):
                if not chunk:
                    continue

                total_bytes += len(chunk)

                if total_bytes > MAX_HTML_BYTES:
                    raise ValueError("حجم HTML بیش از حد مجاز است.")

                chunks.append(chunk)

            raw_html = b"".join(chunks)

            if not raw_html:
                raise ValueError("سرور پاسخ HTML خالی برگرداند.")

            soup = BeautifulSoup(raw_html, "html.parser")

            return (
                response.status_code,
                total_bytes,
                str(soup),
                current_url,
            )

        finally:
            response.close()

    raise ValueError("دریافت صفحه پس از تغییر مسیرها ناموفق بود.")

def load_robots(start_url, session):
    """دریافت robots.txt با مدیریت امن تغییر مسیرها."""
    parsed = urlparse(start_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    parser = robotparser.RobotFileParser()
    parser.set_url(robots_url)

    current_url = robots_url
    visited_redirects = set()
    max_redirects = 5

    try:
        for _ in range(max_redirects + 1):
            current_url = normalize_url(current_url)

            if not current_url or current_url in visited_redirects:
                parser.parse(["User-agent: *", "Disallow: /"])
                return parser, "حلقه تغییر مسیر در robots.txt شناسایی شد."

            visited_redirects.add(current_url)

            validate_public_url(current_url)

            response = session.get(
                current_url,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                headers={"User-Agent": USER_AGENT},
            )

            try:
                if 300 <= response.status_code < 400:
                    location = response.headers.get("Location")

                    if not location:
                        parser.parse(["User-agent: *", "Disallow: /"])
                        return parser, "robots.txt تغییر مسیر نامعتبر دارد."

                    destination = normalize_url(
                        urljoin(current_url, location)
                    )

                    if not destination:
                        parser.parse(["User-agent: *", "Disallow: /"])
                        return parser, "آدرس مقصد robots.txt معتبر نیست."

                    destination_host = (
                        urlparse(destination).hostname or ""
                    ).lower()

                    original_host = (parsed.hostname or "").lower()

                    if destination_host != original_host:
                        parser.parse(["User-agent: *", "Disallow: /"])
                        return parser, (
                            "robots.txt به میزبان دیگری هدایت می‌شود؛ "
                            "برای ایمنی خزیدن متوقف شد."
                        )

                    current_url = destination
                    continue

                if response.status_code == 404:
                    parser.parse(["User-agent: *", "Allow: /"])
                    return parser, None

                response.raise_for_status()
                parser.parse(response.text.splitlines())
                return parser, None

            finally:
                response.close()

        parser.parse(["User-agent: *", "Disallow: /"])
        return parser, (
            "تعداد تغییر مسیرهای robots.txt بیش از حد مجاز است."
        )

    except (
        requests.exceptions.RequestException,
        ValueError,
        OSError,
    ) as exc:
        parser.parse(["User-agent: *", "Disallow: /"])
        return parser, f"دریافت امن robots.txt ناموفق بود: {exc}"
    except (requests.exceptions.RequestException, ValueError, OSError) as exc:
        parser.parse(["User-agent: *", "Disallow: /"])
        return parser, f"دریافت امن robots.txt ناموفق بود: {exc}"


def crawl_site(
    start_url,
    max_pages=20,
    max_depth=2,
    delay_seconds=1.0,
    progress_callback=None,
    page_callback=None,
):
    """خزیدن مرحله‌ای در سایت با آمار، گزارش خطا و رعایت robots.txt."""

    start_url = normalize_url(
        start_url if "://" in start_url else "https://" + start_url
    )

    if not start_url:
        raise ValueError("آدرس شروع معتبر نیست.")

    validate_public_url(start_url)

    base_hostname = (urlparse(start_url).hostname or "").lower()
    if not base_hostname:
        raise ValueError("نام میزبان آدرس شروع معتبر نیست.")

    max_pages = max(1, int(max_pages))
    max_depth = max(0, int(max_depth))
    delay_seconds = max(0.0, float(delay_seconds))

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    queue = deque([(start_url, 0)])
    queued = {start_url}
    visited = set()

    pages = []
    links_found = []
    errors = []
    debug_log = []

    stats = {
        "pages_attempted": 0,
        "pages_ok": 0,
        "pages_failed": 0,
        "links_total": 0,
        "links_internal": 0,
        "links_external": 0,
        "links_queued": 0,
        "links_duplicate": 0,
        "links_blocked_by_robots": 0,
        "links_skipped_by_depth": 0,
        "urls_skipped": 0,
    }

    def log(message):
        debug_log.append(message)
        print(f"[WebScope] {message}")

    def notify_page(page):
        if page_callback:
            page_callback(page)

    robots_warning = None
    robots = None

    try:
        robots, robots_warning = load_robots(start_url, session)

        if robots_warning:
            errors.append({
                "url": start_url,
                "error": robots_warning,
            })
            log(f"هشدار robots.txt: {robots_warning}")

        while queue and stats["pages_attempted"] < max_pages:
            url, depth = queue.popleft()

            if url in visited:
                stats["urls_skipped"] += 1
                continue

            visited.add(url)

            if not same_domain(url, base_hostname):
                stats["urls_skipped"] += 1
                log(f"رد آدرس خارج از hostname: {url}")
                continue

            log(f"شروع صفحه: {url} | عمق: {depth}")

            try:
                validate_public_url(url)

                if not robots.can_fetch(USER_AGENT, url):
                    stats["links_blocked_by_robots"] += 1
                    log(f"مسدودشده توسط robots.txt: {url}")
                    continue

                status, byte_count, html, final_url = fetch_html(url, session)

                page = parse_html(
                    final_url,
                    html,
                    status,
                    byte_count,
                    depth,
                )
                page["requested_url"] = url

                page.setdefault("links", [])
                page.setdefault("error", None)

                pages.append(page)
                stats["pages_attempted"] += 1

                if page.get("error") or page.get("status") is None:
                    stats["pages_failed"] += 1
                    errors.append({
                        "url": url,
                        "error": page.get("error") or "وضعیت پاسخ نامشخص است.",
                    })
                else:
                    stats["pages_ok"] += 1

                page_links = page["links"]
                stats["links_total"] += len(page_links)

                internal_links = []
                seen_on_page = set()

                for link in page_links:
                    target = normalize_url(link.get("url", ""))

                    if not target:
                        continue

                    if target in seen_on_page:
                        stats["links_duplicate"] += 1
                        continue

                    seen_on_page.add(target)

                    links_found.append({
                        "source_url": url,
                        **link,
                    })

                    if same_domain(target, base_hostname):
                        internal_links.append(target)
                        stats["links_internal"] += 1
                    else:
                        stats["links_external"] += 1

                log(
                    f"نتیجه صفحه: status={page.get('status')} | "
                    f"لینک داخلی={len(internal_links)} | "
                    f"کل لینک‌ها={len(page_links)}"
                )

                if depth >= max_depth and internal_links:
                    stats["links_skipped_by_depth"] += len(internal_links)
                    log(
                        f"محدودیت عمق: {len(internal_links)} "
                        "لینک داخلی وارد صف نشد."
                    )

                elif depth < max_depth:
                    for target in internal_links:
                        if target in queued or target in visited:
                            stats["links_duplicate"] += 1
                            continue

                        if not robots.can_fetch(USER_AGENT, target):
                            stats["links_blocked_by_robots"] += 1
                            log(f"لینک مجاز نیست: {target}")
                            continue

                        queued.add(target)
                        queue.append((target, depth + 1))
                        stats["links_queued"] += 1

                log(
                    f"صف انتظار: {len(queue)} | "
                    f"صفحات پردازش‌شده: {stats['pages_attempted']}"
                )

                notify_page(page)

            except (
                requests.exceptions.RequestException,
                ValueError,
                OSError,
            ) as exc:
                error_message = str(exc)

                page = {
                    "url": url,
                    "depth": depth,
                    "status": None,
                    "title": "",
                    "description": "",
                    "text": "",
                    "links": [],
                    "bytes": 0,
                    "word_count": 0,
                    "error": error_message,
                }

                pages.append(page)
                stats["pages_attempted"] += 1
                stats["pages_failed"] += 1

                errors.append({
                    "url": url,
                    "error": error_message,
                })

                log(f"خطا در دریافت {url}: {error_message}")
                notify_page(page)

            if progress_callback:
                progress_callback(
                    stats["pages_attempted"],
                    max_pages,
                    url,
                )

            if queue and delay_seconds > 0:
                time.sleep(delay_seconds)

    finally:
        session.close()

    log(
        f"پایان خزیدن: موفق={stats['pages_ok']} | "
        f"ناموفق={stats['pages_failed']} | "
        f"در صف={len(queue)}"
    )

    return {
        "start_url": start_url,
        "pages": pages,
        "links": links_found,
        "errors": errors,
        "pages_seen": len(pages),
        "pages_ok": stats["pages_ok"],
        "pages_failed": stats["pages_failed"],
        "robots_warning": robots_warning,
        "stats": stats,
        "debug_log": debug_log,
        "queue_remaining": len(queue),
        "crawl_completed": len(queue) == 0,
    }
