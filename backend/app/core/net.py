"""SSRF-safe outbound URL validation and HTTP fetch helpers."""

import ipaddress
import socket
from urllib.parse import urlparse

import httpx


class UnsafeURLError(ValueError):
    """Raised when an outbound URL violates SSRF safety policy."""


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_outbound_url(url: str, *, allow_http: bool = False) -> str:
    """Validate URL scheme and reject private/loopback/metadata IP destinations."""
    parsed = urlparse(url.strip())
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme.lower() not in allowed_schemes:
        raise UnsafeURLError(f"Disallowed URL scheme: {parsed.scheme}")
    if not parsed.hostname:
        raise UnsafeURLError("URL hostname is required")
    if parsed.username or parsed.password:
        raise UnsafeURLError("Embedded credentials in URL are not allowed")

    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "metadata.google.internal"}:
        raise UnsafeURLError(f"Forbidden target hostname: {hostname}")

    try:
        ip_literal = ipaddress.ip_address(hostname)
        if _is_forbidden_ip(ip_literal):
            raise UnsafeURLError(f"Forbidden IP literal: {hostname}")
        return url
    except ValueError:
        pass

    try:
        addr_info = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeURLError(f"Unable to resolve hostname: {hostname}") from exc

    if not addr_info:
        raise UnsafeURLError(f"No addresses resolved for hostname: {hostname}")

    for _, _, _, _, sockaddr in addr_info:
        resolved_ip = ipaddress.ip_address(str(sockaddr[0]).split("%", 1)[0])
        if _is_forbidden_ip(resolved_ip):
            raise UnsafeURLError(f"Resolved IP {resolved_ip} is in a restricted range")

    return url


async def safe_fetch_bytes(
    url: str,
    *,
    max_bytes: int = 10 * 1024 * 1024,
    timeout_seconds: float = 10.0,
    allow_http: bool = False,
) -> tuple[bytes, str]:
    """Fetch remote resource bytes with SSRF validation, no redirects, and size cap."""
    validated_url = validate_outbound_url(url, allow_http=allow_http)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_seconds),
        follow_redirects=False,
    ) as client:
        resp = await client.get(validated_url)
        resp.raise_for_status()
        if len(resp.content) > max_bytes:
            raise UnsafeURLError("Remote payload exceeds maximum allowed byte size")
        return resp.content, resp.headers.get("content-type", "application/octet-stream")
