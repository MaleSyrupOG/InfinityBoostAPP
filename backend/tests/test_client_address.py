"""Whose address a request has: the one that the limits count, and that nobody chooses for themselves (_extract_client_ip in middleware.py).

Each proxy adds to the end of X-Forwarded-For the address that called it. What the visitor wrote stays before that, and in a header of its
own if the proxy adds a line. Cloudflare writes CF-Connecting-IP too, which counts when it was Cloudflare that called: from its own
addresses, or from this server if a setting says that its tunnel is there. What is not an address never counts.

A limit is of whoever has the address: with IPv6, of the whole network of their line. A full list forgets whoever asked longest ago,
and one that is not full whoever did it before this minute.
"""

from __future__ import annotations

import inspect
import logging
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app import main, middleware
from app.config import get_settings
from app.middleware import (
    BoundedLoginTracker, BoundedRateLimiter, RouteRateLimiter, _extract_client_ip, _say_that_there_may_be_another_proxy, counted_as,
)

VISITOR = "203.0.113.5"
WRITTEN = "192.0.2.66"  # by the visitor, in the place of theirs
CLOUDFLARE, GATEWAY = "172.70.1.1", "172.18.0.1"
ANOTHER_CDN = "198.51.100.9"
A_LINE, THE_SAME, ANOTHER_LINE = "2001:db8:1:2::7", "2001:db8:1:2:ffff::9", "2001:db8:1:3::7"


@pytest.fixture
def behind_cloudflare(monkeypatch):
    monkeypatch.setattr(get_settings(), "behind_cloudflare", True)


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
    _request(f"::ffff:{GATEWAY}", f"::ffff:{VISITOR}"),
], ids=["alone", "after what they wrote", "with spaces", "in a line of its own", "with the header of Cloudflare", "IPv6", "IPv4 written as IPv6"])
def test_behind_a_proxy_it_is_the_one_that_the_proxy_wrote(request_):
    assert _extract_client_ip(request_) == VISITOR


@pytest.mark.parametrize("request_", [
    _request(GATEWAY, VISITOR, cloudflare=VISITOR),
    _request(GATEWAY, f"{WRITTEN}, {VISITOR}", cloudflare=VISITOR),
    _request(GATEWAY, f"{WRITTEN}, {VISITOR}, {CLOUDFLARE}", cloudflare=VISITOR),
    _request(GATEWAY, f"{VISITOR}, 2a06:98c0:3600::103", cloudflare=VISITOR),
    _request(GATEWAY, CLOUDFLARE, cloudflare=VISITOR),
], ids=["a tunnel", "a tunnel, after what they wrote", "before a proxy", "before a proxy, IPv6", "before a proxy that only says who called it"])
@pytest.mark.parametrize("says_so", [True, False])
def test_behind_cloudflare_it_is_the_one_that_cloudflare_saw(request_, says_so, monkeypatch):
    """Its addresses are known: no setting has to say that it is there."""
    monkeypatch.setattr(get_settings(), "behind_cloudflare", says_so)

    assert _extract_client_ip(request_) == VISITOR


THROUGH_THIS_SERVER = pytest.mark.parametrize("request_, caller", [
    (_request(GATEWAY, f"{WRITTEN}, {VISITOR}, 127.0.0.1", cloudflare=VISITOR), "127.0.0.1"),
    (_request(GATEWAY, GATEWAY, cloudflare=f" {VISITOR} "), GATEWAY),
    (_request(GATEWAY, cloudflare=f" {VISITOR} "), GATEWAY),
], ids=["a tunnel to a proxy of the same server", "a proxy that sees everybody as its own network", "without the other header"])


@THROUGH_THIS_SERVER
def test_a_tunnel_to_this_server_says_who_it_is_with_the_setting(request_, caller, behind_cloudflare):
    assert _extract_client_ip(request_) == VISITOR


@THROUGH_THIS_SERVER
def test_without_the_setting_nobody_says_who_they_are(request_, caller):
    """Anybody can write the header of Cloudflare, and a proxy of this server can pass it on."""
    assert get_settings().behind_cloudflare is False
    assert _extract_client_ip(request_) == caller


@pytest.mark.parametrize("request_", [
    _request(GATEWAY, "whatever they write"), _request(GATEWAY, "unknown", cloudflare="whatever"), _request(GATEWAY, cloudflare="a" * 300),
    _request(GATEWAY, f"{VISITOR}, {VISITOR}:80"), _request(GATEWAY, cloudflare="fe80::1%whatever"), _request(GATEWAY, "", cloudflare=""),
], ids=["in X-Forwarded-For", "in both", "too long for its column", "with a port", "with a name behind it", "empty"])
def test_what_is_not_an_address_is_not_used(request_, behind_cloudflare):
    """The one before it could be of the visitor: it stays with the proxy that called."""
    assert _extract_client_ip(request_) == GATEWAY


@pytest.mark.parametrize("address, limited_as", [
    (VISITOR, VISITOR), (A_LINE, "2001:db8:1:2::/64"), (THE_SAME, "2001:db8:1:2::/64"), (ANOTHER_LINE, "2001:db8:1:3::/64"), ("unknown", "unknown"),
])
def test_whoever_has_a_line_has_one_limit(address, limited_as):
    """It comes with 2^64 addresses of IPv6. The log of the audit keeps the whole one."""
    assert counted_as(_request(GATEWAY, address) if address != "unknown" else _request(None)) == limited_as
    assert _extract_client_ip(_request(GATEWAY, address) if address != "unknown" else _request(None)) == address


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
        for alone in (_request(GATEWAY, VISITOR), _request(GATEWAY, "192.168.1.20"), _request(GATEWAY, f"{WRITTEN}, {VISITOR}"), _request(GATEWAY)):
            _extract_client_ip(alone)
        assert caplog.messages == []

        assert [_extract_client_ip(through_both) for _ in range(2)] == ["172.18.0.9"] * 2
        said, = caplog.messages
        assert "TRUSTED_PROXY_COUNT" in said and "BEHIND_CLOUDFLARE" in said and VISITOR not in said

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


# ------------------------------------------------------------------------------------------- how it is counted


@pytest.mark.asyncio(loop_scope="session")
async def test_each_limit_counts_the_line_and_not_each_of_its_addresses(client, monkeypatch):
    route = RouteRateLimiter(requests_per_minute=1)
    await route(_request(GATEWAY, A_LINE))
    with pytest.raises(HTTPException):
        await route(_request(GATEWAY, THE_SAME))
    await route(_request(GATEWAY, ANOTHER_LINE))

    await client.get("/no-page")
    limiter = BoundedRateLimiter.get_instance()
    monkeypatch.setattr(limiter, "requests_per_minute", 1)
    limiter.requests.clear()
    answers = [(await client.get("/no-page", headers={"X-Forwarded-For": one})).status_code for one in (A_LINE, THE_SAME, ANOTHER_LINE)]
    assert answers == [404, 429, 404]


@pytest.mark.asyncio(loop_scope="session")
async def test_a_full_list_leaves_nobody_new_out(client, monkeypatch):
    """Whoever asked longest ago is forgotten, and not who has just asked."""
    route = RouteRateLimiter(requests_per_minute=1, max_entries=3)
    for one in ("a", "b", "c", "d"):
        route.take(one)
    assert list(route._hits) == ["b", "c", "d"]

    await client.get("/no-page")
    limiter = BoundedRateLimiter.get_instance()
    monkeypatch.setattr(limiter, "max_entries", 3)
    limiter.requests.clear()
    asked = [f"203.0.113.{n}" for n in (1, 2, 1, 3, 4, 5)]
    assert [(await client.get("/no-page", headers={"X-Forwarded-For": one})).status_code for one in asked] == [404] * 6
    assert list(limiter.requests) == ["203.0.113.3", "203.0.113.4", "203.0.113.5"]
    limiter.requests.clear()

    tracker = BoundedLoginTracker(max_attempts=1, max_entries=3)
    for one in ("a", "b", "c", "d"):
        tracker.record_attempt(one, success=False)
    assert (list(tracker.attempts), list(tracker.lockouts)) == (["b", "c", "d"], ["b", "c", "d"])
    assert [tracker.is_locked_out(one) for one in ("a", "d")] == [False, True]


@pytest.mark.asyncio(loop_scope="session")
async def test_whoever_asked_more_than_a_minute_ago_is_not_kept(client, monkeypatch):
    """Whoever comes takes them out, also while others go on asking."""
    route = RouteRateLimiter(requests_per_minute=5)
    await client.get("/no-page")
    limiter = BoundedRateLimiter.get_instance()
    limiter.requests.clear()
    started, later = time.monotonic(), [0]
    monkeypatch.setattr(middleware, "time", SimpleNamespace(monotonic=lambda: started + later[0]))

    for second, one in ((0, VISITOR), (0, ANOTHER_CDN), (30, VISITOR), (61, "203.0.113.200")):
        later[0] = second
        route.take(one)
        await client.get("/no-page", headers={"X-Forwarded-For": one})

    assert list(route._hits) == list(limiter.requests) == [VISITOR, "203.0.113.200"]


def test_what_is_swept_is_the_list_in_use():
    """The app has one stack when it starts, and another one would have a list of its own. The tests never run that part, so this reads it."""
    layer = main.app.middleware_stack or main.app.build_middleware_stack()
    while not isinstance(layer, BoundedRateLimiter):
        layer = layer.app
    assert layer is BoundedRateLimiter.get_instance()
    assert "build_middleware_stack" not in inspect.getsource(main.lifespan)


@pytest.mark.asyncio(loop_scope="session")
async def test_whoever_fails_to_sign_in_is_counted_by_their_line_too(client, monkeypatch):
    """Discord refuses the code each time. The limit of the route would answer the same before, so it is out of the way."""
    from app.main import login_tracker
    from app.middleware import rate_limit_auth
    from app.redis import redis_client
    from app.routers import auth

    async def refused(*_):
        raise HTTPException(400, "No")
    monkeypatch.setattr(auth, "exchange_discord_code", refused)
    monkeypatch.setattr(rate_limit_auth, "limit", 100)

    async def tries(address: str) -> int:
        await redis_client.setex("oauth_state:limits", 60, "1")
        return (await client.post("/auth/discord", params={"code": "x", "state": "limits"}, headers={"X-Forwarded-For": address})).status_code
    try:
        assert [await tries(f"2001:db8:1:2::{n}") for n in range(6)] == [400] * 5 + [429]
        assert await tries(ANOTHER_LINE) == 400
    finally:
        login_tracker.attempts.clear()
        login_tracker.lockouts.clear()
        await redis_client.delete("oauth_state:limits")
