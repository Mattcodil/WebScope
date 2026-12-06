"""Safe, lightweight HTTP link checker for WebScope."""
from urllib.parse import urljoin, urlparse
import requests

from crawler import validate_public_url, USER_AGENT, REQUEST_TIMEOUT

MAX_REDIRECTS = 5


def check_link(url, session=None):
    """Check one URL without blindly following redirects.

    Returns a dict with url, status_code, final_url, state, and details.
    Each redirect destination is validated before another request is made.
    """
    own_session = session is None
    session = session or requests.Session()
    current_url = url
    method = "HEAD"

    try:
        for redirect_count in range(MAX_REDIRECTS + 1):
            validate_public_url(current_url)
            response = session.request(
                method,
                current_url,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                headers={"User-Agent": USER_AGENT},
            )

            try:
                status = response.status_code
                if status in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location")
                    if not location:
                        return _result(url, status, current_url, "redirect_error", "هدر Location وجود ندارد")
                    if redirect_count >= MAX_REDIRECTS:
                        return _result(url, status, current_url, "redirect_error", "تعداد تغییر مسیر بیش از حد مجاز")
                    current_url = urljoin(current_url, location)
                    continue

                # Some sites do not implement HEAD; retry with GET (streamed).
                if method == "HEAD" and status in (405, 501):
                    method = "GET"
                    continue

                state = "ok" if 200 <= status < 400 else "broken"
                return _result(url, status, current_url, state, "")
            finally:
                response.close()

        return _result(url, None, current_url, "redirect_error", "تغییر مسیر ناموفق")
    except Exception as exc:
        return _result(url, None, current_url, "unreachable", str(exc))
    finally:
        if own_session:
            session.close()


def _result(url, status, final_url, state, details):
    return {
        "url": url,
        "status_code": status,
        "final_url": final_url,
        "state": state,
        "details": details,
    }
