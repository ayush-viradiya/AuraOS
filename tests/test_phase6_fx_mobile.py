"""Tests for Phase 6 optional DSP Voice FX and Tailscale-ready mobile companion contract."""
from __future__ import annotations

import numpy as np
import pytest

from core import phone_companion, voice_fx


def test_voice_fx_modes_and_normalization():
    sr = 24000
    t = np.linspace(0, 0.25, int(sr * 0.25), dtype=np.float32)
    wave = 0.8 * np.sin(2.0 * np.pi * 220.0 * t)

    nat = voice_fx.apply_fx(wave, sr, "natural")
    assert np.allclose(nat, wave)

    tac = voice_fx.apply_fx(wave, sr, "tactical")
    assert tac.shape == wave.shape and tac.dtype == np.float32
    assert float(np.max(np.abs(tac))) <= 0.921
    assert not np.allclose(tac, wave)

    cin = voice_fx.apply_fx(wave, sr, "cinematic")
    assert cin.shape == wave.shape and cin.dtype == np.float32
    assert float(np.max(np.abs(cin))) <= 0.921
    assert not np.allclose(cin, tac)


def test_phone_companion_tailnet_and_tokens():
    assert phone_companion.is_tailnet_url("https://my-laptop.tail1234.ts.net:8443")
    assert phone_companion.is_tailnet_url("http://127.0.0.1:8000")
    assert not phone_companion.is_tailnet_url("http://my-laptop.tail1234.ts.net")  # must be https
    assert not phone_companion.is_tailnet_url("https://random-public-site.example.com")

    tok = phone_companion.make_pairing_token()
    assert phone_companion.verify_pairing_token(tok, tok)
    assert not phone_companion.verify_pairing_token(tok, "wrong-token")
    assert not phone_companion.verify_pairing_token("short", "short")

    payload = phone_companion.build_pairing_payload("https://pc.tailnet.ts.net", tok, "Ayush PC")
    assert payload["header"] == "X-Aura-Phone"
    assert payload["token"] == tok

    with pytest.raises(ValueError):
        phone_companion.build_pairing_payload("http://evil.com", tok)

    assert phone_companion.match_instant_command("readiness check") == ("aura_diagnostics", {"action": "readiness"})
