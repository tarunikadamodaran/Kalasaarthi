"""Indian 6-digit PIN code validation and postal zone mapping."""

import re

PINCODE_RE = re.compile(r"^[1-9]\d{5}$")

_POSTAL_ZONES: dict[str, str] = {
    "1": "Delhi / Haryana / Punjab / Himachal / J&K",
    "2": "Uttar Pradesh / Uttarakhand",
    "3": "Rajasthan / Gujarat / Daman & Diu",
    "4": "Maharashtra / Goa / Madhya Pradesh / Chhattisgarh",
    "5": "Andhra Pradesh / Telangana / Karnataka",
    "6": "Tamil Nadu / Kerala / Puducherry / Lakshadweep",
    "7": "West Bengal / Odisha / North-East / Andaman & Nicobar",
    "8": "Bihar / Jharkhand",
    "9": "Army Postal Service (APS/FPO)",
}


def validate_indian_pincode(raw: str) -> str:
    """Validate and normalize a 6-digit Indian PIN code."""
    cleaned = raw.strip()
    if not PINCODE_RE.fullmatch(cleaned):
        raise ValueError("PIN code must be 6 digits starting with 1-9")
    return cleaned


def get_postal_zone(pincode: str) -> str:
    """Return Indian postal zone description for a validated PIN code."""
    validated = validate_indian_pincode(pincode)
    return _POSTAL_ZONES[validated[0]]
