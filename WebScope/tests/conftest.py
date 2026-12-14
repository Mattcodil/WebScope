import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, str(Path(__file__).resolve().parent))

import security  # noqa: E402

HOME = """<html lang="fa"><head><title>فروشگاه آزمایشی برای تست خزنده وب اسکوپ</title>
<meta name="viewport" content="width=device-width"></head><body><h1>خانه</h1>
<a href="/about">درباره</a> <a href="/missing">گمشده</a> <a href="/private">خصوصی</a>
<a href="/old">قدیمی</a> <a href="http://[bad">خراب</a> <a href="/file.pdf">فایل</a>
<img src="x.png" alt=""></body></html>"""

ROUTES = {
    "/": (200, {"Content-Type": "text/html; charset=utf-8", "X-Content-Type-Options": "nosniff"}, HOME),
    "/robots.txt": (200, {"Content-Type": "text/plain"}, "User-agent: *\nDisallow: /private\n"),
    "/about": (200, {"Content-Type": "text/html; charset=utf-8"}, "<title>=HYPERLINK(1)</title><a href='/'>x</a>"),
    "/old": (301, {"Location": "/about"}, ""),
    "/file.pdf": (200, {"Content-Type": "application/pdf"}, "%PDF"),
    "/huge": (200, {"Content-Type": "text/html"}, "a" * (3 * 1024 * 1024)),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, headers, body = ROUTES.get(self.path, (404, {"Content-Type": "text/html"}, "nope"))
        data = body.encode()
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except OSError:
                pass

    do_HEAD = do_GET

    def log_message(self, *args):
        pass


@pytest.fixture
def site(monkeypatch):
    """سایت محلی؛ فقط در تست، اتصال به 127.0.0.1 مجاز می‌شود."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real = security.is_public_ip
    monkeypatch.setattr(security, "is_public_ip", lambda ip: ip == "127.0.0.1" or real(ip))
    monkeypatch.setattr(security, "ALLOWED_PORTS", {server.server_port})
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()
