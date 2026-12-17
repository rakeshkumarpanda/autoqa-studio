"""Home rating for another client. It must stay out of the ABC Motor scope."""

HOME_BASE_RATE = 0.002
FLOOD_LOADING = 0.4


def calculate_home_premium(sum_insured, flood_zone):
    premium = sum_insured * HOME_BASE_RATE
    if flood_zone:
        premium *= 1 + FLOOD_LOADING
    return round(premium, 2)
