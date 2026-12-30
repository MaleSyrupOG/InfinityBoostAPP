"""Whose address a request has: the one that the limits count, and that nobody chooses for themselves (_extract_client_ip in middleware.py).

Each proxy adds to the end of X-Forwarded-For the address that called it. What the visitor wrote stays before that, and in a header of its
own if the proxy adds a line. Cloudflare writes CF-Connecting-IP too, which counts when it was Cloudflare that called.
"""

from __future__ import annotations

import logging

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.config import get_settings
from app.middleware import BoundedRateLimiter, RouteRateLimiter, _extract_client_ip, _say_that_there_may_be_another_proxy

VISITOR = "203.0.113.5"
WRITTEN = "192.0.2.66"  # by the visitor, in the place of theirs
CLOUDFLARE, GATEWAY = "172.70.1.1", "172.18.0.1"
ANOTHER_CDN = "198.51.100.9"


def _request(peer: str | None, *forwarded: str, cloudflare: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", line.encode()) for line in forwarded]
    if cloudflare is not None:
        headers.append((b"cf-connecting-ip", cloudflare.encode()))
    return Request({"type": "http", "headers": headers, "client": (peer, 1) if peer else None})


@pytest.mark.parametrize("request_, address", [
    (_request(VISITOR), VISITOR),
    (_request(VISITOR, WRITTEN, cloudflare=WRITTEN), VISITOR),
    (_request(None, WRITTEN, cloudflare=WRITTEN), "unknown"),
], ids=["it says nothing", "it says another one", "nobody knows who calls"])
def test_without_a_proxy_it_is_the_one_that_calls(request_, address):
    assert _extract_client_ip(request_) == address


@pytest.mark.parametrize("request_", [
    _request(GATEWAY, VISITOR),
    _request(GATEWAY, f"{WRITTEN}, {VISITOR}"),
    _request(GATEWAY, f"{WRITTEN},{VISITOR} , "),
    _request(GATEWAY, WRITTEN, VISITOR),
    _request(GATEWAY, f"{WRITTEN}, {VISITOR}", cloudflare=WRITTEN),
    _request("::1", VISITOR),
], ids=["alone", "after what they wrote", "with spaces", "in a line of its own", "with the header of Cloudflare", "IPv6"])
def test_behind_a_proxy_it_is_the_one_that_the_proxy_wrote(request_):
    assert _extract_client_ip(request_) == VISITOR


@pytest.mark.parametrize("request_", [
    _request(GATEWAY, VISITOR, cloudflare=VISITOR),
    _request(GATEWAY, f"{WRITTEN}, {VISITOR}", cloudflare=VISITOR),
    _request(GATEWAY, f"{WRITTEN}, {VISITOR}, 127.0.0.1", cloudflare=VISITOR),
    _request(GATEWAY, f"{WRITTEN}, {VISITOR}, {CLOUDFLARE}", cloudflare=VISITOR),
    _request(GATEWAY, f"{VISITOR}, 2a06:98c0:3600::103", cloudflare=VISITOR),
    _request(GATEWAY, CLOUDFLARE, cloudflare=VISITOR),
    _request(GATEWAY, cloudflare=f" {VISITOR} "),
], ids=[
    "a tunnel", "a tunnel, after what they wrote", "a tunnel to a proxy of the same server", "before a proxy", "before a proxy, IPv6",
    "before a proxy that only says who called it", "without the other header",
])
def test_behind_cloudflare_it_is_the_one_that_cloudflare_saw(request_):
    assert _extract_client_ip(request_) == VISITOR


@pytest.mark.parametrize("request_, address", [
    (_request(GATEWAY, f"{WRITTEN}, {VISITOR}, {ANOTHER_CDN}"), VISITOR),
    (_request(GATEWAY, f"{WRITTEN}, {VISITOR}, {ANOTHER_CDN}", cloudflare=WRITTEN), VISITOR),
    (_request(GATEWAY, VISITOR), VISITOR),
    (_request(GATEWAY), GATEWAY),
], ids=["each one wrote its own", "with the header of Cloudflare", "only one wrote", "neither wrote"])
def test_behind_two_proxies_it_is_the_one_that_the_first_wrote(request_, address, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_count", 2)

    assert _extract_client_ip(request_) == address


def test_the_log_says_once_what_to_write_for_two_proxies_of_the_same_server(caplog, monkeypatch):
    """All their visitors have the address of the second one until the setting says that there are two."""
    _say_that_there_may_be_another_proxy.cache_clear()
    through_both = _request(GATEWAY, f"{VISITOR}, 172.18.0.9")
    with caplog.at_level(logging.WARNING):
        for alone in (_request(GATEWAY, VISITOR), _request(GATEWAY, "192.168.1.20"), _request(GATEWAY, f"{WRITTEN}, {VISITOR}"),
                      _request(GATEWAY, f"{VISITOR}, 127.0.0.1", cloudflare=VISITOR), _request(GATEWAY)):
            _extract_client_ip(alone)
        assert caplog.messages == []

        assert [_extract_client_ip(through_both) for _ in range(2)] == ["172.18.0.9"] * 2
        said, = caplog.messages
        assert "TRUSTED_PROXY_COUNT" in said and VISITOR not in said

        _say_that_there_may_be_another_proxy.cache_clear()
        monkeypatch.setattr(get_settings(), "trusted_proxy_count", 2)
        assert _extract_client_ip(through_both) == VISITOR
        assert caplog.messages == [said]


@pytest.mark.asyncio(loop_scope="session")
async def test_the_limit_of_every_page_counts_it(client, monkeypatch):
    await client.get("/no-page")  # the first request builds the limiter
    limiter = BoundedRateLimiter.get_instance()
    monkeypatch.setattr(limiter, "requests_per_minute", 3)
    limiter.requests.clear()

    async def asks(n: int, address: str) -> int:
        return (await client.get("/no-page", headers={"X-Forwarded-For": f"192.0.2.{n}, {address}", "CF-Connecting-IP": f"192.0.2.{n}"})).status_code

    assert [await asks(n, VISITOR) for n in range(5)] == [404, 404, 404, 429, 429]
    assert await asks(9, ANOTHER_CDN) == 404  # somebody else has their own


@pytest.mark.asyncio(loop_scope="session")
async def test_the_limit_of_a_route_counts_it():
    limiter = RouteRateLimiter(requests_per_minute=2)
    for n in range(2):
        await limiter(_request(GATEWAY, f"192.0.2.{n}, {VISITOR}"))

    with pytest.raises(HTTPException) as refused:
        await limiter(_request(GATEWAY, f"192.0.2.3, {VISITOR}"))

    assert refused.value.status_code == 429
    await limiter(_request(GATEWAY, f"192.0.2.3, {ANOTHER_CDN}"))
