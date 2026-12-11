"""Tests for SSRF protection, security headers, HSTS, and Prometheus queue depth metrics."""

import socket
from typing import Any

import httpx
import pytest
from app.core.config import Settings
from app.core.net import UnsafeURLError, safe_fetch_bytes, validate_outbound_url
from app.main import create_app
from httpx import ASGITransport, AsyncClient


def test_ssrf_guard_blocks_private_loopback_and_metadata_ips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for bad in (
        "http://127.0.0.1/secret",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/internal",
        "https://192.168.1.1/router",
        "https://localhost/admin",
        "file:///etc/passwd",
        "https://user:pass@example.com/a",
    ):
        with pytest.raises(UnsafeURLError):
            validate_outbound_url(bad, allow_http=True)

    # DNS resolution returning private IP must be blocked
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.16.0.10", 443))],
    )
    with pytest.raises(UnsafeURLError):
        validate_outbound_url("https://rebind.example.com/img.jpg")

    # DNS resolution returning public IP succeeds
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    assert validate_outbound_url("https://example.com/craft.webp").startswith("https://")


@pytest.mark.asyncio
async def test_safe_fetch_bytes_with_public_ip_and_size_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            return httpx.Response(
                200,
                content=b"hello-craft",
                headers={"content-type": "image/webp"},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    data, ct = await safe_fetch_bytes("https://example.com/craft.webp")
    assert data == b"hello-craft"
    assert ct == "image/webp"

    with pytest.raises(UnsafeURLError):
        await safe_fetch_bytes("https://example.com/craft.webp", max_bytes=4)


@pytest.mark.asyncio
async def test_security_headers_hsts_and_queue_depth_metric(
    test_settings: Settings,
) -> None:
    prod_like = test_settings.model_copy(update={"cookie_secure": True})
    app = create_app(prod_like)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as c,
    ):
        resp = await c.get("/healthz")
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"
        assert "Strict-Transport-Security" in resp.headers

        m = await c.get("/metrics")
        assert m.status_code == 200
        assert "kalasaarthi_arq_queue_depth" in m.text
