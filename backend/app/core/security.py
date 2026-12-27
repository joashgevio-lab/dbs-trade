"""DBS TRADE Security Primitives: Password Hashing, JWT, Refresh Tokens, Secret Encryption, EA HMAC."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import socket
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings

_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
)


def hash_password(plain_password: str) -> str:
    if len(plain_password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_secure_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str | bytes) -> str:
    data = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def create_access_token(
    *,
    user_id: str,
    role: str,
    session_id: str,
    settings: Settings | None = None,
) -> tuple[str, datetime]:
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=cfg.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": user_id,
        "role": role,
        "sid": session_id,
        "jti": str(uuid.uuid4()),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)
    return token, expires_at


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    payload = jwt.decode(token, cfg.jwt_secret_key, algorithms=[cfg.jwt_algorithm])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Token is not an access token")
    return payload


class SecretCipher:
    """Encrypts/decrypts sensitive BYOK API keys and EA connection secrets at rest."""

    def __init__(self, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        self._fernet = Fernet(cfg.fernet_key_bytes)

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            raise ValueError("Cannot encrypt empty secret")
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Failed to decrypt stored secret") from exc


def mask_secret(secret: str) -> str:
    """Return a non-reversible display mask. Never returns full secret."""
    clean = secret.strip()
    if len(clean) <= 8:
        return "****"
    return f"{clean[:4]}...{clean[-4:]}"


def compute_ea_signature(
    *,
    secret: str,
    method: str,
    path: str,
    timestamp: str,
    nonce: str,
    body: bytes,
) -> str:
    body_hash = sha256_hex(body)
    canonical = f"{method.upper()}\n{path}\n{timestamp}\n{nonce}\n{body_hash}".encode()
    return hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


def verify_ea_signature(
    *,
    secret: str,
    method: str,
    path: str,
    timestamp: str,
    nonce: str,
    body: bytes,
    provided_signature: str,
) -> bool:
    expected = compute_ea_signature(
        secret=secret,
        method=method,
        path=path,
        timestamp=timestamp,
        nonce=nonce,
        body=body,
    )
    return hmac.compare_digest(expected, provided_signature.strip().lower())


def validate_custom_ai_base_url(url: str, *, provider_slug: str) -> str:
    """Validate user-supplied AI custom_base_url against SSRF (DBS-SEC-013).

    Only permitted for `provider_slug == 'custom'`, requires `https://`, no embedded credentials,
    and resolves DNS to verify all target IPs are globally routable.
    """
    if provider_slug != "custom":
        raise ValueError("custom_base_url is only permitted for the 'custom' AI provider")

    clean = url.strip().rstrip("/")
    parsed = urlparse(clean)
    if parsed.scheme.lower() != "https":
        raise ValueError("custom_base_url must use https://")
    if parsed.username or parsed.password:
        raise ValueError("custom_base_url must not contain embedded credentials")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("custom_base_url host is not permitted")

    # Direct IP literal check first
    try:
        ip_obj = ipaddress.ip_address(host)
        if not ip_obj.is_global:
            raise ValueError("custom_base_url must resolve to a public global IP address")
        return clean
    except ValueError as exc:
        if "public global IP" in str(exc):
            raise

    # DNS resolution check (reject private/loopback/link-local/reserved IPs)
    port = parsed.port or 443
    try:
        addr_infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Unable to resolve custom_base_url host: {host}") from exc

    if not addr_infos:
        raise ValueError(f"No IP addresses resolved for custom_base_url host: {host}")

    for info in addr_infos:
        ip_str = str(info[4][0])
        ip_obj = ipaddress.ip_address(ip_str)
        if not ip_obj.is_global:
            raise ValueError("custom_base_url resolved to a non-global/private IP address")

    return clean
