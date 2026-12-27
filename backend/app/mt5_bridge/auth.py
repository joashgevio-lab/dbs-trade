"""HMAC-SHA256 + Timestamp + Anti-Replay Nonce authentication for MT5 EA endpoints."""

from __future__ import annotations

import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import nonce_guard
from app.core.security import SecretCipher, verify_ea_signature
from app.database.session import get_db
from app.models.entities import BrokerAccount, MT5Connection


@dataclass
class EAAuthContext:
    connection: MT5Connection
    account: BrokerAccount
    raw_body: bytes


async def verify_ea_request(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> EAAuthContext:
    settings = get_settings()
    client_id = request.headers.get("X-DBS-Client-Id", "").strip()
    timestamp_str = request.headers.get("X-DBS-Timestamp", "").strip()
    nonce = request.headers.get("X-DBS-Nonce", "").strip()
    signature = request.headers.get("X-DBS-Signature", "").strip()

    if not client_id or not timestamp_str or not nonce or not signature:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing required EA HMAC authentication headers",
        )

    try:
        ts_val = int(timestamp_str)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-DBS-Timestamp header",
        ) from exc

    now_epoch = int(time.time())
    if abs(now_epoch - ts_val) > settings.ea_timestamp_tolerance_seconds:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="EA request timestamp outside allowed drift window",
        )

    res = await db.execute(
        select(MT5Connection).where(MT5Connection.ea_client_id == client_id)
    )
    conn = res.scalar_one_or_none()
    if conn is None or conn.connection_status == "REVOKED":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unknown or revoked EA client ID",
        )

    account = await db.get(BrokerAccount, conn.broker_account_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked broker account not found")

    raw_body = await request.body()
    secret = SecretCipher().decrypt(conn.ea_secret_encrypted)
    valid = verify_ea_signature(
        secret=secret,
        method=request.method,
        path=request.url.path,
        timestamp=timestamp_str,
        nonce=nonce,
        body=raw_body,
        provided_signature=signature,
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid EA HMAC signature",
        )

    # DBS-SEC-003: Record nonce persistently ONLY after HMAC signature verification succeeds
    is_fresh = await nonce_guard.check_and_record_persistent(
        db,
        client_id=client_id,
        nonce=nonce,
    )
    if not is_fresh:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Replay detected: duplicate X-DBS-Nonce",
        )

    return EAAuthContext(connection=conn, account=account, raw_body=raw_body)
