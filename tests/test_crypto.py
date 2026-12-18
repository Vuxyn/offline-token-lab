"""Tests for the cryptographic primitives (core/crypto.py)."""

import pytest

from core.crypto import (
    aes_gcm_decrypt,
    aes_gcm_encrypt,
    chain_step,
    genesis_head,
    generate_key,
    hmac_sha256,
    token_mac,
    verify_chain,
)


def test_hmac_is_deterministic_and_keyed():
    key = generate_key()
    data = b"DEV-001|T-1"
    assert hmac_sha256(key, data) == hmac_sha256(key, data)
    assert hmac_sha256(key, data) != hmac_sha256(generate_key(), data)
    assert hmac_sha256(key, data) != hmac_sha256(key, b"DEV-001|T-2")


def test_token_mac_covers_all_fields():
    key = generate_key()
    mac = token_mac(key, "DEV-001", "T-1", b"n" * 12, b"ct")
    assert mac != token_mac(key, "DEV-002", "T-1", b"n" * 12, b"ct")
    assert mac != token_mac(key, "DEV-001", "T-2", b"n" * 12, b"ct")
    assert mac != token_mac(key, "DEV-001", "T-1", b"m" * 12, b"ct")
    assert mac != token_mac(key, "DEV-001", "T-1", b"n" * 12, b"cx")


def test_aes_gcm_roundtrip():
    key = generate_key()
    nonce, ct = aes_gcm_encrypt(key, b'{"credit": 100, "counter": 7}')
    assert aes_gcm_decrypt(key, nonce, ct) == b'{"credit": 100, "counter": 7}'


def test_aes_gcm_tampered_ciphertext_fails():
    from cryptography.exceptions import InvalidTag

    key = generate_key()
    nonce, ct = aes_gcm_encrypt(key, b"hello")
    tampered = bytes([ct[0] ^ 0x01]) + ct[1:]
    with pytest.raises(InvalidTag):
        aes_gcm_decrypt(key, nonce, tampered)


def test_aes_gcm_wrong_key_fails():
    from cryptography.exceptions import InvalidTag

    key = generate_key()
    nonce, ct = aes_gcm_encrypt(key, b"hello")
    with pytest.raises(InvalidTag):
        aes_gcm_decrypt(generate_key(), nonce, ct)


def test_hash_chain_deterministic():
    head0 = genesis_head("DEV-001")
    h1 = chain_step(head0, 1, "T-1", 100)
    h2 = chain_step(h1, 2, "T-2", 150)
    assert h1 == chain_step(head0, 1, "T-1", 100)
    assert h2 != h1
    assert h2 != chain_step(h1, 2, "T-2", 151)  # balance matters


def test_verify_chain_detects_tampered_log():
    log = []
    head = genesis_head("DEV-001")
    for counter, tid, bal in [(1, "T-1", 100), (2, "T-2", 150)]:
        head = chain_step(head, counter, tid, bal)
        log.append({"counter": counter, "token_id": tid,
                    "balance_after": bal, "head": head.hex()})
    assert verify_chain("DEV-001", log, head.hex()) is True
    tampered = [dict(e) for e in log]
    tampered[0]["balance_after"] = 101
    assert verify_chain("DEV-001", tampered, head.hex()) is False
    assert verify_chain("DEV-001", log, "00" * 32) is False
