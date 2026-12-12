"""بررسی امن و موازی لینک‌ها."""
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

from security import REDIRECT_CODES, BlockedAddress, make_session, safe_get

MAX_REDIRECTS = 5
WORKERS = 5


def check_link(url, session=None):
    own = session is None
    session = session or make_session()
    current, method = url, "HEAD"
    try:
        redirects = 0
        while True:
            with safe_get(session, current, method) as response:
                status = response.status_code
                if status in REDIRECT_CODES:
                    location = response.headers.get("Location")
                    if not location or redirects >= MAX_REDIRECTS:
                        return _result(url, status, current, "redirect_error", "تغییر مسیر نامعتبر یا بیش از حد")
                    current, redirects = urljoin(current, location), redirects + 1
                    continue
                # بعضی سرورها به HEAD پاسخ نادرست می‌دهند.
                if method == "HEAD" and status >= 400:
                    method = "GET"
                    continue
                if status < 400:
                    state, details = "ok", ""
                elif status in (401, 403, 429, 999):
                    state, details = "restricted", "سرور دسترسی خودکار را محدود کرده است"
                else:
                    state, details = "broken", ""
                return _result(url, status, current, state, details)
    except BlockedAddress as exc:
        return _result(url, None, current, "unreachable", str(exc))
    except Exception as exc:  # یک لینک خراب نباید کل بررسی را متوقف کند
        return _result(url, None, current, "unreachable", str(exc)[:300])
    finally:
        if own:
            session.close()


def check_links(urls, progress_callback=None):
    """حداکثر دو درخواست همزمان به هر میزبان."""
    limits = defaultdict(lambda: threading.BoundedSemaphore(2))
    guard = threading.Lock()

    def run(url):
        with guard:
            limit = limits[urlparse(url).netloc]
        with limit:
            return check_link(url)

    results = [None] * len(urls)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(run, url): i for i, url in enumerate(urls)}
        for done, future in enumerate(as_completed(futures), start=1):
            results[futures[future]] = future.result()
            if progress_callback:
                progress_callback(done, len(urls))
    return results


def _result(url, status, final_url, state, details):
    return {"url": url, "status_code": status, "final_url": final_url, "state": state, "details": details}
