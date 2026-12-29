"""Structured logging with strict automatic secret redaction for DBS TRADE."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "api_key",
    "apikey",
    "secret",
    "ea_secret",
    "ea_client_secret_once",
    "client_secret",
    "access_token",
    "refresh_token",
    "token",
    "ticket",
    "push_token",
    "authorization",
    "x-dbs-signature",
    "x-api-key",
    "x-goog-api-key",
    "encrypted_api_key",
    "jwt_secret_key",
    "secret_encryption_key",
}

SECRET_PATTERNS = [
    re.compile(r"(sk-[A-Za-z0-9_\-]{12,})"),
    re.compile(r"(sk-ant-[A-Za-z0-9_\-]{12,})"),
    re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"),
    re.compile(r"(Bearer\s+[A-Za-z0-9\-_\.]{16,})", re.IGNORECASE),
    re.compile(r"(eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"),
    re.compile(r"(wst_[A-Za-z0-9_\-]{16,})"),
    re.compile(r"((?:postgres(?:ql)?|redis)://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE),
]


def redact_string(text: str) -> str:
    result = text
    for pattern in SECRET_PATTERNS:
        if pattern.groups == 3:
            result = pattern.sub(r"\1[REDACTED]\3", result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


def redact_payload(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_KEYS:
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = redact_payload(item)
        return sanitized
    if isinstance(value, list):
        return [redact_payload(item) for item in value]
    if isinstance(value, str):
        return redact_string(value)
    return value


class RedactingJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
        }
        extra_data = getattr(record, "structured_data", None)
        if isinstance(extra_data, dict):
            payload["data"] = redact_payload(extra_data)
        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger("dbs_trade")
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(RedactingJsonFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger(name: str = "dbs_trade") -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)
