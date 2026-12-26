"""Pydantic schemas for Auth, Users, and Devices."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    timezone: str = Field(default="UTC", max_length=64)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    device_identifier: str | None = Field(default=None, max_length=128)
    device_name: str | None = Field(default=None, max_length=120)
    platform: str = Field(default="ANDROID", max_length=32)
    app_version: str = Field(default="1.0.0", max_length=32)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=512)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_at_utc: datetime
    user_id: str
    role: str


class UserMeResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    timezone: str
    is_active: bool
    is_verified: bool
    created_at: datetime


class UpdateUserRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)


class DeviceRegisterRequest(BaseModel):
    device_identifier: str = Field(min_length=3, max_length=128)
    device_name: str = Field(min_length=2, max_length=120)
    platform: str = Field(default="ANDROID", max_length=32)
    app_version: str = Field(default="1.0.0", max_length=32)
    push_token: str | None = Field(default=None, max_length=512)


class DeviceResponse(BaseModel):
    id: str
    device_identifier: str
    device_name: str
    platform: str
    app_version: str
    last_seen_at: datetime
    is_trusted: bool
