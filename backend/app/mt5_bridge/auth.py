"""HMAC-SHA256 + Timestamp + Persistent Anti-Replay Nonce authentication for MT5 EA endpoints."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import nonce_guard
from app.core.security import SecretCipher, verify_ea_signature
from app.database.session import get_db
from app.models.entities import BrokerAccount, EANonce, MT5Connection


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
    if len(raw_body) > 1_048_576:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="EA request payload exceeds 1 MB limit",
        )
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

    # DBS-SEC-003: Record anti-replay nonce ONLY AFTER HMAC verification succeeds,
    # backed by both Redis/memory fast-path and persistent DB unique constraint.
    if not nonce_guard.check_and_record(client_id, nonce):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Replay detected: duplicate X-DBS-Nonce",
        )

    now_dt = datetime.now(UTC)
    # Opportunistic pruning (~2% of calls) avoids write-lock contention on every EA request (SEC-026)
    if (now_epoch % 50) == 0:
        await db.execute(delete(EANonce).where(EANonce.expires_at < now_dt))
    existing_nonce = await db.execute(
        select(EANonce.id).where(
            EANonce.ea_client_id == client_id,
            EANonce.nonce == nonce,
        )
    )
    if existing_nonce.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Replay detected: duplicate X-DBS-Nonce",
        )
    try:
        async with db.begin_nested():
            db.add(
                EANonce(
                    ea_client_id=client_id,
                    nonce=nonce,
                    expires_at=now_dt + timedelta(seconds=max(120, settings.ea_timestamp_tolerance_seconds * 4)),
                )
            )
            await db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Replay detected: duplicate X-DBS-Nonce",
        ) from exc

    return EAAuthContext(connection=conn, account=account, raw_body=raw_body)
