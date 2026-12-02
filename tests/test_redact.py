from llm_eval.redact import REDACTED, is_sensitive_key, redact_obj, redact_string, scan_text


def test_sensitive_key_alignment():
    for k in ["password", "passwd", "pwd", "token", "secret", "api_key", "otp", "cvv", "card_number"]:
        assert is_sensitive_key(k)
    assert not is_sensitive_key("username")


def test_redact_string_masks_sensitive_kv_and_tokens():
    s = "password=hunter2 token=abc123 Authorization: Bearer sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    out = redact_string(s)
    assert "hunter2" not in out
    assert "abc123" not in out
    assert "sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in out
    assert REDACTED in out


def test_redact_obj_masks_sensitive_keys_recursively():
    obj = {
        "username": "alice",
        "password": "s3cret",
        "nested": {"api_key": "sk-THISISAVERYLONGKEY123456", "ok": "value"},
        "list": [{"otp": "123456"}, "safe"],
    }
    red = redact_obj(obj)
    assert red["username"] == "alice"
    assert red["password"] == REDACTED
    assert red["nested"]["api_key"] == REDACTED
    assert red["nested"]["ok"] == "value"
    assert red["list"][0]["otp"] == REDACTED
    assert red["list"][1] == "safe"


def test_scan_text_reports_classes_not_secrets():
    text = "password=hunter2 and Bearer abcdefghijklmnop"
    findings = scan_text(text)
    assert "sensitive_kv" in findings
    assert "bearer_token" in findings
    assert "hunter2" not in str(findings)
