"""Strict outbound URL validation to prevent SSRF on custom AI provider endpoints."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from fastapi import HTTPException, status


def _is_public_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return bool(
        addr.is_global
        and not addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_reserved
        and not addr.is_unspecified
    )


def validate_custom_ai_base_url(
    url: str | None,
    *,
    provider_slug: str,
    resolve_dns: bool = True,
) -> str | None:
    """Validate optional custom_base_url against SSRF & cross-provider overrides."""
    if url is None or not url.strip():
        if provider_slug == "custom":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Custom provider requires a valid HTTPS custom_base_url",
            )
        return None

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

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="custom_base_url host is not allowed (internal/local host blocked)",
        )

    # Check literal IP first
    try:
        ipaddress.ip_address(hostname)
        if not _is_public_ip(hostname):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="custom_base_url must not target private, loopback, or metadata IP addresses",
            )
        return cleaned
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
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
