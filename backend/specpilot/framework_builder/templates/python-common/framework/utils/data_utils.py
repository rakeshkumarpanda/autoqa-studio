"""Builds realistic test data with no extra library. Every value is unique per call."""

from __future__ import annotations

from dataclasses import dataclass, field

from .date_utils import birth_date_for_age, format_date
from .random_utils import random_digits, random_int, random_item, random_string, unique_suffix

FIRST_NAMES = ["Aarav", "Maya", "Liam", "Olivia", "Noah", "Emma", "Arjun", "Sofia", "Ethan", "Zara", "Lucas", "Isha", "Mateo", "Chloe", "Ravi", "Hana"]
LAST_NAMES = ["Sharma", "Smith", "Garcia", "Patel", "Brown", "Khan", "Nguyen", "Silva", "Martin", "Kim", "Rossi", "Iyer", "Lopez", "Wilson"]
CITIES = ["Bengaluru", "London", "Austin", "Sydney", "Toronto", "Berlin", "Singapore", "Pune", "Dublin", "Chennai"]
STREETS = ["Park Street", "High Street", "Lake View Road", "Main Road", "Station Road", "Hill Avenue", "Church Lane"]
COMPANIES = ["Northwind", "Contoso", "Globex", "Initech", "Umbrella Labs", "Acme Corp"]


def first_name() -> str:
    return random_item(FIRST_NAMES)


def last_name() -> str:
    return random_item(LAST_NAMES)


def email(prefix: str = "qa") -> str:
    """Uses the example.com domain, which is reserved for testing and never delivers mail."""
    return f"{prefix}.{unique_suffix()}@example.com".lower()


def mobile_number() -> str:
    """A 10 digit mobile number that starts with 9, 8 or 7."""
    return random_item("987") + random_digits(9)


def strong_password(length: int = 12) -> str:
    """A password with upper case, lower case, a digit and a symbol."""
    body = random_string(max(length - 4, 4))
    return f"{body[0].upper()}{body[1:]}{random_int(10, 99)}!a"


def postcode() -> str:
    return random_digits(6)


@dataclass
class Address:
    street: str
    city: str
    postcode: str
    country: str = "India"


@dataclass
class Person:
    first_name: str
    last_name: str
    email: str
    phone: str
    password: str
    date_of_birth: str
    company: str
    address: Address = field(default_factory=lambda: Address("", "", ""))

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


def person(**overrides) -> Person:
    first, last = first_name(), last_name()
    data = Person(
        first_name=first,
        last_name=last,
        email=email(f"{first}.{last}"),
        phone=mobile_number(),
        password=strong_password(),
        date_of_birth=format_date(birth_date_for_age(random_int(21, 60))),
        company=random_item(COMPANIES),
        address=Address(f"{random_int(1, 250)} {random_item(STREETS)}", random_item(CITIES), postcode()),
    )
    for key, value in overrides.items():
        setattr(data, key, value)
    return data


def text_of_length(length: int, char: str = "a") -> str:
    """Text of an exact length, for field length checks."""
    return char * length
