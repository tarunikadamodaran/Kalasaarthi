"""SMSProvider interface and implementations for artisan OTP delivery."""

from typing import Protocol

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class SMSProvider(Protocol):
    """Abstract SMS delivery provider."""

    async def send_otp(self, phone: str, code: str, language: str = "en") -> None:
        """Deliver a one-time passcode to the given E.164 phone number."""


class ConsoleSMSProvider:
    """Development/test SMS provider emitting structured log events."""

    def __init__(self, *, mask_otp: bool = False) -> None:
        self.mask_otp = mask_otp

    async def send_otp(self, phone: str, code: str, language: str = "en") -> None:
        """Log OTP delivery in dev/test; mask code when requested."""
        displayed = "***" if self.mask_otp else code
        logger.info(
            "sms_otp_dispatched",
            provider="console",
            phone_tail=phone[-4:],
            language=language,
            otp_code=displayed,
        )


def get_sms_provider(settings: Settings) -> SMSProvider:
    """Construct configured SMS provider."""
    if settings.sms_provider == "console":
        return ConsoleSMSProvider(mask_otp=settings.app_env == "production")
    raise RuntimeError(
        f"SMS provider '{settings.sms_provider}' requires external adapter credentials"
    )
