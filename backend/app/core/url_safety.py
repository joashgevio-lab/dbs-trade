"""Strict outbound URL validation to prevent SSRF on custom AI provider endpoints (DBS-SEC-013 + SEC-002)."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

from fastapi import HTTPException, status

_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
}
_ALLOWED_HTTPS_PORTS = {None, 443}


def _is_public_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False

    if isinstance(addr, ipaddress.IPv6Address):
        # Unwrap IPv4-mapped (::ffff:a.b.c.d), 6to4, Teredo, and NAT64 prefixes
        if addr.ipv4_mapped is not None:
            return _is_public_ip(str(addr.ipv4_mapped))
        if addr.sixtofour is not None and not _is_public_ip(str(addr.sixtofour)):
            return False
        if addr.teredo is not None:
            server_ip, client_ip = addr.teredo
            if not _is_public_ip(str(server_ip)) or not _is_public_ip(str(client_ip)):
                return False
        if addr in _NAT64_WELL_KNOWN or addr in _NAT64_LOCAL:
            embedded_v4 = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
            return _is_public_ip(str(embedded_v4))

    return bool(
        addr.is_global
        and not addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_reserved
        and not addr.is_unspecified
    )


def _validate_url_syntax(url: str | None, *, provider_slug: str) -> tuple[str | None, str, int, bool]:
    """Validate URL syntax, scheme, port, query/fragment, hostname, and literal IP.

    Returns (cleaned_url, hostname, port, is_literal_ip).
    """
    if url is None or not url.strip():
        if provider_slug == "custom":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Custom provider requires a valid HTTPS custom_base_url",
            )
        return None, "", 443, False

    if provider_slug != "custom":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url is only permitted for the 'custom' provider",
        )

    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)

    if parsed.scheme.lower() != "https":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url must use https://",
        )
    if parsed.username or parsed.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url must not contain embedded credentials",
        )
    if parsed.query or parsed.fragment:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url must not contain query parameters or fragments",
        )
    try:
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url contains an invalid port",
        ) from exc

    if port not in _ALLOWED_HTTPS_PORTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url must use standard HTTPS port 443",
        )

    # Strip trailing DNS root dot so 'localhost.' or 'metadata.google.internal.' cannot bypass blocklist
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if (
        not hostname
        or hostname in _BLOCKED_HOSTNAMES
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
        or hostname.endswith(".localhost")
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url host is not allowed (internal/local host blocked)",
        )

    try:
        ipaddress.ip_address(hostname)
        if not _is_public_ip(hostname):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="custom_base_url must not target private, loopback, or metadata IP addresses",
            )
        return cleaned, hostname, port or 443, True
    except ValueError:
        return cleaned, hostname, port or 443, False


def validate_custom_ai_base_url(
    url: str | None,
    *,
    provider_slug: str,
    resolve_dns: bool = True,
) -> str | None:
    """Validate optional custom_base_url against SSRF & cross-provider overrides."""
    cleaned, hostname, port, is_literal_ip = _validate_url_syntax(url, provider_slug=provider_slug)
    if cleaned is None or is_literal_ip or not resolve_dns:
        return cleaned

    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url hostname could not be resolved",
        ) from exc

    resolved_ips = {str(info[4][0]) for info in infos if info and info[4]}
    if not resolved_ips or any(not _is_public_ip(ip) for ip in resolved_ips):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url resolves to a non-public IP address (SSRF blocked)",
        )
    return cleaned


async def async_validate_custom_ai_base_url(
    url: str | None,
    *,
    provider_slug: str,
    resolve_dns: bool = True,
) -> str | None:
    """Non-blocking runtime SSRF validation (prevents event-loop stalls & stored DNS rebinding)."""
    cleaned, hostname, port, is_literal_ip = _validate_url_syntax(url, provider_slug=provider_slug)
    if cleaned is None or is_literal_ip or not resolve_dns:
        return cleaned

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url hostname could not be resolved",
        ) from exc

    resolved_ips = {str(info[4][0]) for info in infos if info and info[4]}
    if not resolved_ips or any(not _is_public_ip(ip) for ip in resolved_ips):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url resolves to a non-public IP address (SSRF blocked)",
        )
    return cleaned
