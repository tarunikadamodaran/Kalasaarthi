"""Tests for RBAC, seller profiles, admin audit logs, and DPDP Act 2023 rights."""

import pytest
from app.core.db import new_uuid7
from app.core.security import create_access_token, hash_password
from app.models import User
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_dpdp_consent_export_and_delete(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "dpdp@example.com",
            "password": "StrongPassword123!",
            "full_name": "Meera Nair",
            "accepted_terms": False,
        },
    )
    assert reg.status_code == 201
    csrf = reg.json()["csrf_token"]

    me = await client.get("/api/v1/users/me")
    assert me.status_code == 200
    assert me.json()["consent_given_at"] is None

    updated = await client.patch(
        "/api/v1/users/me",
        json={"full_name": "Meera K. Nair", "preferred_language": "ta"},
        headers={"X-CSRF-Token": csrf},
    )
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Meera K. Nair"
    assert updated.json()["preferred_language"] == "ta"

    consent = await client.post(
        "/api/v1/users/me/consent",
        headers={"X-CSRF-Token": csrf},
    )
    assert consent.status_code == 200
    assert consent.json()["consented"] is True

    exported = await client.get("/api/v1/users/me/export")
    assert exported.status_code == 200
    export_data = exported.json()
    assert export_data["user"]["email"] == "dpdp@example.com"
    assert len(export_data["audit_logs"]) >= 2

    deleted = await client.delete(
        "/api/v1/users/me",
        headers={"X-CSRF-Token": csrf},
    )
    assert deleted.status_code == 204

    db_session.expire_all()
    user_row = await db_session.scalar(select(User))
    assert user_row is not None
    assert user_row.deleted_at is not None
    assert user_row.email is None
    assert user_row.full_name == "Deleted User"

    after_delete = await client.get("/api/v1/users/me")
    assert after_delete.status_code == 401


@pytest.mark.asyncio
async def test_rbac_seller_and_admin_endpoints(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: object,
) -> None:
    from app.core.config import Settings

    assert isinstance(test_settings, Settings)

    buyer = User(
        id=new_uuid7(),
        role="buyer",
        email="b@example.com",
        full_name="Buyer One",
        password_hash=hash_password("Pass123456!"),
    )
    seller = User(
        id=new_uuid7(),
        role="seller",
        phone="+919800000001",
        full_name="Artisan One",
        preferred_language="hi",
    )
    admin = User(
        id=new_uuid7(),
        role="admin",
        email="admin@example.com",
        full_name="Admin One",
        password_hash=hash_password("AdminPass123!"),
    )
    db_session.add_all([buyer, seller, admin])
    await db_session.commit()

    buyer_tok = create_access_token(user_id=buyer.id, role="buyer", settings=test_settings)
    seller_tok = create_access_token(user_id=seller.id, role="seller", settings=test_settings)
    admin_tok = create_access_token(user_id=admin.id, role="admin", settings=test_settings)
    buyer_hdr = {"Authorization": f"Bearer {buyer_tok}"}
    seller_hdr = {"Authorization": f"Bearer {seller_tok}"}
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

    # Buyer cannot access seller or admin endpoints
    assert (
        await client.put(
            "/api/v1/sellers/me",
            json={"shop_name": "Unauthorized"},
            headers=buyer_hdr,
        )
    ).status_code == 403
    assert (await client.get("/api/v1/admin/audit-logs", headers=buyer_hdr)).status_code == 403

    # Seller can upsert and read seller profile, cannot access admin endpoints
    upsert = await client.put(
        "/api/v1/sellers/me",
        json={
            "shop_name": "Jaipur Blue Pottery",
            "craft_tradition": "Blue Pottery",
            "district": "Jaipur",
            "state": "Rajasthan",
            "pincode": "302001",
        },
        headers=seller_hdr,
    )
    assert upsert.status_code == 200
    profile_id = upsert.json()["id"]
    assert upsert.json()["is_verified"] is False

    fetched = await client.get("/api/v1/sellers/me", headers=seller_hdr)
    assert fetched.status_code == 200
    assert fetched.json()["shop_name"] == "Jaipur Blue Pottery"
    assert (await client.get("/api/v1/admin/audit-logs", headers=seller_hdr)).status_code == 403

    # Admin can verify seller and view audit logs
    verify_resp = await client.patch(
        f"/api/v1/admin/sellers/{profile_id}/verify",
        headers=admin_hdr,
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json()["is_verified"] is True

    logs_resp = await client.get("/api/v1/admin/audit-logs", headers=admin_hdr)
    assert logs_resp.status_code == 200
    assert len(logs_resp.json()) >= 2
