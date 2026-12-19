"""
Validate user-supplied scan URLs.

When the API is public, ALLOW_PRIVATE_URLS=false stops people from using the
scanner to reach internal addresses (SSRF). Locally it defaults to true so
http://localhost:5173/sample works. Note: a hostname is resolved here and
again by the browser, so this is a first line of defence, not a complete one
(DNS rebinding); production should also restrict egress at the network level.
"""

import ipaddress
import os
import socket
from urllib.parse import urlparse


class UnsafeURL(ValueError):
    pass


def private_urls_allowed():
    return os.getenv("ALLOW_PRIVATE_URLS", "true").strip().lower() in (
        "1", "true", "yes"
    )


def validate_scan_url(url, allow_private=None):
    if allow_private is None:
        allow_private = private_urls_allowed()

    parsed = urlparse((url or "").strip())

    if parsed.scheme not in ("http", "https"):
        raise UnsafeURL("URL must start with http:// or https://")

    if not parsed.hostname:
        raise UnsafeURL("URL has no hostname")

    if parsed.username or parsed.password:
        raise UnsafeURL("URLs containing credentials are not allowed")

    if not allow_private:
        try:
            infos = socket.getaddrinfo(
                parsed.hostname, parsed.port or 80, proto=socket.IPPROTO_TCP
            )
        except socket.gaierror:
            raise UnsafeURL("Hostname could not be resolved")

        for info in infos:
            address = ipaddress.ip_address(info[4][0].split("%")[0])
            if not address.is_global:
                raise UnsafeURL("Scanning private or internal addresses is not allowed")

    return parsed.geturl()
