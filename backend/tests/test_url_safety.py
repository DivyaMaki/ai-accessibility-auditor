import socket

import pytest

from services import url_safety
from services.url_safety import UnsafeURL, validate_scan_url


@pytest.mark.parametrize("bad", [
    "", "example.com", "ftp://example.com", "file:///etc/passwd",
    "javascript:alert(1)", "http://", "http://user:pw@example.com",
])
def test_rejects_malformed_or_dangerous_schemes(bad):
    with pytest.raises(UnsafeURL):
        validate_scan_url(bad, allow_private=True)


def test_allows_localhost_when_private_allowed():
    assert validate_scan_url(" http://localhost:5173/sample ", allow_private=True) \
        == "http://localhost:5173/sample"


def fake_dns(ip):
    def resolver(host, port, proto=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]
    return resolver


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.9", "169.254.169.254",
])
def test_blocks_private_addresses_in_public_mode(monkeypatch, ip):
    monkeypatch.setattr(url_safety.socket, "getaddrinfo", fake_dns(ip))
    with pytest.raises(UnsafeURL, match="private"):
        validate_scan_url("http://internal.example", allow_private=False)


def test_allows_public_address_in_public_mode(monkeypatch):
    monkeypatch.setattr(url_safety.socket, "getaddrinfo", fake_dns("93.184.216.34"))
    assert validate_scan_url("https://example.com", allow_private=False) == "https://example.com"


def test_unresolvable_host_rejected(monkeypatch):
    def boom(*a, **k):
        raise socket.gaierror
    monkeypatch.setattr(url_safety.socket, "getaddrinfo", boom)
    with pytest.raises(UnsafeURL, match="resolved"):
        validate_scan_url("http://nope.invalid", allow_private=False)


def test_env_flag_controls_default(monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_URLS", "false")
    assert url_safety.private_urls_allowed() is False
    monkeypatch.setenv("ALLOW_PRIVATE_URLS", "true")
    assert url_safety.private_urls_allowed() is True
