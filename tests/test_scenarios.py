"""Scenario tests T01-T07 from the research design.

These are small (3-trial) versions of the benchmark scenarios; the full
20-trial runs with measured metrics live in evaluation/benchmark.py and
their numbers are recorded in evaluation/results.md.
"""

import pytest

from attacks.replay import replay_attack
from attacks.rollback import rollback_attack
from attacks.tampering import tamper_attack
from core.crypto import generate_key
from core.token_generator import TokenGenerator
from devices.basic_device import BasicDevice
from devices.protected_device import CrashSimulated, ProtectedDevice
from storage.snapshot import take_snapshot

TRIALS = 3


@pytest.fixture
def keys():
    return {"mac": generate_key(32), "enc": generate_key(32)}


@pytest.fixture
def gen(keys):
    return TokenGenerator(keys)


def _device(kind, keys, tmp_path, tag):
    cls = BasicDevice if kind == "basic" else ProtectedDevice
    return cls("DEV-001", keys, tmp_path / f"{kind}_{tag}")


@pytest.mark.parametrize("kind", ["basic", "protected"])
def test_T01_valid_first_use_accepted(kind, keys, gen, tmp_path):
    for i in range(TRIALS):
        dev = _device(kind, keys, tmp_path, f"t01_{i}")
        tok = gen.generate("DEV-001", f"T01-{i}", 100, 1)
        assert dev.validate(tok).accepted is True


@pytest.mark.parametrize("kind", ["basic", "protected"])
def test_T02_reuse_rejected(kind, keys, gen, tmp_path):
    for i in range(TRIALS):
        dev = _device(kind, keys, tmp_path, f"t02_{i}")
        tok = gen.generate("DEV-001", f"T02-{i}", 100, 1)
        out = replay_attack(dev, tok)
        assert out["replay_accepted"] is False


@pytest.mark.parametrize("kind", ["basic", "protected"])
def test_T03_tampered_token_rejected(kind, keys, gen, tmp_path):
    for i, mode in enumerate(["ciphertext", "mac", "token_id"]):
        dev = _device(kind, keys, tmp_path, f"t03_{i}")
        tok = gen.generate("DEV-001", f"T03-{i}", 100, 1)
        out = tamper_attack(dev, tok, mode=mode)
        assert out["accepted"] is False
        assert "HMAC" in out["reason"]


@pytest.mark.parametrize("kind", ["basic", "protected"])
def test_T04_wrong_device_token_rejected(kind, keys, gen, tmp_path):
    for i in range(TRIALS):
        dev = _device(kind, keys, tmp_path, f"t04_{i}")
        tok = gen.generate("DEV-002", f"T04-{i}", 100, 1)
        assert dev.validate(tok).accepted is False


def test_T05_rollback_basic_may_accept_replay(keys, gen, tmp_path):
    for i in range(TRIALS):
        dev = _device("basic", keys, tmp_path, f"t05_{i}")
        snap = take_snapshot(dev.state.path, tmp_path / f"snap05_{i}.json")
        tok = gen.generate("DEV-001", f"T05-{i}", 100, 1)
        out = rollback_attack(dev, tok, snap)
        assert out["replay_after_rollback_accepted"] is True


def test_T06_rollback_protected_detected(keys, gen, tmp_path):
    for i in range(TRIALS):
        dev = _device("protected", keys, tmp_path, f"t06_{i}")
        snap = take_snapshot(dev.state.path, tmp_path / f"snap06_{i}.json")
        tok = gen.generate("DEV-001", f"T06-{i}", 100, 1)
        out = rollback_attack(dev, tok, snap)
        assert out["replay_after_rollback_accepted"] is False
        assert out["rollback_detected"] is True


@pytest.mark.parametrize("kind", ["basic", "protected"])
def test_T07_restart_recovers_safely(kind, keys, gen, tmp_path):
    cls = BasicDevice if kind == "basic" else ProtectedDevice
    for i in range(TRIALS):
        dev = _device(kind, keys, tmp_path, f"t07_{i}")
        tok = gen.generate("DEV-001", f"T07-{i}", 100, 1)
        assert dev.validate(tok).accepted is True
        dev2 = cls("DEV-001", keys, dev.data_dir)
        assert dev2.state.balance == 100
        assert dev2.state.last_counter == 1
        tok2 = gen.generate("DEV-001", f"T07b-{i}", 50, 2)
        assert dev2.validate(tok2).accepted is True


def test_T07b_crash_mid_commit_recovers(keys, gen, tmp_path):
    dev = _device("protected", keys, tmp_path, "t07b")
    dev.simulate_crash_after_commit = True
    tok = gen.generate("DEV-001", "T07c", 100, 1)
    with pytest.raises(CrashSimulated):
        dev.validate(tok)
    dev2 = ProtectedDevice("DEV-001", keys, dev.data_dir)
    assert dev2.boot_status == "CRASH_RECOVERED"
    assert dev2.validate(tok).accepted is False  # no double spend
    tok2 = gen.generate("DEV-001", "T07d", 50, 2)
    assert dev2.validate(tok2).accepted is True
