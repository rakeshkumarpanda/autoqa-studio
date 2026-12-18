"""Sandbox payment cards for full end-to-end journeys.

Only published test card numbers from payment sandboxes are accepted. A real card
number is refused: storing a real card number and CVV breaks PCI DSS even when it
is encrypted, and a test run must never charge a real card.
"""

from __future__ import annotations

import json
import re

# Published sandbox numbers (Stripe, Braintree, Adyen, Razorpay, PayPal, Checkout.com and the classic test PANs).
TEST_CARDS = {
    "4242424242424242", "4000056655665556", "4000002500003155", "4000000000003220", "4000002760003184", "4000000000009995",
    "5555555555554444", "2223003122003222", "5200828282828210", "5105105105105100", "378282246310005", "371449635398431",
    "6011111111111117", "6011000990139424", "3056930009020004", "36227206271667", "3566002020360505", "6200000000000005",
    "4111111111111111", "4012888888881881", "4222222222222", "4005519200000004", "4009348888881881", "4012000033330026",
    "4012000077777777", "4217651111111119", "4500600000000061", "5431111111111111", "5267318187975449",
    "4111111145551142", "4988438843884305", "5101180000000007", "2222400070000005", "4000000000000002", "4000000000009979",
    "4543474002249996", "5436031030606378",
}
# Long sandbox patterns (Stripe 4000 0000 00xx xxxx and similar). Kept to 10 digits so a real card cannot match.
TEST_PREFIXES = ("4242424242", "4000000000", "4111111111")

CARD_ENV = {"number": "SP_CARD_NUMBER", "expiry": "SP_CARD_EXPIRY", "cvv": "SP_CARD_CVV", "name": "SP_CARD_NAME"}


def digits(number: str) -> str:
    return re.sub(r"[\s-]", "", number or "")


def luhn_ok(number: str) -> bool:
    d = digits(number)
    if not d.isdigit() or not 12 <= len(d) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def is_test_card(number: str) -> bool:
    d = digits(number)
    return d in TEST_CARDS or (luhn_ok(d) and d.startswith(TEST_PREFIXES))


def validate_card(number: str, expiry: str, cvv: str) -> str:
    """Return an error message, or '' when the card is a usable sandbox card."""
    d = digits(number)
    if not d.isdigit():
        return "The card number must contain digits only."
    if not is_test_card(d):
        return ("This is not a published sandbox test card. AutoQA Studio only stores test cards, for example "
                "4242 4242 4242 4242 (Stripe) or 4111 1111 1111 1111. Never enter a real card.")
    if expiry and not re.fullmatch(r"(0[1-9]|1[0-2])\s*/\s*(\d{2}|\d{4})", expiry.strip()):
        return "Enter the expiry as MM/YY."
    if cvv and not re.fullmatch(r"\d{3,4}", cvv.strip()):
        return "The CVV must be 3 or 4 digits."
    return ""


def pack(number: str, expiry: str, cvv: str, name: str) -> str:
    return json.dumps({"number": digits(number), "expiry": expiry.strip(), "cvv": cvv.strip(), "name": name.strip()})


def unpack(raw: str | None) -> dict:
    try:
        v = json.loads(raw or "")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def masked(number: str) -> str:
    d = digits(number)
    return f"**** {d[-4:]}" if d else ""


CARD_FIELD = {
    "number": re.compile(r"(?i)cc-?number|card.?(number|no)|\bpan\b|cardnumber"),
    "expiry": re.compile(r"(?i)cc-?exp|expir|exp.?date|\bmm\s*/\s*yy"),
    "cvv": re.compile(r"(?i)cc-?csc|\bcvv|\bcvc|\bcsc|security code"),
    "name": re.compile(r"(?i)cc-?name|name on card|card.?holder"),
}


def card_field(el: dict) -> str:
    """Which card part a form field holds ('' when it is not a card field)."""
    text = " ".join(str(el.get(k) or "") for k in ("autocomplete", "name", "id", "label", "placeholder"))
    for part in ("number", "cvv", "expiry", "name"):
        if CARD_FIELD[part].search(text):
            return part
    return ""


def card_for_env(db, environment_id: int | None) -> dict:
    """The sandbox card saved for an environment, or {}."""
    if not environment_id:
        return {}
    from sqlalchemy import select

    from .models import Secret
    from .security import read_secret

    sec = db.scalar(select(Secret).where(Secret.environment_id == environment_id, Secret.kind == "payment_card"))
    return unpack(read_secret(db, sec.id)) if sec else {}
