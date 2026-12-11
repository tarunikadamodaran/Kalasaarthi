"""Admin RBAC endpoints for audit logs and seller verification."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select

from app.models import AuditLog, SellerProfile, User
from app.modules.auth.dependencies import DbSession, require_roles
from app.modules.auth.service import write_audit_log

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

AdminUser = Annotated[User, Depends(require_roles("admin"))]


class AuditLogOut(BaseModel):
    """Serialized audit log record."""

    id: UUID
    actor_id: UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    ip_address: str | None
    metadata_json: dict[str, Any]
    created_at: datetime


@router.get("/audit-logs", response_model=list[AuditLogOut])
async def list_audit_logs(
    _: AdminUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AuditLogOut]:
    """List recent security and compliance audit entries."""
    rows = (
        await db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    ).all()
    return [
        AuditLogOut(
            id=row.id,
            actor_id=row.actor_id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            ip_address=row.ip_address,
            metadata_json=row.metadata_json,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.patch("/sellers/{seller_profile_id}/verify")
async def verify_seller_profile(
    seller_profile_id: UUID,
    admin_user: AdminUser,
    db: DbSession,
    verified: bool = True,
) -> dict[str, Any]:
    """Toggle verification badge on a seller profile."""
    profile = await db.scalar(
        select(SellerProfile).where(
            SellerProfile.id == seller_profile_id, SellerProfile.deleted_at.is_(None)
        )
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found",
        )
    profile.is_verified = verified
    await write_audit_log(
        db,
        actor_id=admin_user.id,
        action="admin.seller_verified" if verified else "admin.seller_unverified",
        resource_type="seller_profile",
        resource_id=str(profile.id),
    )
    await db.commit()
    return {"id": str(profile.id), "is_verified": profile.is_verified}
