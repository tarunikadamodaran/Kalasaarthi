"""Seller profile schemas and routes."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.db import new_uuid7
from app.models import SellerProfile, User
from app.modules.auth.dependencies import DbSession, require_roles
from app.modules.auth.service import write_audit_log

router = APIRouter(prefix="/api/v1/sellers", tags=["sellers"])

SellerUser = Annotated[User, Depends(require_roles("seller", "admin"))]


class SellerProfileUpsert(BaseModel):
    """Seller storefront creation/update payload."""

    shop_name: str = Field(min_length=2, max_length=150)
    craft_tradition: str | None = Field(default=None, max_length=120)
    bio: str | None = Field(default=None, max_length=1000)
    district: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")


class SellerProfileOut(BaseModel):
    """Seller storefront profile representation."""

    id: UUID
    user_id: UUID
    shop_name: str
    craft_tradition: str | None
    bio: str | None
    district: str | None
    state: str | None
    pincode: str | None
    is_verified: bool
    created_at: datetime


def _to_out(profile: SellerProfile) -> SellerProfileOut:
    return SellerProfileOut(
        id=profile.id,
        user_id=profile.user_id,
        shop_name=profile.shop_name,
        craft_tradition=profile.craft_tradition,
        bio=profile.bio,
        district=profile.district,
        state=profile.state,
        pincode=profile.pincode,
        is_verified=profile.is_verified,
        created_at=profile.created_at,
    )


@router.get("/me", response_model=SellerProfileOut)
async def get_my_seller_profile(
    current_user: SellerUser,
    db: DbSession,
) -> SellerProfileOut:
    """Return the authenticated seller's storefront profile."""
    profile = await db.scalar(
        select(SellerProfile).where(
            SellerProfile.user_id == current_user.id, SellerProfile.deleted_at.is_(None)
        )
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not configured yet",
        )
    return _to_out(profile)


@router.put("/me", response_model=SellerProfileOut)
async def upsert_my_seller_profile(
    payload: SellerProfileUpsert,
    current_user: SellerUser,
    db: DbSession,
) -> SellerProfileOut:
    """Create or update the authenticated seller's storefront profile."""
    profile = await db.scalar(
        select(SellerProfile).where(
            SellerProfile.user_id == current_user.id, SellerProfile.deleted_at.is_(None)
        )
    )
    if profile is None:
        profile = SellerProfile(
            id=new_uuid7(),
            user_id=current_user.id,
            shop_name=payload.shop_name.strip(),
            craft_tradition=payload.craft_tradition,
            bio=payload.bio,
            district=payload.district,
            state=payload.state,
            pincode=payload.pincode,
        )
        db.add(profile)
        action = "seller.profile_created"
    else:
        profile.shop_name = payload.shop_name.strip()
        profile.craft_tradition = payload.craft_tradition
        profile.bio = payload.bio
        profile.district = payload.district
        profile.state = payload.state
        profile.pincode = payload.pincode
        action = "seller.profile_updated"

    await write_audit_log(
        db,
        actor_id=current_user.id,
        action=action,
        resource_type="seller_profile",
        resource_id=str(profile.id),
    )
    await db.commit()
    await db.refresh(profile)
    return _to_out(profile)
