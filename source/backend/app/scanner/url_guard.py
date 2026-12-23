"""SSRF gates 1 and 2: URL syntax, DNS resolution and address classification.

Everything here is pure or explicitly async and side-effect free, so the whole
matrix is unit-testable without a browser. Decisions are made on resolved
``ipaddress`` objects, never on the URL string: ``http://2130706433/`` and
``http://0x7f.1/`` are the same address as ``http://127.0.0.1/``.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from app.core.errors import AppError, ErrorCode

MAX_URL_LENGTH = 2048
DNS_TIMEOUT_S = 3.0
DEFAULT_PORTS = {"http": 80, "https": 443}
ALLOWED_SCHEMES = frozenset(DEFAULT_PORTS)

#: Literal names that never need a DNS answer to be refused.
BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata",
        "instance-data",
        "kubernetes.default",
        "kubernetes.default.svc",
    }
)

BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".home.arpa",
    ".in-addr.arpa",
    ".ip6.arpa",
    ".svc",
)

_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_SIX_TO_FOUR = ipaddress.ip_network("2002::/16")


@dataclass(frozen=True, slots=True)
class ResolvedTarget:
    """A URL that passed gates 1 and 2."""

    requested_url: str
    url: str
    scheme: str
    host: str
    port: int
    addresses: tuple[str, ...]

    @property
    def origin(self) -> str:
        return f"{self.scheme}://{self.host}:{self.port}"


def _invalid(message: str, **details: str) -> AppError:
    return AppError(ErrorCode.INVALID_URL, message, status_code=400, details=dict(details))


def _blocked(message: str, **details: str) -> AppError:
    return AppError(ErrorCode.SSRF_BLOCKED, message, status_code=403, details=dict(details))


def normalise_host(raw_host: str) -> str:
    """Lowercase, drop brackets/trailing dots and apply IDNA."""
    host = raw_host.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    host = host.lower().rstrip(".")
    if not host:
        raise _invalid("The URL has no host.", reason="missing_host")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        # Underscores and other non-IDNA labels are legal in DNS but not IDNA.
        pass
    return host


def _legacy_ipv4(host: str) -> str | None:
    """Parse inet_aton-style forms: ``127.1``, ``2130706433``, ``0x7f.1``, ``0177.0.0.1``.

    Browsers accept these, so the guard must judge the same address the browser
    would connect to rather than passing the string to DNS.
    """
    parts = host.split(".")
    if not 1 <= len(parts) <= 4:
        return None

    values: list[int] = []
    for part in parts:
        if not part:
            return None
        try:
            if part.lower().startswith("0x"):
                values.append(int(part, 16))
            elif len(part) > 1 and part.startswith("0"):
                values.append(int(part, 8))
            elif part.isdigit():
                values.append(int(part, 10))
            else:
                return None
        except ValueError:
            return None

    if len(values) == 1:
        value = values[0]
        if value >= 256**4:
            return None
    elif len(values) == 2:
        if values[0] >= 256 or values[1] >= 256**3:
            return None
        value = (values[0] << 24) + values[1]
    elif len(values) == 3:
        if values[0] >= 256 or values[1] >= 256 or values[2] >= 256**2:
            return None
        value = (values[0] << 24) + (values[1] << 16) + values[2]
    else:
        if any(part >= 256 for part in values):
            return None
        value = (values[0] << 24) + (values[1] << 16) + (values[2] << 8) + values[3]

    return str(ipaddress.IPv4Address(value))


def coerce_ip_literal(host: str) -> str | None:
    """Return the canonical IP a browser would use for a literal, or ``None``."""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return _legacy_ipv4(host)


def classify_address(address: str) -> str | None:
    """Return a block reason for an address, or ``None`` when it is public.

    ``is_global`` is the primary gate; the explicit checks before it exist so the
    reason in the error message is precise and stable for tests.
    """
    cleaned = address.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError:
        return "unparseable address"

    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return classify_address(str(ip.ipv4_mapped))
        if ip.sixtofour is not None:
            embedded = classify_address(str(ip.sixtofour))
            return f"6to4 address embedding a {embedded}" if embedded else None
        if ip in _NAT64:
            embedded = classify_address(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
            return f"NAT64 address embedding a {embedded}" if embedded else None
        if ip.is_unspecified:
            return "unspecified IPv6 address"
        if ip.is_loopback:
            return "IPv6 loopback address"
        if ip.is_link_local:
            return "IPv6 link-local address"
        if ip.is_multicast:
            return "IPv6 multicast address"
    else:
        if ip.is_unspecified:
            return "unspecified address"
        if ip.is_loopback:
            return "loopback address"
        if ip.is_link_local:
            return "link-local address"
        if ip.is_multicast:
            return "multicast address"
        if ip.is_reserved:
            return "reserved address"
        if ip in _CGNAT:
            return "carrier-grade NAT address"

    if ip.is_private:
        return "private address"
    if not ip.is_global:
        return "non-public address"
    if ip in _SIX_TO_FOUR:
        return "6to4 address"
    return None


def parse_url(raw: str) -> tuple[str, str, int, str]:
    """Gate 1. Returns ``(normalised_url, scheme, port, host)`` or raises."""
    if not isinstance(raw, str):
        raise _invalid("The URL must be a string.", reason="not_a_string")

    value = raw.strip()
    if not value:
        raise _invalid("Enter a URL to scan.", reason="empty")
    if len(value) > MAX_URL_LENGTH:
        raise _invalid(
            f"The URL is longer than {MAX_URL_LENGTH} characters.",
            reason="too_long",
        )
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise _invalid("The URL contains control characters.", reason="control_characters")

    parts = urlsplit(value)
    scheme = parts.scheme.lower()
    if not scheme:
        raise _invalid(
            "Include the scheme, for example https://example.com/.",
            reason="missing_scheme",
        )
    if scheme not in ALLOWED_SCHEMES:
        raise AppError(
            ErrorCode.UNSUPPORTED_SCHEME,
            f"Only http:// and https:// URLs can be scanned, not {scheme!r}.",
            status_code=400,
            details={"scheme": scheme},
        )
    if parts.username or parts.password:
        raise _invalid(
            "Credentials in a URL are not accepted.",
            reason="userinfo",
        )
    if not parts.hostname:
        raise _invalid("The URL has no host.", reason="missing_host")

    host = normalise_host(parts.hostname)
    try:
        port = parts.port or DEFAULT_PORTS[scheme]
    except ValueError as exc:
        raise _invalid("The URL has an invalid port.", reason="invalid_port") from exc

    if host in BLOCKED_HOSTNAMES or any(
        host == suffix.lstrip(".") or host.endswith(suffix) for suffix in BLOCKED_HOST_SUFFIXES
    ):
        raise _blocked(
            f"Refusing to scan {host!r}: it is a local or internal hostname.",
            reason="blocked_hostname",
            host=host,
        )

    # Strip the fragment: it is never sent to the server and only confuses the record.
    normalized = urlunsplit((scheme, parts.netloc, parts.path or "/", parts.query, ""))
    return normalized, scheme, port, host


async def resolve_addresses(host: str, port: int, *, timeout: float = DNS_TIMEOUT_S) -> tuple[str, ...]:
    """Gate 2. Resolve A + AAAA records and return the unique addresses."""
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(host, port, type=socket.SOCK_STREAM),
            timeout=timeout,
        )
    except (TimeoutError, socket.gaierror, OSError, UnicodeError) as exc:
        raise AppError(
            ErrorCode.DNS_FAILURE,
            f"Could not resolve {host!r}. Check the hostname and your connection.",
            status_code=400,
            details={"host": host},
        ) from exc

    addresses = sorted({str(info[4][0]).split("%", 1)[0] for info in infos})
    if not addresses:
        raise AppError(
            ErrorCode.DNS_FAILURE,
            f"{host!r} did not resolve to any address.",
            status_code=400,
            details={"host": host},
        )
    return tuple(addresses)


async def validate_target(raw_url: str, *, allow_arbitrary: bool = True) -> ResolvedTarget:
    """Run gates 1 and 2 for the submitted URL."""
    normalized, scheme, port, host = parse_url(raw_url)

    if not allow_arbitrary:
        raise _blocked(
            "Arbitrary URL scanning is disabled on this instance. "
            "Use a bundled demo scan instead.",
            reason="arbitrary_url_scans_disabled",
        )

    literal = coerce_ip_literal(host)
    if literal is not None:
        addresses: tuple[str, ...] = (literal,)
    else:
        addresses = await resolve_addresses(host, port)

    for address in addresses:
        reason = classify_address(address)
        if reason is not None:
            raise _blocked(
                f"Refusing to scan {host!r}: it resolves to a {reason} ({address}).",
                reason=reason,
                host=host,
                address=address,
            )

    return ResolvedTarget(
        requested_url=raw_url,
        url=normalized,
        scheme=scheme,
        host=host,
        port=port,
        addresses=addresses,
    )


def fingerprint_for(rule_id: str, selectors: list[str]) -> str:
    """Stable issue identity across scans of the same page."""
    payload = f"{rule_id}|{'|'.join(sorted(selectors))}".encode()
    return "sha1:" + hashlib.sha1(payload).hexdigest()


__all__ = [
    "ALLOWED_SCHEMES",
    "BLOCKED_HOSTNAMES",
    "MAX_URL_LENGTH",
    "ResolvedTarget",
    "classify_address",
    "coerce_ip_literal",
    "fingerprint_for",
    "normalise_host",
    "parse_url",
    "resolve_addresses",
    "validate_target",
]
