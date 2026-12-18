"""Cryptographic primitives for the offline token lab.

Three primitives/mechanisms are implemented here:

(a) HMAC-SHA-256 -- token authentication (encrypt-then-MAC).
(b) SHA-256 hash chain -- state integrity. Every committed state is chained
    to the previous one, so a restored (rolled back) state can be detected
    by comparing chain heads.
(c) AES-256-GCM -- confidentiality of the token payload (credit + counter).

Key management in this lab: two independent 32-byte keys (one for the MAC,
one for the encryption) are generated once and stored in data/keys.json
with mode 0600. In a production system these would be provisioned into the
device through a secure channel, never generated on first boot.
"""

import hashlib
import hmac as hmac_mod
import json
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAC_KEY_LEN = 32
ENC_KEY_LEN = 32
GCM_NONCE_LEN = 12

__all__ = [
    "MAC_KEY_LEN",
    "ENC_KEY_LEN",
    "GCM_NONCE_LEN",
    "InvalidTag",
    "generate_key",
    "hmac_sha256",
    "token_mac",
    "aes_gcm_encrypt",
    "aes_gcm_decrypt",
    "genesis_head",
    "chain_step",
    "verify_chain",
    "load_or_create_keys",
]


def generate_key(nbytes: int = 32) -> bytes:
    """Generate a fresh random key."""
    return secrets.token_bytes(nbytes)


def hmac_sha256(key: bytes, data: bytes) -> bytes:
    """HMAC-SHA-256 (RFC 2104) over data."""
    return hmac_mod.new(key, data, hashlib.sha256).digest()


def token_mac(key_mac: bytes, device_id: str, token_id: str,
              nonce: bytes, ciphertext: bytes) -> bytes:
    """MAC over the whole token envelope (encrypt-then-MAC).

    Covers device id, token id, the AES-GCM nonce and the ciphertext, so no
    field of a token can be altered without invalidating the MAC.
    """
    data = (
        device_id.encode("utf-8") + b"|"
        + token_id.encode("utf-8") + b"|"
        + nonce + b"|" + ciphertext
    )
    return hmac_sha256(key_mac, data)


def aes_gcm_encrypt(key_enc: bytes, plaintext: bytes) -> tuple[bytes, bytes]:
    """AES-256-GCM encryption. Returns (nonce, ciphertext||tag)."""
    nonce = secrets.token_bytes(GCM_NONCE_LEN)
    ciphertext = AESGCM(key_enc).encrypt(nonce, plaintext, None)
    return nonce, ciphertext


def aes_gcm_decrypt(key_enc: bytes, nonce: bytes, ciphertext: bytes) -> bytes:
    """AES-256-GCM decryption. Raises InvalidTag if tampered."""
    return AESGCM(key_enc).decrypt(nonce, ciphertext, None)


def genesis_head(device_id: str) -> bytes:
    """Chain head of the empty (genesis) state for a device."""
    return hashlib.sha256(b"GENESIS|" + device_id.encode("utf-8")).digest()


def chain_step(prev_head: bytes, counter: int, token_id: str,
               balance: int) -> bytes:
    """One step of the state hash chain.

    head_i = SHA-256(head_{i-1} || counter || token_id || balance_after)
    """
    data = (
        prev_head + b"|"
        + str(counter).encode("utf-8") + b"|"
        + token_id.encode("utf-8") + b"|"
        + str(balance).encode("utf-8")
    )
    return hashlib.sha256(data).digest()


def verify_chain(device_id: str, tx_log: list, head_hex: str) -> bool:
    """Recompute the hash chain from genesis over tx_log and compare heads.

    Returns False if any log entry was altered or the stored head does not
    match the recomputed head.
    """
    head = genesis_head(device_id)
    for entry in tx_log:
        head = chain_step(
            head,
            int(entry["counter"]),
            str(entry["token_id"]),
            int(entry["balance_after"]),
        )
        if head.hex() != entry["head"]:
            return False
    return head.hex() == head_hex


def load_or_create_keys(path: str | Path) -> dict:
    """Load the lab keys from JSON, creating them on first run.

    The file is written with mode 0600. Keys are hex-encoded in the file.
    """
    path = Path(path)
    if path.exists():
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        return {
            "mac": bytes.fromhex(raw["k_mac"]),
            "enc": bytes.fromhex(raw["k_enc"]),
        }
    keys = {"mac": generate_key(MAC_KEY_LEN), "enc": generate_key(ENC_KEY_LEN)}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(
            {"k_mac": keys["mac"].hex(), "k_enc": keys["enc"].hex()},
            fh, indent=2,
        )
    return keys
