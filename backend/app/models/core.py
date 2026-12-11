"""Core relational database models for KalaSaarthi."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDv7PrimaryKeyMixin


class User(UUIDv7PrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Platform user account (seller, buyer, or admin)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('seller', 'buyer', 'admin')", name="ck_users_role"),
        CheckConstraint(
            "preferred_language IN ('en', 'hi', 'ta')",
            name="ck_users_preferred_language",
        ),
        Index("ix_users_email_active", "email", unique=True, postgresql_where="deleted_at IS NULL"),
        Index("ix_users_phone_active", "phone", unique=True, postgresql_where="deleted_at IS NULL"),
    )

    role: Mapped[str] = mapped_column(String(16), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(4), nullable=False, default="en")
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    legacy_password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    legacy_password_salt: Mapped[str | None] = mapped_column(String(255), nullable=True)
    firebase_uid: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    consent_given_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    seller_profile: Mapped["SellerProfile | None"] = relationship(
        back_populates="user", uselist=False
    )


class RefreshToken(UUIDv7PrimaryKeyMixin, TimestampMixin, Base):
    """Hashed rotating refresh token with family tracking for reuse detection."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index("ix_refresh_tokens_user_id", "user_id"),
        Index("ix_refresh_tokens_family_id", "family_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    family_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)


class SellerProfile(UUIDv7PrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Artisan storefront metadata and craft provenance."""

    __tablename__ = "seller_profiles"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    shop_name: Mapped[str] = mapped_column(String(150), nullable=False)
    craft_tradition: Mapped[str | None] = mapped_column(String(120), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    district: Mapped[str | None] = mapped_column(String(80), nullable=True)
    state: Mapped[str | None] = mapped_column(String(80), nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    user: Mapped[User] = relationship(back_populates="seller_profile")


class Category(UUIDv7PrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Multilingual product category hierarchy."""

    __tablename__ = "categories"

    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(100), nullable=False)
    name_hi: Mapped[str] = mapped_column(String(100), nullable=False)
    name_ta: Mapped[str] = mapped_column(String(100), nullable=False)
    parent_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )


class Listing(UUIDv7PrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Multilingual artisan product listing with optimistic versioning and stock."""

    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_listings_status",
        ),
        CheckConstraint(
            "source_language IN ('en', 'hi', 'ta')",
            name="ck_listings_source_language",
        ),
        CheckConstraint("price_paise >= 0", name="ck_listings_price_non_negative"),
        CheckConstraint("stock_qty >= 0", name="ck_listings_stock_non_negative"),
        CheckConstraint("version >= 1", name="ck_listings_version_positive"),
        Index("ix_listings_seller_status", "seller_id", "status"),
        Index("ix_listings_category_status", "category_id", "status"),
    )

    seller_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_language: Mapped[str] = mapped_column(String(4), nullable=False, default="en")

    title_en: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    title_hi: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    title_ta: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    description_en: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description_hi: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description_ta: Mapped[str] = mapped_column(Text, nullable=False, default="")

    tags_en: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    tags_hi: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    tags_ta: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    seo_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    stock_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(384), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ListingMedia(UUIDv7PrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Uploaded product photos and voice clips stored in S3/MinIO."""

    __tablename__ = "listing_media"
    __table_args__ = (
        CheckConstraint("media_type IN ('image', 'voice')", name="ck_listing_media_type"),
        CheckConstraint("status IN ('pending', 'ready', 'failed')", name="ck_listing_media_status"),
        Index("ix_listing_media_listing_id", "listing_id"),
        Index("ix_listing_media_uploader_id", "uploader_id"),
    )

    listing_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("listings.id", ondelete="CASCADE"), nullable=True
    )
    uploader_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    media_type: Mapped[str] = mapped_column(String(16), nullable=False)
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    blurhash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    variants: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Order(UUIDv7PrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Buyer order with strict state machine and shipping details."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ("
            "'pending', 'paid', 'confirmed', 'shipped', 'delivered', 'cancelled', 'refunded'"
            ")",
            name="ck_orders_status",
        ),
        CheckConstraint("total_paise >= 0", name="ck_orders_total_non_negative"),
        Index("ix_orders_buyer_id", "buyer_id"),
    )

    buyer_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    order_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    shipping_name: Mapped[str] = mapped_column(String(120), nullable=False)
    shipping_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    shipping_address: Mapped[str] = mapped_column(Text, nullable=False)
    shipping_pincode: Mapped[str] = mapped_column(String(10), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)


class OrderItem(UUIDv7PrimaryKeyMixin, TimestampMixin, Base):
    """Line item belonging to an order."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_order_items_qty_positive"),
        CheckConstraint("unit_price_paise >= 0", name="ck_order_items_price_non_negative"),
        CheckConstraint("line_total_paise >= 0", name="ck_order_items_total_non_negative"),
        Index("ix_order_items_order_id", "order_id"),
        Index("ix_order_items_seller_id", "seller_id"),
    )

    order_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    listing_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("listings.id", ondelete="RESTRICT"), nullable=False
    )
    seller_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)


class Payment(UUIDv7PrimaryKeyMixin, TimestampMixin, Base):
    """Payment transaction and idempotent webhook record."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('created', 'authorized', 'captured', 'failed', 'refunded')",
            name="ck_payments_status",
        ),
        CheckConstraint("amount_paise >= 0", name="ck_payments_amount_non_negative"),
        Index("ix_payments_order_id", "order_id"),
    )

    order_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="razorpay")
    provider_order_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    provider_payment_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="created")
    webhook_event_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class AIGeneration(UUIDv7PrimaryKeyMixin, TimestampMixin, Base):
    """AI listing generation telemetry, inputs, outputs, and artisan edit metrics."""

    __tablename__ = "ai_generations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'transcribing', 'generating', 'completed', 'failed')",
            name="ck_ai_generations_status",
        ),
        Index("ix_ai_generations_seller_created", "seller_id", "created_at"),
        Index("ix_ai_generations_input_hash", "input_hash"),
    )

    seller_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    listing_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("listings.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    source_language: Mapped[str | None] = mapped_column(String(4), nullable=True)
    input_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    stt_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    output_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    edited_output_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    edit_distance: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLog(UUIDv7PrimaryKeyMixin, Base):
    """Immutable security and compliance audit trail."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_actor_created", "actor_id", "created_at"),
        Index("ix_audit_log_resource", "resource_type", "resource_id"),
    )

    actor_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(256), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
