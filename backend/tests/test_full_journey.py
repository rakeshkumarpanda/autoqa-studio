from fastapi.testclient import TestClient

from specpilot import payments
from specpilot.main import app
from specpilot.agents.requirements import journey_requirements


def test_only_sandbox_cards_are_accepted():
    assert payments.validate_card("4242 4242 4242 4242", "12/30", "123") == ""
    assert payments.validate_card("4111-1111-1111-1111", "", "") == ""
    assert "not a published sandbox" in payments.validate_card("4532015112830366", "12/30", "123")
    assert payments.validate_card("4242424242424242", "13/30", "123") == "Enter the expiry as MM/YY."
    assert payments.validate_card("4242424242424242", "12/30", "12") == "The CVV must be 3 or 4 digits."


def test_card_is_masked_and_round_trips():
    raw = payments.pack("4242424242424242", "12/30", "123", "Test User")
    assert payments.unpack(raw)["number"] == "4242424242424242"
    assert payments.masked("4242424242424242") == "**** 4242"


def test_card_fields_are_detected():
    assert payments.card_field({"name": "cardNumber", "label": "Card number"}) == "number"
    assert payments.card_field({"name": "cvc", "label": "CVC"}) == "cvv"
    assert payments.card_field({"name": "email", "label": "Email"}) == ""


def test_journey_requirement_made_only_for_completed_journeys():
    journeys = [
        {"name": "Checkout to Thank you", "completed": True, "screens": ["Cart", "Checkout", "Confirmation"],
         "final_heading": "Thank you for your order!", "steps": [{"action": "click", "label": "Pay"}]},
        {"name": "Broken", "completed": False, "steps": []},
    ]
    out = journey_requirements(journeys)
    assert len(out) == 1
    assert out[0]["source_ref"].endswith("journey 1")
    assert out[0]["details"] == {"journey": 0}
    assert "Thank you for your order!" in out[0]["description"]


def test_account_refuses_real_card_and_masks_saved_card():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={"name": "Shop", "app_type": "web", "app_url": "http://localhost:9/"}).json()["id"]
        env = client.post(f"/api/projects/{pid}/environments", json={"name": "QA", "base_url": "http://localhost:9", "kind": "qa"}).json()
        assert env["allow_irreversible"] is True
        url = f"/api/projects/{pid}/environments/{env['id']}/account"
        assert client.put(url, json={"username": "u", "password": "p", "card_number": "4532015112830366"}).status_code == 400
        assert client.put(url, json={"username": "u", "password": "p", "card_number": "4242424242424242", "card_expiry": "12/30", "card_cvv": "123"}).status_code == 200
        envs = client.get(f"/api/projects/{pid}/environments").json()
        assert envs[0]["card"] == "**** 4242"
        assert "4242424242424242" not in str(envs)
        sw = client.patch(f"/api/projects/{pid}/environments/{env['id']}/full-journey", json={"allow_irreversible": False})
        assert sw.status_code == 200
        stg = client.post(f"/api/projects/{pid}/environments", json={"name": "UAT", "base_url": "http://localhost:9", "kind": "uat"}).json()
        assert stg["allow_irreversible"] is False


def test_update_card_parts_and_delete_secrets():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={"name": "Shop2", "app_type": "web", "app_url": "http://localhost:9/"}).json()["id"]
        env = client.post(f"/api/projects/{pid}/environments", json={"name": "QA", "base_url": "http://localhost:9", "kind": "qa"}).json()
        url = f"/api/projects/{pid}/environments/{env['id']}/account"
        assert client.put(url, json={"username": "tester", "password": "p1", "card_number": "4242424242424242", "card_expiry": "12/30", "card_cvv": "123"}).status_code == 200
        # Update only the expiry and the password. The card number and the username stay.
        assert client.put(url, json={"password": "p2", "card_expiry": "01/31"}).status_code == 200
        e = client.get(f"/api/projects/{pid}/environments").json()[0]
        assert e["card"] == "**** 4242" and e["card_info"]["cvv"] is True
        assert e["account"]["username"] and e["account"]["username_hint"].startswith("te")
        assert "tester" not in str(e)
        from specpilot.db import SessionLocal
        from specpilot.payments import card_for_env
        with SessionLocal() as db:
            assert card_for_env(db, env["id"])["expiry"] == "01/31"
        assert client.delete(url + "?part=card").status_code == 200
        assert client.get(f"/api/projects/{pid}/environments").json()[0]["card"] == ""
        assert client.delete(url + "?part=account").status_code == 200
        assert client.get(f"/api/projects/{pid}/environments").json()[0]["account"] is None
