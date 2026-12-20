"""Functional, security, rollback, and crash-recovery tests for Basic vs Protected validators."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from src.config import DEFAULT_DEVICE_ID, KeyBundle, generate_ephemeral_keys
from src.issuer import TokenIssuer
from src.models import StatusCode, Token
from src.simulator import flip_hex_byte
from src.validator import (
    BasicDeviceValidator,
    CommitCrashSimulatedError,
    ProtectedDeviceValidator,
)


@pytest.fixture()
def lab_env(tmp_path: Path):
    keys = generate_ephemeral_keys()
    issuer = TokenIssuer(keys)
    basic = BasicDeviceValidator(
        device_id=DEFAULT_DEVICE_ID,
        keys=keys,
        state_dir=tmp_path / "basic_state",
    )
    protected = ProtectedDeviceValidator(
        device_id=DEFAULT_DEVICE_ID,
        keys=keys,
        state_dir=tmp_path / "protected_state",
        counter_dir=tmp_path / "protected_counter",
    )
    return tmp_path, keys, issuer, basic, protected


def test_t01_valid_token_first_use(lab_env) -> None:
    _, _, issuer, basic, protected = lab_env
    tok = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)

    r_b = basic.validate(tok)
    r_p = protected.validate(tok)

    assert r_b.accepted and r_b.status == StatusCode.ACCEPTED and r_b.balance_after == 100
    assert r_p.accepted and r_p.status == StatusCode.ACCEPTED and r_p.balance_after == 100
    assert basic.total_durable_writes() == 1
    assert protected.total_durable_writes() == 2


def test_t02_direct_replay_rejected_on_both(lab_env) -> None:
    _, _, issuer, basic, protected = lab_env
    tok = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)

    assert basic.validate(tok).accepted
    assert protected.validate(tok).accepted

    r_b = basic.validate(tok)
    r_p = protected.validate(tok)

    assert not r_b.accepted and r_b.status == StatusCode.REPLAY_DETECTED
    assert not r_p.accepted and r_p.status == StatusCode.REPLAY_DETECTED


def test_stale_counter_with_new_token_id_rejected(lab_env) -> None:
    _, _, issuer, basic, protected = lab_env
    t1 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100, counter=5)
    assert basic.validate(t1).accepted
    assert protected.validate(t1).accepted

    t_old = issuer.issue_token(DEFAULT_DEVICE_ID, credit=50, counter=4)
    r_b = basic.validate(t_old)
    r_p = protected.validate(t_old)
    assert not r_b.accepted and r_b.status == StatusCode.STALE_COUNTER
    assert not r_p.accepted and r_p.status == StatusCode.STALE_COUNTER


@pytest.mark.parametrize("field", ["ciphertext_hex", "hmac_hex", "nonce_hex"])
def test_t03_tampered_token_rejected(lab_env, field: str) -> None:
    _, _, issuer, basic, protected = lab_env
    tok = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)
    data = tok.to_dict()
    data[field] = flip_hex_byte(data[field], 0)

    r_b = basic.validate(data)
    r_p = protected.validate(data)

    assert not r_b.accepted and r_b.status == StatusCode.HMAC_INVALID
    assert not r_p.accepted and r_p.status == StatusCode.HMAC_INVALID


def test_malformed_token_rejected(lab_env) -> None:
    _, _, _, basic, protected = lab_env
    for bad in ["{not json", {"device_id": "METER-001"}, 12345]:
        r_b = basic.validate(bad)  # type: ignore[arg-type]
        r_p = protected.validate(bad)  # type: ignore[arg-type]
        assert not r_b.accepted and r_b.status == StatusCode.INVALID_FORMAT
        assert not r_p.accepted and r_p.status == StatusCode.INVALID_FORMAT


def test_t04_wrong_device_token_rejected(lab_env) -> None:
    _, _, issuer, basic, protected = lab_env
    tok = issuer.issue_token("METER-OTHER-002", credit=100)

    r_b = basic.validate(tok)
    r_p = protected.validate(tok)

    assert not r_b.accepted and r_b.status == StatusCode.WRONG_DEVICE
    assert not r_p.accepted and r_p.status == StatusCode.WRONG_DEVICE


def test_t05_wrong_hmac_key_and_wrong_aes_key(lab_env) -> None:
    _, keys, _, basic, protected = lab_env
    other = generate_ephemeral_keys()

    # Wrong HMAC key
    rogue_issuer = TokenIssuer(other)
    tok_bad_hmac = rogue_issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)
    assert basic.validate(tok_bad_hmac).status == StatusCode.HMAC_INVALID
    assert protected.validate(tok_bad_hmac).status == StatusCode.HMAC_INVALID

    # Correct HMAC key, wrong AES key -> passes HMAC, fails AES-256-GCM tag check
    mixed = KeyBundle(hmac_key=keys.hmac_key, aes_key=other.aes_key)
    mixed_issuer = TokenIssuer(mixed)
    tok_bad_aes = mixed_issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)
    r_b = basic.validate(tok_bad_aes)
    r_p = protected.validate(tok_bad_aes)
    assert not r_b.accepted and r_b.status == StatusCode.DECRYPTION_FAILED and r_b.hmac_verified
    assert not r_p.accepted and r_p.status == StatusCode.DECRYPTION_FAILED and r_p.hmac_verified


def test_t06_t07_rollback_attack_defeats_basic_but_blocked_by_protected(lab_env) -> None:
    tmp_path, _, issuer, basic, protected = lab_env

    # Initial token
    t1 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)
    assert basic.validate(t1).accepted
    assert protected.validate(t1).accepted

    # Capture snapshot before Token #2
    snap_b = tmp_path / "snap_basic.json"
    snap_p = tmp_path / "snap_prot.json"
    basic.take_local_snapshot(snap_b)
    protected.take_local_snapshot(snap_p)

    # Redeem Token #2
    t2 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=125)
    assert basic.validate(t2).balance_after == 225
    assert protected.validate(t2).balance_after == 225

    # Roll back local storage to pre-Token-#2 snapshot
    basic.restore_local_snapshot(snap_b)
    protected.restore_local_snapshot(snap_p)

    # Replay Token #2
    res_b = basic.validate(t2)
    res_p = protected.validate(t2)

    # Basic accepts replay (vulnerable)
    assert res_b.accepted is True
    assert res_b.hmac_verified is True
    assert res_b.rollback_detected is False
    assert res_b.balance_after == 225

    # Protected detects rollback and blocks replay
    assert res_p.accepted is False
    assert res_p.hmac_verified is True
    assert res_p.rollback_detected is True
    assert res_p.status == StatusCode.ROLLBACK_DETECTED


def test_t08_local_state_tampering_detected_by_hash_chain(lab_env) -> None:
    _, _, issuer, basic, protected = lab_env
    t1 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)
    assert basic.validate(t1).accepted
    assert protected.validate(t1).accepted

    # Directly inflate balance in local_state.json
    for store in (basic.local_store, protected.local_store):
        data = json.loads(store.state_path.read_text(encoding="utf-8"))
        data["balance"] = 99999
        data["ledger"][0]["balance_after"] = 99999
        store.state_path.write_text(json.dumps(data), encoding="utf-8")

    t2 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=50)
    r_b = basic.validate(t2)
    r_p = protected.validate(t2)

    assert r_b.accepted  # Basic cannot detect local state modification
    assert not r_p.accepted
    assert r_p.status == StatusCode.STATE_TAMPERED


def test_t09_clean_restart_preserves_state(lab_env) -> None:
    tmp_path, keys, issuer, basic, protected = lab_env
    t1 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)
    assert basic.validate(t1).accepted
    assert protected.validate(t1).accepted

    # Re-instantiate devices from disk
    basic2 = BasicDeviceValidator(DEFAULT_DEVICE_ID, keys, tmp_path / "basic_state")
    prot2 = ProtectedDeviceValidator(
        DEFAULT_DEVICE_ID,
        keys,
        tmp_path / "protected_state",
        tmp_path / "protected_counter",
    )

    # Old token still rejected
    assert basic2.validate(t1).status == StatusCode.REPLAY_DETECTED
    assert prot2.validate(t1).status == StatusCode.REPLAY_DETECTED

    # New token accepted with accumulated balance
    t2 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=60)
    assert basic2.validate(t2).balance_after == 160
    assert prot2.validate(t2).balance_after == 160


def test_t10_mid_commit_crash_roll_forward_recovery(lab_env) -> None:
    tmp_path, keys, issuer, _, protected = lab_env
    t1 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=100)

    with pytest.raises(CommitCrashSimulatedError):
        protected.validate(t1, inject_mid_commit_crash=True)

    # Local state advanced to v1, trusted counter stayed at v0
    assert protected.get_state().version == 1
    assert protected.get_trusted_counter().version == 0

    # Restart device after power failure
    prot_restarted = ProtectedDeviceValidator(
        DEFAULT_DEVICE_ID,
        keys,
        tmp_path / "protected_state",
        tmp_path / "protected_counter",
    )

    # Replaying interrupted token triggers roll-forward recovery and rejects replay
    res_replay = prot_restarted.validate(t1)
    assert res_replay.recovered_from_crash is True
    assert res_replay.accepted is False
    assert res_replay.status == StatusCode.REPLAY_DETECTED
    assert prot_restarted.get_trusted_counter().version == 1

    # Fresh token works cleanly post-recovery
    t2 = issuer.issue_token(DEFAULT_DEVICE_ID, credit=50)
    res_next = prot_restarted.validate(t2)
    assert res_next.accepted is True
    assert res_next.balance_after == 150
