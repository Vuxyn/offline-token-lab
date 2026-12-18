"""Tests for the attack simulators (attacks/)."""

import pytest

from attacks.replay import replay_attack
from attacks.rollback import rollback_attack
from attacks.tampering import tamper_attack
from core.crypto import generate_key
from core.token_generator import TokenGenerator
from devices.basic_device import BasicDevice
from devices.protected_device import ProtectedDevice
from storage.snapshot import restore_snapshot, take_snapshot


@pytest.fixture
def keys():
    return {"mac": generate_key(32), "enc": generate_key(32)}


@pytest.fixture
def gen(keys):
    return TokenGenerator(keys)


@pytest.mark.parametrize("kind", ["basic", "protected"])
def test_replay_attack_rejected_without_rollback(kind, keys, gen, tmp_path):
    cls = BasicDevice if kind == "basic" else ProtectedDevice
    dev = cls("DEV-001", keys, tmp_path / kind)
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    out = replay_attack(dev, tok)
    assert out["first_accepted"] is True
    assert out["replay_accepted"] is False


@pytest.mark.parametrize("mode", ["ciphertext", "mac", "token_id"])
@pytest.mark.parametrize("kind", ["basic", "protected"])
def test_tamper_attack_rejected(mode, kind, keys, gen, tmp_path):
    cls = BasicDevice if kind == "basic" else ProtectedDevice
    dev = cls("DEV-001", keys, tmp_path / kind)
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    out = tamper_attack(dev, tok, mode=mode)
    assert out["accepted"] is False
    assert "HMAC" in out["reason"]


def test_rollback_attack_basic_accepts(keys, gen, tmp_path):
    dev = BasicDevice("DEV-001", keys, tmp_path / "basic")
    snap = take_snapshot(dev.state.path, tmp_path / "snap.json")
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    out = rollback_attack(dev, tok, snap)
    assert out["first_accepted"] is True
    assert out["replay_after_rollback_accepted"] is True
    assert out["rollback_detected"] is False


def test_rollback_attack_protected_detects(keys, gen, tmp_path):
    dev = ProtectedDevice("DEV-001", keys, tmp_path / "protected")
    snap = take_snapshot(dev.state.path, tmp_path / "snap.json")
    tok = gen.generate("DEV-001", "T-1", 100, 1)
    out = rollback_attack(dev, tok, snap)
    assert out["first_accepted"] is True
    assert out["replay_after_rollback_accepted"] is False
    assert out["rollback_detected"] is True
    assert out["boot_status"] == "ROLLBACK_DETECTED"


def test_restore_snapshot_helper(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("v1")
    snap = take_snapshot(src, tmp_path / "snap.txt")
    src.write_text("v2")
    restore_snapshot(snap, src)
    assert src.read_text() == "v1"
