"""SEO and security-header checks for WebScope."""
from urllib.parse import urljoin, urlparse
import requests

from crawler import validate_public_url, USER_AGENT, REQUEST_TIMEOUT


def analyze_seo(page):
    """Return actionable SEO checks for one crawled page."""
    title = (page.get("title") or "").strip()
    if title == "عنوان ثبت نشده است":
        title = ""
    description = (page.get("description") or "").strip()
    if description == "توضیحاتی برای این صفحه ثبت نشده است.":
        description = ""

    h1_count = page.get("seo", {}).get("h1_count")
    canonical = page.get("seo", {}).get("canonical")
    robots = page.get("seo", {}).get("meta_robots")
    word_count = int(page.get("word_count") or 0)

    checks = []
    def add(name, passed, details, severity="Warning"):
        checks.append({"check": name, "passed": bool(passed), "severity": "OK" if passed else severity, "details": details})

    title_present = page.get("seo", {}).get("title_present", bool(title))
    add("Title", title_present, "عنوان صفحه موجود است." if title_present else "عنوان صفحه (title) وجود ندارد.", "Critical")
    if title:
        add("Title length", 30 <= len(title) <= 60, f"طول عنوان: {len(title)} کاراکتر (بازه پیشنهادی ۳۰ تا ۶۰).")
    add("Meta description", bool(description), "متا دیسکریپشن موجود است." if description else "متا دیسکریپشن وجود ندارد.", "Warning")
    if description:
        add("Meta description length", 70 <= len(description) <= 160, f"طول توضیحات: {len(description)} کاراکتر (بازه پیشنهادی ۷۰ تا ۱۶۰).")
    if h1_count is not None:
        add("H1 heading", h1_count == 1, f"تعداد H1: {h1_count} (معمولاً یک H1 واضح توصیه می‌شود).")
    add("Content length", word_count >= 300, f"متن استخراج‌شده: {word_count} کلمه؛ محتوای کم ممکن است نیاز به بررسی داشته باشد.")
    if canonical is not None:
        add("Canonical", bool(canonical), f"Canonical: {canonical or 'ثبت نشده'}.")
    if robots:
        noindex = "noindex" in robots.lower()
        add("Meta robots", not noindex, f"مقدار meta robots: {robots}." if noindex else f"مقدار meta robots: {robots}.", "Critical")
    return checks


SECURITY_HEADERS = {
    "strict-transport-security": ("HSTS", "برای الزام HTTPS در مرورگرها."),
    "content-security-policy": ("CSP", "برای محدودکردن منابع و کاهش ریسک XSS."),
    "x-content-type-options": ("X-Content-Type-Options", "معمولاً باید مقدار nosniff داشته باشد."),
    "x-frame-options": ("X-Frame-Options", "برای کنترل بارگذاری سایت در iframe."),
    "referrer-policy": ("Referrer-Policy", "برای کنترل اطلاعات Referrer."),
    "permissions-policy": ("Permissions-Policy", "برای کنترل قابلیت‌های مرورگر."),
}



def check_security_headers(url, max_redirects=5):
    """Fetch headers safely, validating every redirect destination."""
    session = requests.Session()
    current_url = url
    original_host = (urlparse(url).hostname or "").lower()
    try:
        for redirect_count in range(max_redirects + 1):
            validate_public_url(current_url)
            response = session.get(
                current_url, timeout=REQUEST_TIMEOUT, allow_redirects=False,
                stream=True, headers={"User-Agent": USER_AGENT},
            )
            try:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location")
                    if not location:
                        raise ValueError("تغییر مسیر فاقد هدر Location است.")
                    if redirect_count >= max_redirects:
                        raise ValueError("تعداد تغییر مسیرها بیش از حد مجاز است.")
                    destination = urljoin(current_url, location)
                    validate_public_url(destination)
                    if (urlparse(destination).hostname or "").lower() != original_host:
                        raise ValueError("تغییر مسیر به hostname دیگری مسدود شد.")
                    current_url = destination
                    continue

                headers = {k.lower(): v.strip() for k, v in response.headers.items()}
                results = []
                for key, (label, explanation) in SECURITY_HEADERS.items():
                    value = headers.get(key)
                    results.append({
                        "header": label,
                        "present": bool(value),
                        "value": value or "—",
                        "details": explanation,
                    })
                return {
                    "url": url,
                    "final_url": current_url,
                    "status_code": response.status_code,
                    "headers": results,
                    "server": headers.get("server", "—"),
                    "powered_by": headers.get("x-powered-by", "—"),
                }
            finally:
                response.close()
        raise ValueError("بررسی هدرهای امنیتی انجام نشد.")
    finally:
        session.close()
