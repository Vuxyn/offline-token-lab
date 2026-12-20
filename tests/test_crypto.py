"""Unit tests for cryptographic primitives and key configuration."""

from __future__ import annotations

import hashlib
import hmac
import os
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.config import (
    KeyBundle,
    KeyConfigurationError,
    generate_ephemeral_keys,
    load_keys_from_env,
)
from src.crypto import (
    CryptoDecryptionError,
    build_aad,
    compute_genesis_head,
    compute_next_head,
    compute_token_hmac,
    decrypt_payload,
    encrypt_payload,
    verify_hash_chain,
    verify_token_hmac,
)
from src.models import LedgerEntry, TokenPayload


def test_key_bundle_enforces_length_and_separation() -> None:
    k1 = os.urandom(32)
    k2 = os.urandom(32)
    bundle = KeyBundle(hmac_key=k1, aes_key=k2)
    assert len(bundle.hmac_key) == 32
    assert len(bundle.aes_key) == 32

    with pytest.raises(KeyConfigurationError):
        KeyBundle(hmac_key=b"short", aes_key=k2)

    with pytest.raises(KeyConfigurationError):
        KeyBundle(hmac_key=k1, aes_key=b"short")

    with pytest.raises(KeyConfigurationError):
        KeyBundle(hmac_key=k1, aes_key=k1)


def test_load_keys_from_env_rejects_all_zero_placeholder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OFFLINE_TOKEN_HMAC_KEY_HEX", "00" * 32)
    monkeypatch.setenv("OFFLINE_TOKEN_AES_KEY_HEX", "11" * 32)
    with pytest.raises(KeyConfigurationError):
        load_keys_from_env(allow_ephemeral_fallback=False)


def test_load_keys_from_env_valid_hex(monkeypatch: pytest.MonkeyPatch) -> None:
    k1 = os.urandom(32).hex()
    k2 = os.urandom(32).hex()
    monkeypatch.setenv("OFFLINE_TOKEN_HMAC_KEY_HEX", k1)
    monkeypatch.setenv("OFFLINE_TOKEN_AES_KEY_HEX", k2)
    bundle = load_keys_from_env(allow_ephemeral_fallback=False)
    assert bundle.hmac_key.hex() == k1
    assert bundle.aes_key.hex() == k2


def test_aes_gcm_roundtrip_and_unique_nonces() -> None:
    keys = generate_ephemeral_keys()
    payload = TokenPayload(credit=250, counter=1, memo="test-memo")

    n1, ct1 = encrypt_payload(keys.aes_key, "METER-001", "TOK-1", payload)
    n2, ct2 = encrypt_payload(keys.aes_key, "METER-001", "TOK-1", payload)

    assert len(n1) == 12
    assert n1 != n2
    assert ct1 != ct2

    dec = decrypt_payload(keys.aes_key, "METER-001", "TOK-1", n1, ct1)
    assert dec == payload


def test_aes_gcm_rejects_wrong_key_aad_and_tampered_ciphertext() -> None:
    keys = generate_ephemeral_keys()
    other = generate_ephemeral_keys()
    payload = TokenPayload(credit=100, counter=1)
    nonce, ct = encrypt_payload(keys.aes_key, "METER-001", "TOK-1", payload)

    # Wrong AES key
    with pytest.raises(CryptoDecryptionError):
        decrypt_payload(other.aes_key, "METER-001", "TOK-1", nonce, ct)

    # Wrong AAD (device_id mismatch)
    with pytest.raises(CryptoDecryptionError):
        decrypt_payload(keys.aes_key, "METER-002", "TOK-1", nonce, ct)

    # Tampered ciphertext byte
    tampered_ct = bytearray(ct)
    tampered_ct[0] ^= 0x01
    with pytest.raises(CryptoDecryptionError):
        decrypt_payload(keys.aes_key, "METER-001", "TOK-1", nonce, bytes(tampered_ct))

    # Tampered GCM tag byte
    tampered_tag = bytearray(ct)
    tampered_tag[-1] ^= 0x80
    with pytest.raises(CryptoDecryptionError):
        decrypt_payload(keys.aes_key, "METER-001", "TOK-1", nonce, bytes(tampered_tag))

    # Invalid nonce length
    with pytest.raises(CryptoDecryptionError):
        decrypt_payload(keys.aes_key, "METER-001", "TOK-1", b"short", ct)


def test_hmac_verification_and_tampering() -> None:
    keys = generate_ephemeral_keys()
    other = generate_ephemeral_keys()
    nonce = os.urandom(12)
    ct = os.urandom(48)

    mac = compute_token_hmac(keys.hmac_key, "METER-001", "TOK-1", nonce, ct)
    assert verify_token_hmac(keys.hmac_key, "METER-001", "TOK-1", nonce, ct, mac)
    assert not verify_token_hmac(other.hmac_key, "METER-001", "TOK-1", nonce, ct, mac)
    assert not verify_token_hmac(keys.hmac_key, "METER-002", "TOK-1", nonce, ct, mac)
    assert not verify_token_hmac(keys.hmac_key, "METER-001", "TOK-2", nonce, ct, mac)

    bad_mac = bytearray(mac)
    bad_mac[0] ^= 0xFF
    assert not verify_token_hmac(keys.hmac_key, "METER-001", "TOK-1", nonce, ct, bytes(bad_mac))
    assert not verify_token_hmac(keys.hmac_key, "METER-001", "TOK-1", nonce, ct, b"short")


def test_hash_chain_verification_and_tamper_detection() -> None:
    dev = "METER-001"
    h0 = compute_genesis_head(dev)
    h1 = compute_next_head(h0, 1, "TOK-1", 100)
    h2 = compute_next_head(h1, 2, "TOK-2", 250)

    ledger = [
        LedgerEntry(1, 1, "TOK-1", 100, 100, h0, h1),
        LedgerEntry(2, 2, "TOK-2", 150, 250, h1, h2),
    ]
    ok, _ = verify_hash_chain(dev, ledger, h2)
    assert ok

    # Modifying historical balance breaks chain
    tampered_ledger = [
        LedgerEntry(1, 1, "TOK-1", 100, 999, h0, h1),
        ledger[1],
    ]
    ok_bad, _ = verify_hash_chain(dev, tampered_ledger, h2)
    assert not ok_bad

    # Mismatched final head fails
    ok_head, _ = verify_hash_chain(dev, ledger, h1)
    assert not ok_head


def test_fips_180_4_sha256_standard_vector() -> None:
    """Verify FIPS 180-4 SHA-256 test vector and deterministic chain hashing."""
    expected_abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert hashlib.sha256(b"abc").hexdigest() == expected_abc

    genesis = compute_genesis_head("METER-001")
    assert genesis == hashlib.sha256(b"GENESIS|METER-001").hexdigest()
    next_head = compute_next_head(genesis, 1, "TOK-1", 100)
    assert next_head == hashlib.sha256(f"{genesis}|1|TOK-1|100".encode("utf-8")).hexdigest()


def test_rfc_4231_hmac_sha256_standard_vectors() -> None:
    """Verify RFC 4231 / FIPS 198-1 HMAC-SHA-256 official test cases 1 and 2."""
    # RFC 4231 Test Case 1
    key_1 = bytes.fromhex("0b" * 20)
    data_1 = b"Hi There"
    expected_1 = "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"
    assert hmac.new(key_1, data_1, hashlib.sha256).hexdigest() == expected_1

    # RFC 4231 Test Case 2
    key_2 = b"Jefe"
    data_2 = b"what do ya want for nothing?"
    expected_2 = "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
    assert hmac.new(key_2, data_2, hashlib.sha256).hexdigest() == expected_2


def test_nist_sp_800_38d_aes_256_gcm_standard_vectors() -> None:
    """Verify NIST SP 800-38D AES-256-GCM known-answer test vectors (Test Cases 13 & 14)."""
    zero_key = bytes(32)
    zero_iv = bytes(12)
    aesgcm = AESGCM(zero_key)

    # Test Case 13: empty plaintext, empty AAD -> 16-byte authentication tag
    ct_tc13 = aesgcm.encrypt(zero_iv, b"", b"")
    assert ct_tc13.hex() == "530f8afbc74536b9a963b4f1c4cb738b"
    assert aesgcm.decrypt(zero_iv, ct_tc13, b"") == b""

    # Test Case 14: 16-byte all-zero plaintext, empty AAD -> ciphertext || tag
    pt_tc14 = bytes(16)
    ct_tc14 = aesgcm.encrypt(zero_iv, pt_tc14, b"")
    assert ct_tc14[:16].hex() == "cea7403d4d606b6e074ec5d3baf39d18"
    assert ct_tc14[16:].hex() == "d0d1c8a799996bf0265b98b5d48ab919"
    assert aesgcm.decrypt(zero_iv, ct_tc14, b"") == pt_tc14


def test_length_prefixed_domain_separation_prevents_boundary_collision() -> None:
    """Verify length-prefixed AAD and HMAC inputs prevent concatenation ambiguity."""
    keys = generate_ephemeral_keys()
    nonce = bytes(12)
    ct = b"sample-ciphertext-payload"

    aad_a = build_aad("AB", "C")
    aad_b = build_aad("A", "BC")
    assert aad_a != aad_b

    mac_a = compute_token_hmac(keys.hmac_key, "AB", "C", nonce, ct)
    mac_b = compute_token_hmac(keys.hmac_key, "A", "BC", nonce, ct)
    assert mac_a != mac_b
