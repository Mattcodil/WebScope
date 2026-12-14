import shutil
import socket
import ssl
import subprocess
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

import database as db
import security
from crawler import crawl_site, fetch_html, normalize_url
from conftest import Handler
from link_checker import check_link, check_links
from site_analyzer import analyze_seo, check_security_headers


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://10.0.0.5/", "http://169.254.169.254/latest",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://[64:ff9b::7f00:1]/", "http://0.0.0.0/",
    "ftp://example.com/", "http://user:pass@example.com/", "http://8.8.8.8:22/",
])
def test_blocks_unsafe_urls(url):
    with pytest.raises(security.BlockedAddress):
        security.validate_public_url(url)


def test_dns_rebinding_blocked_at_connect(monkeypatch):
    """حتی اگر بررسی اول دور زده شود، خود اتصال IP را دوباره می‌سنجد."""
    monkeypatch.setattr(security.socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))])
    with security.make_session() as session, pytest.raises(security.BlockedAddress):
        session.get("http://rebind.example/", timeout=2)


def test_https_keeps_hostname_verification(tmp_path, monkeypatch):
    """اتصال به IP بررسی‌شده نباید SNI و اعتبارسنجی گواهی را خراب کند."""
    if not shutil.which("openssl"):
        pytest.skip("openssl لازم است")
    cert, key = tmp_path / "c.pem", tmp_path / "k.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=shop.test", "-addext", "subjectAltName=DNS:shop.test",
                    "-keyout", key, "-out", cert], check=True, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    names = []
    context.sni_callback = lambda sock, name, ctx: names.append(name)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real_resolve = socket.getaddrinfo
    monkeypatch.setattr(security.socket, "getaddrinfo",
                        lambda host, *a, **k: real_resolve("127.0.0.1" if host.endswith(".test") else host, *a, **k))
    monkeypatch.setattr(security, "is_public_ip", lambda ip: ip == "127.0.0.1")
    port = server.server_port
    try:
        with security.make_session() as session:
            session.verify = str(cert)
            assert session.get(f"https://shop.test:{port}/about", timeout=5).status_code == 200
            assert names == ["shop.test"]
            with pytest.raises(requests.exceptions.SSLError):
                session.get(f"https://other.test:{port}/", timeout=5)
    finally:
        server.shutdown()
        server.server_close()


def test_session_ignores_environment():
    assert security.make_session().trust_env is False


def test_normalize_url():
    assert normalize_url("HTTP://Example.com:80/a#b") == "http://example.com/a"
    assert normalize_url("http://[2001:4860::1]/") == "http://[2001:4860::1]/"
    assert normalize_url("http://[bad") is None
    assert normalize_url("javascript:alert(1)") is None


def test_crawl(site):
    result = crawl_site(site, delay_seconds=0)
    urls = {p["url"].removeprefix(site) for p in result["pages"]}
    assert urls == {"", "about", "missing", "file.pdf"}  # /private مسدود، /old تکراری
    assert result["pages_ok"] == 2 and result["pages_failed"] == 2 and result["blocked"] == 1
    assert result["crawl_completed"]


def test_size_limit(site):
    with security.make_session() as session, pytest.raises(ValueError):
        fetch_html(site + "huge", session)


def test_links_and_headers(site):
    assert check_link(site + "missing")["state"] == "broken"
    assert [r["state"] for r in check_links([site, site + "old"])] == ["ok", "ok"]
    report = check_security_headers(site)
    assert {r["header"]: r["state"] for r in report["headers"]}["X-Content-Type-Options"] == "good"


def test_database_roundtrip(site, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    db.init_db()
    run_id = db.create_run(site, 10, 2, 0, owner="a")
    result = crawl_site(site, delay_seconds=0, page_callback=lambda p: db.save_page(run_id, p))
    db.finish_run(run_id, "partial")
    assert db.get_runs("a")[0]["pages_ok"] == result["pages_ok"]
    assert db.get_runs("b") == []
    stored = db.get_pages(run_id)
    assert analyze_seo(stored[0]) == analyze_seo(result["pages"][0])
    db.delete_run(run_id, owner="b")
    assert db.get_runs()
    db.delete_run(run_id, owner="a")
    assert not db.get_runs() and not db.get_links(run_id)


def test_csv_and_markdown_safety():
    assert security.csv_safe("=1+1") == "'=1+1"
    assert security.csv_safe("  @x") == "'  @x"
    assert security.csv_safe(5) == 5
    assert "![" not in security.md_escape("![x](http://t/p.png)")
