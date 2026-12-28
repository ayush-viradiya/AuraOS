"""Tests for Phase 1 universal egress redaction, untrusted markers, and diagnostics."""
from __future__ import annotations

import os

from core import outcome, redaction
from plugins import aura_diagnostics


def test_redact_common_tokens_and_keys():
    raw = (
        "google=AIzaSyDummyKeyForTesting1234567890\n"
        "openai=sk-proj-abcdefghijklmnopqrstuvwxyz1234\n"
        "nvidia=nvapi-1234567890abcdefghijklmnopqrstuvwxyz\n"
        "groq=gsk_1234567890abcdefghijklmnopqrstuvwxyz\n"
        "github=ghp_1234567890abcdefghijklmnopqrstuvwxyz\n"
        "aws=AKIAIOSFODNN7EXAMPLE\n"
        "tg=123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef123\n"
        "jwt=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U\n"
    )
    out = redaction.redact(raw, include_literals=False)
    for leaked in (
        "AIzaSyDummyKeyForTesting",
        "sk-proj-abcdef",
        "nvapi-123456",
        "gsk_123456",
        "ghp_123456",
        "AKIAIOSFODNN7EXAMPLE",
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef123",
        "dozjgNryP4J3jVmNHl0w5N",
    ):
        assert leaked not in out
    assert "[REDACTED]" in out


def test_redact_headers_query_json_and_otp():
    raw = (
        "Authorization: Bearer super_secret_token_value_12345\n"
        "Cookie: session=abcdef1234567890\n"
        "https://example.com/api?api_key=MYSECRETKEY99&page=2\n"
        '{"password": "correct horse battery", "ok": true}\n'
        "Your OTP is 482910 for login.\n"
    )
    out = redaction.redact(raw, include_literals=False)
    assert "super_secret_token_value_12345" not in out
    assert "abcdef1234567890" not in out
    assert "MYSECRETKEY99" not in out
    assert "correct horse battery" not in out
    assert "482910" not in out
    assert "page=2" in out
    assert '"ok": true' in out


def test_redact_luhn_cards_only():
    # Well-known Luhn-valid Visa test number
    valid_card = "4111-1111-1111-1111"
    # Non-Luhn 16-digit ID
    order_id = "4111-1111-1111-1112"
    out = redaction.redact(f"card={valid_card} order={order_id}", include_literals=False)
    assert valid_card not in out
    assert "[REDACTED]-CARD" in out
    assert order_id in out


def test_redact_pem_block():
    pem = (
        "prefix\n"
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEAtestbody12345\n"
        "-----END RSA PRIVATE KEY-----\n"
        "suffix"
    )
    out = redaction.redact(pem, include_literals=False)
    assert "testbody12345" not in out
    assert "prefix" in out and "suffix" in out


def test_redact_env_literal_and_reset_cache(monkeypatch):
    secret = "UltraUniqueSyntheticSecret98765"
    monkeypatch.setenv("MY_CUSTOM_API_TOKEN", secret)
    redaction.reset_cache()
    try:
        out = redaction.redact(f"leaked={secret} safe=hello")
        assert secret not in out
        assert "safe=hello" in out
    finally:
        redaction.reset_cache()


def test_normalize_result_redacts_and_preserves_untrusted_markers():
    payload = "Result ok. token=ghp_1234567890abcdefghijklmnopqrstuvwxyz OTP: 901234"
    wrapped = outcome.untrusted("web", payload)
    normalized = outcome.normalize_result("web_search", wrapped)
    assert normalized.startswith("<<<UNTRUSTED source=web>>>")
    assert normalized.endswith("<<<END UNTRUSTED>>>")
    assert "ghp_1234567890" not in normalized
    assert "901234" not in normalized
    assert "Result ok." in outcome.unwrap(normalized)


def test_redact_obj_recursive():
    data = {"a": "sk-proj-abcdefghijklmnopqrstuvwxyz1234", "b": [1, "OTP is 123456"]}
    cleaned = redaction.redact_obj(data, include_literals=False)
    assert "sk-proj-" not in cleaned["a"]
    assert "123456" not in cleaned["b"][1]
    assert cleaned["b"][0] == 1


def test_aura_diagnostics_readiness_truthful():
    res = aura_diagnostics.run({"action": "readiness"})
    assert res.startswith("status=done action=aura_diagnostics")
    assert "biometric_observation_auth=false" in res
    assert "audio_capture_mode=" in res
    assert "phone_mirror_mode=" in res
    assert "redaction_scans=" in res
    assert "skill_packs_loaded=22" in res


def test_redact_webhooks_url_creds_cookie_pairs_and_stats():
    before = redaction.stats()["redactions"]
    raw = (
        "https://admin:s3cr3tpass@internal.local/api\n"
        "https://hooks.slack.com/services/T00000000/B00000000/XXXXXXXXXXXXXXXXXXXXXXXX\n"
        "sessionid=abcdefghij1234567890; hf_abcdefghijklmnopqrstuvwxyz1234\n"
    )
    out = redaction.redact(raw, include_literals=False)
    assert "s3cr3tpass" not in out
    assert "XXXXXXXXXXXXXXXXXXXXXXXX" not in out
    assert "abcdefghij1234567890" not in out
    assert "hf_abcdefghijklmnopqrstuvwxyz" not in out
    assert redaction.stats()["redactions"] > before
