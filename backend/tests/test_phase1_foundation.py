"""Phase 1 Automated Tests: Foundation, Auth, Refresh Token Rotation/Reuse, Encryption, Redaction, Health."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.logging import redact_payload, redact_string
from app.core.security import SecretCipher, compute_ea_signature, mask_secret, verify_ea_signature


@pytest.mark.asyncio
async def test_health_endpoint_and_security_headers(client: AsyncClient):
    resp = await client.get("/api/v1/system/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["app_name"] == "DBS TRADE"
    assert body["status"] == "healthy"
    assert body["components"]["single_active_trade_cycle_enforced"] is True
    assert body["components"]["market_order_enabled"] is False
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"


@pytest.mark.asyncio
async def test_register_login_me_and_refresh_rotation_reuse_detection(client: AsyncClient):
    # Register
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "trader@dbstrade.com",
            "password": "StrongPassword!123",
            "full_name": "DBS Trader",
            "timezone": "Asia/Jakarta",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["email"] == "trader@dbstrade.com"

    # Login
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "trader@dbstrade.com",
            "password": "StrongPassword!123",
            "device_identifier": "pixel-9-pro-01",
            "device_name": "Pixel 9 Pro",
        },
    )
    assert login.status_code == 200
    tokens1 = login.json()
    assert tokens1["access_token"]
    assert tokens1["refresh_token"]

    # Fetch /users/me
    me = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {tokens1['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["timezone"] == "Asia/Jakarta"

    # Rotate refresh token (token1 -> token2)
    ref1 = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens1["refresh_token"]},
    )
    assert ref1.status_code == 200
    tokens2 = ref1.json()
    assert tokens2["refresh_token"] != tokens1["refresh_token"]

    # Reuse old refresh token1 -> MUST fail and revoke entire family (including tokens2)
    reuse = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens1["refresh_token"]},
    )
    assert reuse.status_code == 401
    assert "reuse" in reuse.json()["detail"].lower()

    # Now even tokens2 MUST be revoked!
    ref2 = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens2["refresh_token"]},
    )
    assert ref2.status_code == 401

    # Access token from revoked family session is also rejected
    me_after = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {tokens2['access_token']}"},
    )
    assert me_after.status_code == 401


@pytest.mark.asyncio
async def test_device_management_and_logout(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "device@dbstrade.com",
            "password": "StrongPassword!123",
            "full_name": "Device User",
        },
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "device@dbstrade.com",
            "password": "StrongPassword!123",
            "device_identifier": "android-001",
            "device_name": "Xiaomi 14",
        },
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    devs = await client.get("/api/v1/devices", headers=headers)
    assert devs.status_code == 200
    assert len(devs.json()) == 1

    logout = await client.post("/api/v1/auth/logout", json={}, headers=headers)
    assert logout.status_code == 200

    # Access token after logout is rejected
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 401


def test_secret_encryption_masking_redaction_and_hmac():
    cipher = SecretCipher()
    raw_key = "sk-proj-supersecretkey1234567890"
    enc = cipher.encrypt(raw_key)
    assert raw_key not in enc
    assert cipher.decrypt(enc) == raw_key
    assert mask_secret(raw_key) == "sk-p...7890"

    # Log redaction
    redacted = redact_payload({"api_key": raw_key, "nested": {"authorization": "Bearer abcdefghijklmnopqrstuv"}})
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["nested"]["authorization"] == "[REDACTED]"
    assert "[REDACTED]" in redact_string(f"Error calling provider with key {raw_key}")

    # EA HMAC signature
    sig = compute_ea_signature(
        secret="ea-secret-xyz",
        method="POST",
        path="/api/v1/mt5/ea/heartbeat",
        timestamp="1798278689",
        nonce="nonce-123",
        body=b'{"balance":10000}',
    )
    assert verify_ea_signature(
        secret="ea-secret-xyz",
        method="POST",
        path="/api/v1/mt5/ea/heartbeat",
        timestamp="1798278689",
        nonce="nonce-123",
        body=b'{"balance":10000}',
        provided_signature=sig,
    )
    assert not verify_ea_signature(
        secret="ea-secret-xyz",
        method="POST",
        path="/api/v1/mt5/ea/heartbeat",
        timestamp="1798278689",
        nonce="nonce-123",
        body=b'{"balance":99999}',
        provided_signature=sig,
    )
