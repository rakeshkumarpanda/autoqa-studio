import json

from specpilot.field_rules import field_from_text, invalid_values, kind_of
from specpilot.generators.codegen import plan_case


def test_kind_detection():
    assert kind_of({"kind": "input", "data_type": "email", "label": "Email"}) == "email"
    assert kind_of({"kind": "input", "data_type": "tel", "label": "Phone"}) == "mobile"
    assert kind_of({"kind": "input", "data_type": "text", "label": "Full name"}) == "text"
    assert kind_of({"kind": "input", "data_type": "number", "label": "Quantity"}) == "number"
    assert kind_of({"kind": "input", "data_type": "date", "label": "Date of birth"}) == "date"
    assert kind_of({"kind": "input", "data_type": "file", "label": "Upload"}) == "file"
    assert kind_of({"kind": "input", "data_type": "search", "label": "Search"}) == ""
    assert kind_of({"kind": "input", "data_type": "password", "label": "Password", "sensitive": True}) == ""


def test_email_list_matches_the_team_checklist():
    vals = {v["name"]: v for v in invalid_values("email", {"required": True})}
    assert len(vals) == 20
    assert vals["Double @"]["value"] == "username@@domain.com" and vals["Double @"]["auto"]
    assert vals["localhost as the domain"]["auto"] is False  # allowed by the HTML standard, so a person confirms


def test_each_type_has_its_list():
    assert len(invalid_values("text", {"required": True, "maxlength": "30"})) >= 9
    assert len(invalid_values("mobile", {})) == 15
    assert len(invalid_values("number", {"data_type": "number"})) == 10
    assert any(v["name"] == "29 February in a non leap year" and v["value"] == "29/02/2025" for v in invalid_values("date", {"data_type": "text"}))
    assert all(v["auto"] is False for v in invalid_values("file", {}))
    # A native number box blocks letters, so those checks are manual.
    assert not next(v for v in invalid_values("number", {"data_type": "number"}) if v["name"] == "Alpha characters")["auto"]


def test_document_requirement_gets_a_field():
    f = field_from_text("Email address must be valid", "The customer enters an email address.")
    assert f and kind_of(f) == "email"
    assert field_from_text("Premium is rounded", "Round to 2 decimals.") is None


def test_plan_uses_the_listed_invalid_value():
    fields = [{"kind": "input", "data_type": "email", "label": "Email", "name": "email", "snake": "email", "ident": "email", "required": True},
              {"kind": "button", "label": "Submit", "name": "submit", "snake": "submit", "ident": "submit"}]
    case = {"title": "Email: reject Double @", "test_type": "Negative", "test_data": json.dumps({"Email": "username@@domain.com"}), "steps": [], "expected": ""}
    plan = plan_case(case, fields)
    assert plan["fills"][0][1] == "username@@domain.com"
    assert plan["error"] is True and plan["submit"]["label"] == "Submit"
