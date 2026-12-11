"""Pydantic schemas for authentication endpoints."""

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize_phone(raw: str) -> str:
    """Normalize 10-digit Indian numbers or E.164 strings to canonical E.164."""
    cleaned = re.sub(r"[\s\-()]", "", raw.strip())
    if re.fullmatch(r"[6-9]\d{9}", cleaned):
        cleaned = f"+91{cleaned}"
    elif re.fullmatch(r"91[6-9]\d{9}", cleaned):
        cleaned = f"+{cleaned}"
    if not PHONE_RE.fullmatch(cleaned):
        raise ValueError("Phone number must be valid E.164 format (e.g. +919876543210)")
    return cleaned


class BuyerRegisterRequest(BaseModel):
    """Buyer email + password registration payload."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    preferred_language: Literal["en", "hi", "ta"] = "en"
    accepted_terms: bool = True


class BuyerLoginRequest(BaseModel):
    """Email + password login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class OtpRequestPayload(BaseModel):
    """Artisan phone OTP request payload."""

    phone: str
    preferred_language: Literal["en", "hi", "ta"] = "en"

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        return normalize_phone(value)


class OtpVerifyPayload(BaseModel):
    """Artisan phone OTP verification payload."""

    phone: str
    code: str = Field(pattern=r"^\d{6}$")
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    preferred_language: Literal["en", "hi", "ta"] = "en"
    accepted_terms: bool = True

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        return normalize_phone(value)


class AuthUserOut(BaseModel):
    """Public authenticated user representation."""

    id: UUID
    role: str
    email: str | None
    phone: str | None
    full_name: str
    preferred_language: str
    consent_given_at: datetime | None


class AuthSessionResponse(BaseModel):
    """Response returned on successful login, registration, or token refresh."""

    user: AuthUserOut
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    csrf_token: str


class OtpDispatchResponse(BaseModel):
    """Response returned after OTP dispatch."""

    sent: bool
    expires_in_seconds: int
