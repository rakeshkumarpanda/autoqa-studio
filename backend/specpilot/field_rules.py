"""Invalid value sets per field data type.

An experienced tester checks every input field against a standard list of invalid
values for its data type: text (names), email, mobile number, number, date and
file upload. This module holds those lists and decides which field gets which list.

Each value is either automated (the value is clearly invalid for any application)
or manual (whether it is invalid depends on a business rule, for example the allowed
mobile prefixes of a country, so a person confirms the rule before it is automated).
"""

from __future__ import annotations

import re

KIND_NAMES = {
    "text": "text", "email": "email", "mobile": "mobile number", "number": "number", "date": "date", "file": "file upload",
}

NAME_LIKE = re.compile(r"(?i)\b(name|first|last|surname|middle|city|town|state|country|nationality|holder)\b")
MOBILE = re.compile(r"(?i)\b(mobile|phone|tel|telephone|contact number|cell|whatsapp|landline)\b")
NUMBER = re.compile(r"(?i)\b(quantity|qty|age|amount|count|number of|no\. of|years|price|salary|income|value|units|weight|height)\b")
DATE = re.compile(r"(?i)\b(date|dob|birth|expiry date|start date|end date|from date|to date)\b")
FILE = re.compile(r"(?i)\b(upload|attach|attachment|file|document upload|photo upload)\b")
EMAIL = re.compile(r"(?i)\be-?mail\b")


def kind_of(field: dict) -> str:
    """The data type list a field gets, or '' when none fits (search boxes, passwords, choices)."""
    if field.get("sensitive") or field.get("kind") == "select":
        return ""
    dt = (field.get("data_type") or "").lower()
    label = " ".join(str(field.get(k) or "") for k in ("label", "name", "placeholder"))
    if dt in ("search", "checkbox", "radio", "submit", "button", "hidden", "password", "range", "color"):
        return ""
    if re.search(r"(?i)search|sort|filter", label):
        return ""
    if dt == "file":
        return "file"
    if dt == "email" or EMAIL.search(label):
        return "email"
    if dt == "tel" or MOBILE.search(label):
        return "mobile"
    if dt in ("date", "datetime-local") or (DATE.search(label) and dt in ("text", "")):
        return "date"
    if dt == "number" or (NUMBER.search(label) and dt in ("text", "")):
        return "number"
    if dt in ("text", "") and field.get("kind") in ("input", "textarea") and NAME_LIKE.search(label):
        return "text"
    return ""


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _date_order(field: dict) -> str:
    """'dmy', 'mdy' or 'ymd' from the placeholder, dd/mm/yyyy when it is not shown."""
    ph = (field.get("placeholder") or "").lower().replace(" ", "")
    if ph.startswith("mm"):
        return "mdy"
    if ph.startswith("yy"):
        return "ymd"
    return "dmy"


def _fmt_date(d: int, m: int, y: int, order: str, sep: str = "/") -> str:
    parts = {"d": f"{d:02d}", "m": f"{m:02d}", "y": f"{y:04d}"}
    return sep.join(parts[c] for c in order)


def invalid_values(kind: str, field: dict) -> list[dict]:
    """Invalid inputs for one field: {name, value, auto, note}. value None means the step is described, not typed."""
    req = bool(field.get("required"))
    maxlen = int(field["maxlength"]) if str(field.get("maxlength") or "").isdigit() else None
    out: list[dict] = []

    seen_values: set = set()

    def v(name: str, value: str | None, auto: bool = True, note: str = "") -> None:
        if value is not None and value in seen_values:
            return
        if value is not None:
            seen_values.add(value)
        out.append({"name": name, "value": value, "auto": auto and value is not None, "note": note})

    confirm = "Confirm the rule with the business before automating."
    if kind == "text":
        v("Blank", "", req, "" if req else "The field is optional, so blank may be allowed. " + confirm)
        v("Only spaces", "     ", req)
        v("Alphanumeric", "John123")
        v("Alphanumeric with special characters", "John@123#")
        v("Special characters only", "@#$%^&*()")
        if maxlen:
            v(f"More than {maxlen} characters", "A" * (maxlen + 1))
        else:
            v("More than the allowed length (for example 31 characters when the limit is 30)", "A" * 31, False, confirm)
        v("Leading and trailing spaces", "  John  ", False, "Expected: the spaces are trimmed or the value is rejected. " + confirm)
        v("Escape characters such as tab and new line", "Jo\thn\nDoe", False, confirm)
        v("Text with emojis", "John \U0001F600")
        v("Characters outside the allowed language or script", "\u062c\u0648\u0646 \u0436\u043e\u043d", False, "Only when the field accepts one script. " + confirm)
    elif kind == "email":
        v("Blank", "", req, "" if req else "The field is optional. " + confirm)
        v("Missing @", "username.domain.com")
        v("Only @domain", "@domain.com")
        v("Missing domain (username@)", "username@")
        v("Domain starts with a dot (username@.com)", "username@.com")
        v("Domain without a top level domain (username@com)", "username@com")
        v("Two dots in the domain", "username@domain..com")
        v("Comma in the domain", "username@domain,com")
        v("Space in the domain", "username@domain .com")
        v("Domain starts with a hyphen", "username@-domain.com")
        v("Trailing dot", "username@domain.com.")
        v("Dot before the domain", "username@.domain.com")
        v("localhost as the domain", "username@localhost", False, "The HTML standard allows it. " + confirm)
        v("Two @ signs with two domains", "username@domain@domain.com")
        v("Double @", "username@@domain.com")
        v("IP address literal", "username@[IPv6:1234:1234]", False, confirm)
        limit = maxlen or 50
        v(f"More than {limit} characters", "u" * (limit - 10) + "@domain.com", bool(maxlen), "" if maxlen else confirm)
        v("Leading and trailing spaces", "  username@domain.com  ", False, "Browsers trim spaces in email fields. " + confirm)
        v("Escape characters such as tab and new line", "user\tname@domain.com", False, confirm)
        v("Text with emojis", "user\U0001F600@domain.com")
    elif kind == "mobile":
        v("Blank", "", req, "" if req else "The field is optional. " + confirm)
        v("Does not start with an allowed prefix", None, False, "Use a number whose prefix is not in the country's mobile or landline list. " + confirm)
        v("Fewer digits than allowed", "12345")
        v("More digits than allowed", "1234567890123456")
        v("Single 0", "0")
        v("All zeros", "000000000")
        v("All nines", "999999999", False, confirm)
        v("Arabic or other non Latin digits", "\u0660\u0665\u0660\u0661\u0662\u0663\u0664\u0665\u0666")
        v("Letters mixed with digits", "1234abcd567")
        v("Special characters", "@#$%^&*()")
        v("Digits separated by spaces", "50 123 45", False, "Some apps accept and strip spaces. " + confirm)
        v("Number with the trunk prefix 0", "0501234567", False, confirm)
        v("Digits grouped with spaces", "500 1234 567", False, confirm)
        v("Digits grouped with hyphens", "500-1234-567", False, confirm)
        v("Starts with 0", "012345678", False, confirm)
    elif kind == "number":
        lo, hi = _num(field.get("min")), _num(field.get("max"))
        v("Blank", "", req, "" if req else "The field is optional. " + confirm)
        v("Zero", "0", lo is not None and lo > 0, "" if lo is not None and lo > 0 else confirm)
        positive = (lo is not None and lo >= 0) or bool(NUMBER.search(str(field.get("label") or "")))
        v("Negative value", "-5", positive, "" if positive else confirm)
        if lo is not None:
            v(f"Below the minimum ({lo:g})", f"{lo - 1:g}")
        else:
            v("Too low (for example 1)", "1", False, confirm)
        typed = (field.get("data_type") or "") != "number"  # a native number box does not accept letters at all
        blocked = "" if typed else "A native number field blocks these characters. Check that typing them leaves the field empty."
        v("Alpha characters", "abc", typed, blocked)
        v("Alphanumeric characters", "12ab", typed, blocked)
        v("Special characters", "@#$", typed, blocked)
        v("Alphanumeric with special characters", "12a@#", typed, blocked)
        step = str(field.get("step") or "")
        v("Decimal value", "1.5", step in ("", "1"), "" if step in ("", "1") else "The field allows decimals.")
        if hi is not None:
            v(f"Above the maximum ({hi:g})", f"{hi + 1:g}")
        else:
            v("Unrealistic value (for example 9999999)", "9999999", False, confirm)
    elif kind == "date":
        native = (field.get("data_type") or "") in ("date", "datetime-local")
        order = _date_order(field)
        shown = {"dmy": "dd/mm/yyyy", "mdy": "mm/dd/yyyy", "ymd": "yyyy/mm/dd"}[order]
        v("Blank", "", req, "" if req else "The field is optional. " + confirm)
        v("Spaces only", "     ", req and not native)
        typed = not native  # a native date picker does not let the user type any text
        wrong = [("mm/dd/yy", "12/31/25"), ("yy/mm/dd", "25/12/31"), ("mm/dd/yyyy", "12/31/2025"), ("dd/mm/yy", "31/12/25"),
                 ("yyyy/mm/dd", "2025/12/31"), ("yyyy/dd/mm", "2025/31/12"), ("dd/MMM/yy", "31/Dec/25"), ("dd-mm-yy", "31-12-25")]
        for name, value in wrong:
            if name != shown:
                v(f"Other than {shown} format: {name}", value, typed and name not in ("mm/dd/yyyy", "dd/mm/yy") and order == "dmy",
                  "" if typed else "A native date picker blocks typed formats. Check the picker only offers valid dates.")
        v("Day 32 in a 31 day month", _fmt_date(32, 1, 2025, order), typed)
        v("Day 31 in a 30 day month", _fmt_date(31, 4, 2025, order), typed)
        v("29 February in a non leap year", _fmt_date(29, 2, 2025, order), typed)
        v("30 February in a leap year", _fmt_date(30, 2, 2024, order), typed)
        v("Alpha characters", "ab/cd/efgh", typed)
        v("Special characters", "@#/$%/^&*(", typed)
        v("Alphanumeric with special characters", "1a/b@/20#5", typed)
        v("Past date", None, False, "Enter yesterday's date. Expected depends on the rule, for example a start date cannot be in the past. " + confirm)
        v("Future date", None, False, "Enter tomorrow's date. Expected depends on the rule, for example a date of birth cannot be in the future. " + confirm)
    elif kind == "file":
        v("Blank (no file chosen)", None, False, "Submit without choosing a file.")
        v("0 byte file", None, False, "Upload an empty file such as empty.pdf (0 bytes).")
        v("Exceeding the maximum file size", None, False, "Upload a file 1 byte above the stated limit.")
        v("Unsupported file formats such as .exe, .bat, .sh", None, False, "Upload setup.exe, run.bat and run.sh one by one.")
        v("File with no extension", None, False, "Upload a file named document with no extension.")
        v("Multiple extensions such as abc.jpg.pdf, abc.png.js", None, False, "Upload abc.jpg.pdf and abc.png.js.")
        v("Corrupted file", None, False, "Upload a PDF or image whose bytes are damaged.")
        v("Renamed file: valid extension, invalid content", None, False, "Rename a .txt file to photo.jpg and upload it.")
        v("MIME type spoofing", None, False, "Upload a file named photo.jpg whose content is an executable.")
        v("Empty file name", None, False, "Upload a file named only .jpg.")
    return out


# Requirement text from documents: find the field a rule talks about.
DOC_FIELD = re.compile(
    r"(?i)\b((?:[a-z]+ )?(?:e-?mail(?: address| id)?|mobile(?: number| no)?|phone(?: number)?|contact number|"
    r"date of birth|dob|[a-z]+ date|first name|last name|full name|name|quantity|age|amount|upload(?:ed)? (?:file|document)s?|file upload|attachment))\b"
)
DOC_RULE = re.compile(r"(?i)\b(valid|format|mandatory|required|must|accept|reject|enter|field|invalid|allowed)\b")


def field_from_text(title: str, description: str) -> dict | None:
    """A field description for a document requirement such as 'Email must be valid', or None."""
    text = f"{title}. {description}"
    if not DOC_RULE.search(text):
        return None
    m = DOC_FIELD.search(title) or DOC_FIELD.search(description)
    if not m:
        return None
    label = m.group(1).strip()
    low = label.lower()
    dt = "file" if FILE.search(low) else "email" if EMAIL.search(low) else "tel" if MOBILE.search(low) else "date" if DATE.search(low) else "number" if NUMBER.search(low) else "text"
    field = {"label": label[:1].upper() + label[1:], "kind": "input", "data_type": dt,
             "required": bool(re.search(r"(?i)\b(mandatory|required)\b", text))}
    ml = re.search(r"(?i)(?:max(?:imum)?|up to|at most|no more than)\s*(\d{1,4})\s*char", text)
    if ml:
        field["maxlength"] = ml.group(1)
    elif dt == "number":
        n = r"(-?\d[\d,]*(?:\.\d+)?)"
        both = re.search(rf"(?i)\b(?:between|from)\s+{n}\s+(?:and|to)\s+{n}", text)
        low_end = re.search(rf"(?i)\b(?:at least|minimum(?: of)?|no less than)\s+{n}", text)
        high_end = re.search(rf"(?i)\b(?:at most|maximum(?: of)?|up to|no more than)\s+{n}", text)
        if both:
            field["min"], field["max"] = (g.replace(",", "") for g in both.groups())
        else:
            if low_end:
                field["min"] = low_end.group(1).replace(",", "")
            if high_end:
                field["max"] = high_end.group(1).replace(",", "")
    return field if kind_of(field) else None


VALID_SAMPLE = {"text": "John Smith", "email": "john.smith@example.com", "mobile": "9876543210", "number": "5"}


def valid_value(kind: str, field: dict) -> str | None:
    """A value every rule of this field accepts, for the positive case. None when it needs a file or a person."""
    if kind == "date":
        return None if (field.get("data_type") or "") in ("date", "datetime-local") else _fmt_date(15, 6, 1990, _date_order(field))
    if kind == "number":
        lo, hi = _num(field.get("min")), _num(field.get("max"))
        if lo is not None and hi is not None:
            return f"{(lo + hi) // 2:g}"
        if lo is not None:
            return f"{lo + 1:g}"
    if kind == "text":
        label = str(field.get("label") or field.get("name") or "").lower()
        for word, sample in (("city", "Springfield"), ("town", "Springfield"), ("state", "California"), ("country", "India"), ("nationality", "Indian")):
            if word in label:
                return sample
    return VALID_SAMPLE.get(kind)
