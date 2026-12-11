"""Pydantic schemas for user profile and DPDP Act 2023 endpoints."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class UserProfileUpdate(BaseModel):
    """Editable user profile fields."""

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    preferred_language: Literal["en", "hi", "ta"] | None = None


class UserProfileOut(BaseModel):
    """User account representation."""

    id: UUID
    role: str
    email: str | None
    phone: str | None
    full_name: str
    preferred_language: str
    is_active: bool
    consent_given_at: datetime | None
    created_at: datetime


class ConsentOut(BaseModel):
    """Consent recording acknowledgement."""

    consented: bool
    consent_given_at: datetime


class DataExportOut(BaseModel):
    """DPDP Act 2023 portable personal data export."""

    exported_at: datetime
    user: dict[str, Any]
    seller_profile: dict[str, Any] | None
    listings: list[dict[str, Any]]
    orders: list[dict[str, Any]]
    ai_generations: list[dict[str, Any]]
    audit_logs: list[dict[str, Any]]
