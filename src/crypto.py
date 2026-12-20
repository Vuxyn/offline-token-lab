"""Cryptographic primitives: AES-256-GCM, HMAC-SHA-256, and SHA-256 hash chain."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import struct
from typing import Sequence

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.models import LedgerEntry, TokenPayload

NONCE_LENGTH_BYTES = 12
GCM_TAG_LENGTH_BYTES = 16
HMAC_DIGEST_LENGTH_BYTES = 32
TOKEN_DOMAIN_SEPARATOR = b"OFFLINE_TOKEN_V1"
AAD_DOMAIN_SEPARATOR = b"OFFLINE_TOKEN_AAD_V1"


class CryptoDecryptionError(ValueError):
    """Raised when AES-256-GCM decryption or authentication tag check fails."""


def _length_prefixed(*parts: bytes) -> bytes:
    """Encode byte fields with 4-byte big-endian length prefixes to prevent ambiguity."""
    chunks: list[bytes] = []
    for part in parts:
        chunks.append(struct.pack(">I", len(part)))
        chunks.append(part)
    return b"".join(chunks)


def build_aad(device_id: str, token_id: str) -> bytes:
    """Build Associated Authenticated Data binding token metadata to ciphertext."""
    return _length_prefixed(
        AAD_DOMAIN_SEPARATOR,
        device_id.encode("utf-8"),
        token_id.encode("utf-8"),
    )


def encrypt_payload(
    aes_key: bytes,
    device_id: str,
    token_id: str,
    payload: TokenPayload,
) -> tuple[bytes, bytes]:
    """Encrypt token payload with AES-256-GCM using a fresh 12-byte CSPRNG nonce."""
    nonce = secrets.token_bytes(NONCE_LENGTH_BYTES)
    plaintext = json.dumps(
        payload.to_dict(),
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    aad = build_aad(device_id, token_id)
    ciphertext = AESGCM(aes_key).encrypt(nonce, plaintext, aad)
    return nonce, ciphertext


def decrypt_payload(
    aes_key: bytes,
    device_id: str,
    token_id: str,
    nonce: bytes,
    ciphertext: bytes,
) -> TokenPayload:
    """Decrypt and authenticate AES-256-GCM payload."""
    if len(nonce) != NONCE_LENGTH_BYTES:
        raise CryptoDecryptionError(
            f"Nonce must be {NONCE_LENGTH_BYTES} bytes, got {len(nonce)}"
        )
    if len(ciphertext) < GCM_TAG_LENGTH_BYTES:
        raise CryptoDecryptionError("Ciphertext shorter than GCM authentication tag")

    aad = build_aad(device_id, token_id)
    try:
        plaintext = AESGCM(aes_key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise CryptoDecryptionError("AES-256-GCM authentication tag verification failed") from exc
    except Exception as exc:
        raise CryptoDecryptionError(f"AES-256-GCM decryption error: {exc}") from exc

    try:
        decoded = json.loads(plaintext.decode("utf-8"))
        return TokenPayload.from_dict(decoded)
    except Exception as exc:
        raise CryptoDecryptionError(f"Decrypted payload invalid: {exc}") from exc


def compute_token_hmac(
    hmac_key: bytes,
    device_id: str,
    token_id: str,
    nonce: bytes,
    ciphertext: bytes,
) -> bytes:
    """Compute Encrypt-then-MAC HMAC-SHA-256 over canonical token fields."""
    message = _length_prefixed(
        TOKEN_DOMAIN_SEPARATOR,
        device_id.encode("utf-8"),
        token_id.encode("utf-8"),
        nonce,
        ciphertext,
    )
    return hmac.new(hmac_key, message, hashlib.sha256).digest()


def verify_token_hmac(
    hmac_key: bytes,
    device_id: str,
    token_id: str,
    nonce: bytes,
    ciphertext: bytes,
    provided_mac: bytes,
) -> bool:
    """Verify token HMAC-SHA-256 using constant-time comparison."""
    if len(provided_mac) != HMAC_DIGEST_LENGTH_BYTES:
        return False
    expected = compute_token_hmac(hmac_key, device_id, token_id, nonce, ciphertext)
    return hmac.compare_digest(expected, provided_mac)


def compute_genesis_head(device_id: str) -> str:
    """Compute deterministic genesis hash head for a device's state chain."""
    data = f"GENESIS|{device_id}".encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def compute_next_head(
    prev_head: str,
    counter: int,
    token_id: str,
    balance_after: int,
) -> str:
    """Compute SHA-256(head_{i-1} || counter || token_id || balance_after)."""
    material = f"{prev_head}|{counter}|{token_id}|{balance_after}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def verify_hash_chain(
    device_id: str,
    ledger: Sequence[LedgerEntry],
    expected_head: str,
) -> tuple[bool, str]:
    """Recompute the entire SHA-256 hash chain from genesis and verify integrity."""
    head = compute_genesis_head(device_id)
    for idx, entry in enumerate(ledger, start=1):
        if entry.version != idx:
            return False, f"Ledger version discontinuity at index {idx}: got {entry.version}"
        if not hmac.compare_digest(entry.prev_head, head):
            return False, f"Broken hash-chain link at version {idx}"
        recomputed = compute_next_head(
            prev_head=head,
            counter=entry.counter,
            token_id=entry.token_id,
            balance_after=entry.balance_after,
        )
        if not hmac.compare_digest(recomputed, entry.state_head):
            return False, f"Hash mismatch at ledger version {idx}"
        head = recomputed

    if not hmac.compare_digest(head, expected_head):
        return False, "Final state_head does not match recomputed chain head"
    return True, "Hash chain verified from genesis"
