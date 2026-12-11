"""User profile and DPDP Act 2023 compliance endpoints (consent, export, delete)."""

from datetime import UTC, datetime

from fastapi import APIRouter, Response, status
from sqlalchemy import select, update

from app.core.security import clear_auth_cookies
from app.models import (
    AIGeneration,
    AuditLog,
    Listing,
    Order,
    RefreshToken,
    SellerProfile,
    User,
)
from app.modules.auth.dependencies import AppSettings, CurrentUser, DbSession
from app.modules.auth.service import write_audit_log
from app.modules.users.schemas import (
    ConsentOut,
    DataExportOut,
    UserProfileOut,
    UserProfileUpdate,
)

router = APIRouter(prefix="/api/v1/users", tags=["users"])


def _user_out(user: User) -> UserProfileOut:
    return UserProfileOut(
        id=user.id,
        role=user.role,
        email=user.email,
        phone=user.phone,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        is_active=user.is_active,
        consent_given_at=user.consent_given_at,
        created_at=user.created_at,
    )


@router.get("/me", response_model=UserProfileOut)
async def get_me(current_user: CurrentUser) -> UserProfileOut:
    """Fetch current user profile."""
    return _user_out(current_user)


@router.patch("/me", response_model=UserProfileOut)
async def update_me(
    payload: UserProfileUpdate,
    current_user: CurrentUser,
    db: DbSession,
) -> UserProfileOut:
    """Update mutable profile attributes."""
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.preferred_language is not None:
        current_user.preferred_language = payload.preferred_language

    await write_audit_log(
        db,
        actor_id=current_user.id,
        action="user.profile_updated",
        resource_type="user",
        resource_id=str(current_user.id),
    )
    await db.commit()
    await db.refresh(current_user)
    return _user_out(current_user)


@router.post("/me/consent", response_model=ConsentOut)
async def record_consent(
    current_user: CurrentUser,
    db: DbSession,
) -> ConsentOut:
    """Record explicit DPDP Act 2023 data processing consent."""
    now = datetime.now(UTC)
    current_user.consent_given_at = now
    await write_audit_log(
        db,
        actor_id=current_user.id,
        action="user.consent_recorded",
        resource_type="user",
        resource_id=str(current_user.id),
    )
    await db.commit()
    return ConsentOut(consented=True, consent_given_at=now)


@router.get("/me/export", response_model=DataExportOut)
async def export_my_data(
    current_user: CurrentUser,
    db: DbSession,
) -> DataExportOut:
    """Export all personal and transactional records for DPDP Act 2023 portability."""
    seller_profile = await db.scalar(
        select(SellerProfile).where(
            SellerProfile.user_id == current_user.id, SellerProfile.deleted_at.is_(None)
        )
    )
    listings = (
        await db.scalars(
            select(Listing).where(
                Listing.seller_id == current_user.id, Listing.deleted_at.is_(None)
            )
        )
    ).all()
    orders = (
        await db.scalars(
            select(Order).where(Order.buyer_id == current_user.id, Order.deleted_at.is_(None))
        )
    ).all()
    generations = (
        await db.scalars(select(AIGeneration).where(AIGeneration.seller_id == current_user.id))
    ).all()
    audits = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.actor_id == current_user.id)
            .order_by(AuditLog.created_at.desc())
            .limit(200)
        )
    ).all()

    await write_audit_log(
        db,
        actor_id=current_user.id,
        action="user.data_exported",
        resource_type="user",
        resource_id=str(current_user.id),
    )
    await db.commit()

    return DataExportOut(
        exported_at=datetime.now(UTC),
        user={
            "id": str(current_user.id),
            "role": current_user.role,
            "email": current_user.email,
            "phone": current_user.phone,
            "full_name": current_user.full_name,
            "preferred_language": current_user.preferred_language,
            "consent_given_at": (
                current_user.consent_given_at.isoformat() if current_user.consent_given_at else None
            ),
            "created_at": current_user.created_at.isoformat(),
        },
        seller_profile=(
            {
                "id": str(seller_profile.id),
                "shop_name": seller_profile.shop_name,
                "craft_tradition": seller_profile.craft_tradition,
                "district": seller_profile.district,
                "state": seller_profile.state,
                "pincode": seller_profile.pincode,
            }
            if seller_profile
            else None
        ),
        listings=[
            {
                "id": str(item.id),
                "slug": item.slug,
                "status": item.status,
                "title_en": item.title_en,
                "title_hi": item.title_hi,
                "title_ta": item.title_ta,
                "price_paise": item.price_paise,
            }
            for item in listings
        ],
        orders=[
            {
                "id": str(order.id),
                "order_number": order.order_number,
                "status": order.status,
                "total_paise": order.total_paise,
                "created_at": order.created_at.isoformat(),
            }
            for order in orders
        ],
        ai_generations=[
            {
                "id": str(gen.id),
                "status": gen.status,
                "prompt_version": gen.prompt_version,
                "model": gen.model,
                "source_language": gen.source_language,
                "created_at": gen.created_at.isoformat(),
            }
            for gen in generations
        ],
        audit_logs=[
            {
                "id": str(entry.id),
                "action": entry.action,
                "resource_type": entry.resource_type,
                "created_at": entry.created_at.isoformat(),
            }
            for entry in audits
        ],
    )


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_account(
    response: Response,
    current_user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
) -> None:
    """Soft-delete and anonymize personal data under DPDP Act 2023."""
    now = datetime.now(UTC)
    current_user.full_name = "Deleted User"
    current_user.email = None
    current_user.phone = None
    current_user.password_hash = None
    current_user.legacy_password_hash = None
    current_user.legacy_password_salt = None
    current_user.is_active = False
    current_user.deleted_at = now

    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.execute(
        update(SellerProfile)
        .where(SellerProfile.user_id == current_user.id, SellerProfile.deleted_at.is_(None))
        .values(deleted_at=now)
    )
    await db.execute(
        update(Listing)
        .where(Listing.seller_id == current_user.id, Listing.deleted_at.is_(None))
        .values(status="archived", deleted_at=now)
    )
    await write_audit_log(
        db,
        actor_id=current_user.id,
        action="user.account_deleted",
        resource_type="user",
        resource_id=str(current_user.id),
    )
    await db.commit()
    clear_auth_cookies(response, settings)
