"""Authentication, TOTP, and staff DTOs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=12)


class MagicLoginRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)


class TotpVerifyRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=12)


class TotpSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class StaffUserOut(BaseModel):
    id: int
    email: str
    display_name: str
    telegram_user_id: int | None
    role_slug: str
    role_name: str
    is_owner: bool
    is_active: bool
    totp_enabled: bool
    permissions: list[str]
    last_login_at: datetime | None
    created_at: datetime


class AuthMeResponse(BaseModel):
    user: StaffUserOut
    csrf_token: str


class StaffRoleOut(BaseModel):
    id: int
    slug: str
    name: str
    description: str
    is_system: bool
    permissions: list[str]


class CreateStaffRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=10, max_length=256)
    role_slug: str = Field(..., min_length=2, max_length=64)
    telegram_user_id: int | None = Field(default=None, gt=0)


class UpdateStaffRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    role_slug: str | None = Field(default=None, min_length=2, max_length=64)
    is_active: bool | None = None
    telegram_user_id: int | None = Field(default=None, gt=0)
