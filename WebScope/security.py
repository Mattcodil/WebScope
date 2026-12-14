"""لایه امنیتی WebScope: محافظت SSRF، دریافت محدود و خروجی امن."""
import ipaddress
import os
import socket
import time
from urllib.parse import urlparse
from urllib.request import getproxies

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import NewConnectionError
from urllib3.util.connection import create_connection

USER_AGENT = "WebScope/1.1 (educational web crawler)"
REQUEST_TIMEOUT = 15
MAX_DOWNLOAD_SECONDS = 30
ALLOWED_PORTS = {80, 443, 8080, 8443}
REDIRECT_CODES = (301, 302, 303, 307, 308)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class BlockedAddress(ValueError):
    """آدرسی که به دلایل امنیتی نباید به آن وصل شد."""


def is_public_ip(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        # آدرس IPv4 پنهان‌شده داخل IPv6 هم باید عمومی باشد.
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip in _NAT64:
            embedded = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if embedded is not None:
            ip = embedded
    return ip.is_global and not ip.is_multicast


def resolve_public(host, port):
    """نام میزبان را تبدیل می‌کند و اگر حتی یک IP غیرعمومی باشد رد می‌کند."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise BlockedAddress("آدرس سایت قابل شناسایی نیست.")
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses:
        raise BlockedAddress("آدرس سایت به IP تبدیل نشد.")
    if not all(is_public_ip(address) for address in addresses):
        raise BlockedAddress("دسترسی به آدرس‌های محلی و خصوصی مجاز نیست.")
    return addresses


def validate_public_url(url):
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        raise BlockedAddress("آدرس معتبر نیست.")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise BlockedAddress("فقط آدرس‌های معتبر HTTP و HTTPS مجاز هستند.")
    if parsed.username is not None or parsed.password is not None:
        raise BlockedAddress("آدرس‌هایی که نام کاربری یا رمز دارند مجاز نیستند.")
    port = port or (443 if parsed.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise BlockedAddress(f"پورت {port} مجاز نیست.")
    resolve_public(parsed.hostname, port)


class _GuardedConnection:
    """اتصال فقط به همان IP که همین لحظه بررسی شده (ضد DNS rebinding)."""

    def _new_conn(self):
        last_error = None
        for address in resolve_public(self.host, self.port):
            try:
                return create_connection(
                    (address, self.port), self.timeout,
                    source_address=self.source_address,
                    socket_options=self.socket_options,
                )
            except OSError as exc:
                last_error = exc
        raise NewConnectionError(self, f"اتصال برقرار نشد: {last_error}")


class _HTTPConnection(_GuardedConnection, HTTPConnection):
    pass


class _HTTPSConnection(_GuardedConnection, HTTPSConnection):
    pass


class _HTTPPool(HTTPConnectionPool):
    ConnectionCls = _HTTPConnection


class _HTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _HTTPSConnection


class _GuardedAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _HTTPPool, "https": _HTTPSPool}


class _SafeSession(requests.Session):
    def get_redirect_target(self, resp):
        # تغییر مسیرها دستی بررسی می‌شوند؛ requests نباید بدنه آن‌ها را بی‌حد بخواند.
        return None


def make_session():
    session = _SafeSession()
    session.trust_env = False  # بدون netrc و پراکسی ناخواسته
    session.mount("http://", _GuardedAdapter())
    session.mount("https://", _GuardedAdapter())
    session.headers["User-Agent"] = USER_AGENT
    # فقط برای اجرای شخصی پشت VPN/پراکسی سیستم؛ روی سرور عمومی فعال نکنید.
    if os.environ.get("WEBSCOPE_TRUST_PROXY") == "1":
        session.proxies.update(getproxies())
    return session


def safe_get(session, url, method="GET"):
    validate_public_url(url)
    return session.request(
        method, url, timeout=REQUEST_TIMEOUT, allow_redirects=False, stream=True
    )


def read_limited(response, max_bytes):
    chunks, total = [], 0
    deadline = time.monotonic() + MAX_DOWNLOAD_SECONDS
    for chunk in response.iter_content(chunk_size=16384):
        total += len(chunk)
        if total > max_bytes:
            raise ValueError("حجم پاسخ بیش از حد مجاز است.")
        if time.monotonic() > deadline:
            raise ValueError("دریافت پاسخ بیش از حد طول کشید.")
        chunks.append(chunk)
    return b"".join(chunks)


def csv_safe(value):
    """جلوگیری از اجرای فرمول هنگام باز کردن CSV در Excel."""
    if isinstance(value, str) and value.lstrip(" ").startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value


def md_escape(text):
    """متن دریافتی از سایت‌ها نباید به‌صورت Markdown (لینک یا تصویر) تفسیر شود."""
    text = " ".join(str(text).split())
    return "".join("\\" + c if c in "\\`*_{}[]()<>#+-.!|~:$" else c for c in text)
