"""Motor premium rating for ABC Insurance (demo code with planted bugs for AutoQA Studio to find)."""

BASE_RATE = 0.035  # 3.5 percent of vehicle value
THIRD_PARTY_FACTOR = 0.6
YOUNG_DRIVER_LOADING = 0.25  # drivers under 25
SENIOR_DRIVER_LOADING = 0.15  # drivers 70 and over
NCD_STEP = 0.10
MAX_NCD_DISCOUNT = 0.60  # planted bug: the rate manual caps NCD at 50 percent
MIN_PREMIUM = 250  # planted bug: the rate manual says 300
TAX_RATE = 0.12


class ValidationError(Exception):
    pass


def validate_quote(driver_age, vehicle_value, cover_type, ncd_years):
    if driver_age is None or driver_age < 18 or driver_age > 80:
        raise ValidationError("Driver age must be between 18 and 80")
    if vehicle_value is None or vehicle_value < 1000 or vehicle_value > 200000:
        raise ValidationError("Vehicle value must be between 1000 and 200000")
    if cover_type not in ("Comprehensive", "Third Party"):
        raise ValidationError("Cover type must be Comprehensive or Third Party")
    if ncd_years is None or ncd_years < 0 or ncd_years > 9:
        raise ValidationError("NCD years must be between 0 and 9")


def calculate_premium(driver_age, vehicle_value, cover_type, ncd_years):
    validate_quote(driver_age, vehicle_value, cover_type, ncd_years)
    premium = vehicle_value * BASE_RATE
    if cover_type == "Third Party":
        premium = premium * THIRD_PARTY_FACTOR
    if driver_age < 25:
        premium = premium * (1 + YOUNG_DRIVER_LOADING)
    elif driver_age >= 70:
        premium = premium * (1 + SENIOR_DRIVER_LOADING)
    discount = min(ncd_years * NCD_STEP, MAX_NCD_DISCOUNT)
    premium = premium * (1 - discount)
    premium = max(premium, MIN_PREMIUM)
    total = round(premium * (1 + TAX_RATE), 2)
    return {"base": round(premium, 2), "tax": round(premium * TAX_RATE, 2), "total": total, "ncd_discount": discount}
