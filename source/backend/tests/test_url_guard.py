"""SSRF gates 1 and 2: syntax, hostnames, address classes and the kill switch."""

from __future__ import annotations

import pytest

from app.core.errors import AppError, ErrorCode
from app.scanner import url_guard
from app.scanner.url_guard import classify_address, parse_url, validate_target


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,<h1>x</h1>",
    ],
)
def test_non_http_schemes_are_rejected(url: str) -> None:
    with pytest.raises(AppError) as caught:
        parse_url(url)
    assert caught.value.code is ErrorCode.UNSUPPORTED_SCHEME
    assert caught.value.status_code == 400


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "example.com",
        "http://",
        "http://user:pass@example.com/",
        "http://example.com/\nnext",
        "https://" + "a" * 2100,
    ],
)
def test_malformed_urls_are_rejected(url: str) -> None:
    with pytest.raises(AppError) as caught:
        parse_url(url)
    assert caught.value.code is ErrorCode.INVALID_URL


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://LOCALHOST:3000/admin",
        "http://app.localhost/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://printer.local/",
        "http://build.internal/",
        "http://localhost./",
    ],
)
def test_internal_hostnames_are_rejected_before_dns(url: str) -> None:
    with pytest.raises(AppError) as caught:
        parse_url(url)
    # ``localhost.`` is normalised to the blocked literal, the rest match a suffix.
    assert caught.value.code is ErrorCode.SSRF_BLOCKED
    assert caught.value.status_code == 403


@pytest.mark.parametrize(
    ("address", "reason"),
    [
        ("127.0.0.1", "loopback"),
        ("127.1.2.3", "loopback"),
        ("10.0.0.5", "private"),
        ("192.168.1.10", "private"),
        ("172.16.0.1", "private"),
        ("169.254.169.254", "link-local"),
        ("0.0.0.0", "unspecified"),
        ("100.64.1.1", "carrier-grade NAT"),
        ("224.0.0.1", "multicast"),
    ],
)
def test_address_classification(address: str, reason: str) -> None:
    assert reason in (classify_address(address) or "")


@pytest.mark.parametrize(
    ("address", "reason"),
    [
        ("::1", "loopback"),
        ("fe80::1", "link-local"),
        ("fd00::1", "private"),
        ("::ffff:127.0.0.1", "loopback"),
        ("::", "unspecified"),
    ],
)
def test_ipv6_classification(address: str, reason: str) -> None:
    assert reason in (classify_address(address) or "")


def test_legacy_ipv4_forms_are_canonicalised() -> None:
    from app.scanner.url_guard import coerce_ip_literal

    assert coerce_ip_literal("2130706433") == "127.0.0.1"
    assert coerce_ip_literal("0x7f.1") == "127.0.0.1"
    assert coerce_ip_literal("127.1") == "127.0.0.1"
    assert coerce_ip_literal("0177.0.0.1") == "127.0.0.1"
    assert coerce_ip_literal("example.com") is None


def test_public_address_is_allowed() -> None:
    assert classify_address("93.184.216.34") is None
    assert classify_address("2606:2800:220:1:248:1893:25c8:1946") is None


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8000/api/v1/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://10.1.2.3/",
        "http://0.0.0.0/",
        "http://2130706433/",  # decimal form of 127.0.0.1
        "http://0x7f.1/",  # hex form
        "http://127.1/",  # short form
    ],
)
async def test_loopback_and_private_targets_are_blocked(url: str) -> None:
    with pytest.raises(AppError) as caught:
        await validate_target(url, allow_arbitrary=True)
    assert caught.value.code is ErrorCode.SSRF_BLOCKED
    assert caught.value.status_code == 403


async def test_hostname_resolving_to_a_private_address_is_blocked(monkeypatch) -> None:
    async def fake_resolve(host: str, port: int, **_kwargs) -> tuple[str, ...]:
        assert host == "internal.example.com"
        return ("10.0.0.7",)

    monkeypatch.setattr(url_guard, "resolve_addresses", fake_resolve)

    with pytest.raises(AppError) as caught:
        await validate_target("http://internal.example.com/", allow_arbitrary=True)
    assert caught.value.code is ErrorCode.SSRF_BLOCKED
    # The reason names the class, not the string that was submitted.
    assert "private address" in caught.value.message


async def test_hostname_resolving_to_a_public_address_is_allowed(monkeypatch) -> None:
    async def fake_resolve(host: str, port: int, **_kwargs) -> tuple[str, ...]:
        return ("93.184.216.34",)

    monkeypatch.setattr(url_guard, "resolve_addresses", fake_resolve)

    target = await validate_target("http://example.com/", allow_arbitrary=True)
    assert target.host == "example.com"
    assert target.addresses == ("93.184.216.34",)
    assert target.url == "http://example.com/"


async def test_dns_failure_is_its_own_code(monkeypatch) -> None:
    async def fake_resolve(host: str, port: int, **_kwargs) -> tuple[str, ...]:
        raise AppError(ErrorCode.DNS_FAILURE, f"Could not resolve {host!r}.", status_code=400)

    monkeypatch.setattr(url_guard, "resolve_addresses", fake_resolve)

    with pytest.raises(AppError) as caught:
        await validate_target("https://does-not-exist.example/", allow_arbitrary=True)
    assert caught.value.code is ErrorCode.DNS_FAILURE


async def test_arbitrary_url_scanning_kill_switch() -> None:
    with pytest.raises(AppError) as caught:
        await validate_target("https://example.com/", allow_arbitrary=False)
    assert caught.value.code is ErrorCode.SSRF_BLOCKED
    assert "disabled" in caught.value.message.lower()


def test_url_is_normalised_and_fragment_dropped() -> None:
    normalized, scheme, port, host = parse_url("HTTPS://Example.COM/path?q=1#section")
    assert scheme == "https"
    assert port == 443
    assert host == "example.com"
    assert normalized == "https://Example.COM/path?q=1"
