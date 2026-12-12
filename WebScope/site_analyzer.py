"""بررسی SEO و هدرهای امنیتی."""
from urllib.parse import urljoin, urlparse

from crawler import site_key
from security import REDIRECT_CODES, make_session, safe_get

# مقدارهای جایگزینی که نسخه‌های قبلی در دیتابیس ذخیره می‌کردند
_OLD_PLACEHOLDERS = {"عنوان ثبت نشده است", "توضیحاتی برای این صفحه ثبت نشده است."}


def analyze_seo(page):
    clean = lambda v: "" if (v or "").strip() in _OLD_PLACEHOLDERS else (v or "").strip()
    title, description = clean(page.get("title")), clean(page.get("description"))
    seo = page.get("seo") or {}
    words = int(page.get("word_count") or 0)
    checks = []

    def add(name, passed, details, severity="متوسط"):
        checks.append({"check": name, "passed": bool(passed),
                       "severity": "—" if passed else severity, "details": details})

    has_title = seo.get("title_present", bool(title))
    add("عنوان صفحه", has_title, "تگ title وجود دارد." if has_title else "تگ title اضافه کنید.", "مهم")
    if has_title:
        add("طول عنوان", 30 <= len(title) <= 60, f"{len(title)} کاراکتر؛ پیشنهاد: ۳۰ تا ۶۰.", "جزئی")
    add("توضیح متا", description, "توضیح متا وجود دارد." if description else "تگ meta description اضافه کنید.")
    if description:
        add("طول توضیح متا", 70 <= len(description) <= 160,
            f"{len(description)} کاراکتر؛ پیشنهاد: ۷۰ تا ۱۶۰.", "جزئی")
    add("حجم محتوا", words >= 300, f"{words} کلمه متن.", "جزئی")
    if "h1_count" in seo:
        add("تیتر H1", seo["h1_count"] == 1, f"تعداد H1: {seo['h1_count']}؛ بهتر است دقیقاً یکی باشد.")
    if "viewport" in seo:
        add("سازگاری موبایل", seo["viewport"], "تگ viewport موجود است." if seo["viewport"] else "تگ viewport ندارد.", "مهم")
    if "lang" in seo:
        add("زبان صفحه", seo["lang"], f"lang={seo['lang']}" if seo["lang"] else "ویژگی lang روی تگ html نیست.", "جزئی")
    if "canonical" in seo:
        add("Canonical", seo["canonical"], seo["canonical"] or "تگ canonical ثبت نشده.", "جزئی")
    if seo.get("images_count"):
        missing = seo.get("images_missing_alt", 0)
        add("متن جایگزین تصاویر", not missing, f"{missing} تصویر از {seo['images_count']} بدون alt.")
    if seo.get("meta_robots"):
        add("ایندکس‌شدن", "noindex" not in seo["meta_robots"].lower(),
            f"meta robots: {seo['meta_robots']}", "مهم")
    return checks


def seo_score(checks):
    weights = {"مهم": 3, "متوسط": 2, "جزئی": 1, "—": 2}
    total = sum(weights[c["severity"]] for c in checks)
    return round(100 * sum(2 for c in checks if c["passed"]) / total) if total else 0


def _max_age(value):
    for part in value.lower().split(";"):
        name, _, number = part.strip().partition("=")
        if name == "max-age":
            return int(number.strip('"')) if number.strip('"').isdigit() else 0
    return 0


SECURITY_HEADERS = [
    ("strict-transport-security", "HSTS", lambda v, h: _max_age(v) >= 15552000,
     "max-age=31536000; includeSubDomains"),
    ("content-security-policy", "CSP",
     lambda v, h: "unsafe-eval" not in v and ("default-src" in v or "script-src" in v),
     "default-src 'self'"),
    ("x-content-type-options", "X-Content-Type-Options", lambda v, h: v.lower() == "nosniff", "nosniff"),
    ("x-frame-options", "X-Frame-Options",
     lambda v, h: v.upper() in ("DENY", "SAMEORIGIN") or "frame-ancestors" in h.get("content-security-policy", ""),
     "DENY یا SAMEORIGIN"),
    ("referrer-policy", "Referrer-Policy", lambda v, h: "unsafe-url" not in v.lower(),
     "strict-origin-when-cross-origin"),
    ("permissions-policy", "Permissions-Policy", lambda v, h: True, "camera=(), microphone=(), geolocation=()"),
]


def evaluate_headers(headers, https):
    results = []
    for key, label, is_good, advice in SECURITY_HEADERS:
        value = headers.get(key, "").strip()
        if key == "strict-transport-security" and not https:
            state = "missing"
        elif value:
            state = "good" if is_good(value, headers) else "weak"
        elif key == "x-frame-options" and "frame-ancestors" in headers.get("content-security-policy", ""):
            state, value = "good", "از طریق CSP frame-ancestors"
        else:
            state = "missing"
        results.append({"header": label, "state": state, "value": value[:500] or "—", "advice": advice})
    return results


def check_security_headers(url, max_redirects=5):
    session = make_session()
    current = url
    try:
        for _ in range(max_redirects + 1):
            with safe_get(session, current) as response:
                if response.status_code in REDIRECT_CODES:
                    location = response.headers.get("Location")
                    if not location:
                        raise ValueError("تغییر مسیر فاقد هدر Location است.")
                    destination = urljoin(current, location)
                    if site_key(destination) != site_key(url):
                        raise ValueError("تغییر مسیر به دامنه دیگری مسدود شد.")
                    current = destination
                    continue
                headers = {k.lower(): v for k, v in response.headers.items()}
                https = urlparse(current).scheme == "https"
                results = evaluate_headers(headers, https)
                points = sum({"good": 1, "weak": 0.5, "missing": 0}[r["state"]] for r in results)
                return {
                    "final_url": current, "status_code": response.status_code, "https": https,
                    "headers": results, "score": round(100 * points / len(results)),
                    "server": headers.get("server", ""), "powered_by": headers.get("x-powered-by", ""),
                }
        raise ValueError("تعداد تغییر مسیرها بیش از حد مجاز است.")
    finally:
        session.close()
