"""Tests for both device implementations."""

import pytest

from core.crypto import generate_key
from core.token_generator import TokenGenerator
from devices.basic_device import BasicDevice
from devices.protected_device import CrashSimulated, ProtectedDevice
from storage.snapshot import take_snapshot


@pytest.fixture
def keys():
    return {"mac": generate_key(32), "enc": generate_key(32)}


@pytest.fixture
def gen(keys):
    return TokenGenerator(keys)


def _basic(keys, tmp_path):
    return BasicDevice("DEV-001", keys, tmp_path / "basic")


def _protected(keys, tmp_path):
    return ProtectedDevice("DEV-001", keys, tmp_path / "protected")


def test_basic_accepts_valid_token(keys, gen, tmp_path):
    dev = _basic(keys, tmp_path)
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    out = dev.validate(tok)
    assert out.accepted is True
    assert dev.state.balance == 100
    assert dev.state.last_counter == 1
    assert "T-1" in dev.state.used_tokens


def test_basic_rejects_replay(keys, gen, tmp_path):
    dev = _basic(keys, tmp_path)
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    assert dev.validate(tok).accepted is True
    out = dev.validate(tok)
    assert out.accepted is False
    assert "counter" in out.reason or "already used" in out.reason


def test_basic_rejects_wrong_device(keys, gen, tmp_path):
    dev = _basic(keys, tmp_path)
    tok = gen.generate("DEV-002", "T-1", 100, 1)
    out = dev.validate(tok)
    assert out.accepted is False
    assert "device" in out.reason


def test_basic_rejects_tampered_token(keys, gen, tmp_path):
    dev = _basic(keys, tmp_path)
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    tok.ciphertext = bytes([tok.ciphertext[0] ^ 1]) + tok.ciphertext[1:]
    out = dev.validate(tok)
    assert out.accepted is False
    assert "HMAC" in out.reason


def test_basic_vulnerable_to_rollback(keys, gen, tmp_path):
    dev = _basic(keys, tmp_path)
    snap = take_snapshot(dev.state.path, tmp_path / "snap.json")
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    assert dev.validate(tok).accepted is True
    from storage.snapshot import restore_snapshot

    restore_snapshot(snap, dev.state.path)
    dev.reload()
    out = dev.validate(tok)
    assert out.accepted is True  # the vulnerability under study


def test_protected_accepts_valid_token(keys, gen, tmp_path):
    dev = _protected(keys, tmp_path)
    assert dev.boot_status == "CONSISTENT"
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    assert dev.validate(tok).accepted is True
    assert dev.trusted.counter == 1
    assert dev.trusted.chain_head == dev.state.chain_head


def test_protected_detects_rollback(keys, gen, tmp_path):
    dev = _protected(keys, tmp_path)
    snap = take_snapshot(dev.state.path, tmp_path / "snap.json")
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    assert dev.validate(tok).accepted is True
    from storage.snapshot import restore_snapshot

    restore_snapshot(snap, dev.state.path)
    dev.reload()
    assert dev.boot_status == "ROLLBACK_DETECTED"
    assert dev.rollback_detected is True
    out = dev.validate(tok)
    assert out.accepted is False
    assert "rollback" in out.reason


def test_protected_crash_recovery(keys, gen, tmp_path):
    dev = _protected(keys, tmp_path)
    dev.simulate_crash_after_commit = True
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    with pytest.raises(CrashSimulated):
        dev.validate(tok)
    # Local state committed, trusted counter did not advance yet.
    assert dev.state.last_counter == 1
    assert dev.trusted.counter == 0
    # Restart: the recovery handler rolls the trusted counter forward.
    dev2 = ProtectedDevice("DEV-001", keys, dev.data_dir)
    assert dev2.boot_status == "CRASH_RECOVERED"
    assert dev2.trusted.counter == 1
    assert dev2.validate(tok).accepted is False  # already used, no double spend
    tok2 = gen.generate("DEV-001", "T-2", 50, 2)
    assert dev2.validate(tok2).accepted is True


def test_protected_clean_restart(keys, gen, tmp_path):
    dev = _protected(keys, tmp_path)
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    assert dev.validate(tok).accepted is True
    dev2 = ProtectedDevice("DEV-001", keys, dev.data_dir)
    assert dev2.boot_status == "CONSISTENT"
    assert dev2.state.balance == 100
    tok2 = gen.generate("DEV-001", "T-2", 50, 2)
    assert dev2.validate(tok2).accepted is True
