from specpilot.security import decrypt, encrypt, mask, mask_known


def test_encrypt_round_trip_hides_value():
    token = encrypt("s3cret-value")
    assert "s3cret-value" not in token
    assert decrypt(token) == "s3cret-value"


def test_mask_removes_tokens_and_personal_data():
    text = "Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456 mail jane.doe@acme.com key sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV"
    out = mask(text)
    assert "abcdefghijklmnopqrstuvwxyz123456" not in out
    assert "jane.doe@acme.com" not in out
    assert "sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV" not in out


def test_mask_known_replaces_typed_values():
    assert mask_known("user demo typed hunter22", ["hunter22"]) == "user demo typed [MASKED]"
