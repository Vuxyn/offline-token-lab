"""Configuration and cryptographic key provisioning."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

KEY_LENGTH_BYTES = 32
DEFAULT_DEVICE_ID = "METER-001"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


class KeyConfigurationError(ValueError):
    """Raised when cryptographic key configuration is invalid."""


@dataclass(frozen=True)
class KeyBundle:
    """Separate 256-bit keys for Encrypt-then-MAC token protection."""

    hmac_key: bytes
    aes_key: bytes

    def __post_init__(self) -> None:
        if len(self.hmac_key) != KEY_LENGTH_BYTES:
            raise KeyConfigurationError(
                f"HMAC key must be {KEY_LENGTH_BYTES} bytes, got {len(self.hmac_key)}"
            )
        if len(self.aes_key) != KEY_LENGTH_BYTES:
            raise KeyConfigurationError(
                f"AES key must be {KEY_LENGTH_BYTES} bytes, got {len(self.aes_key)}"
            )
        if self.hmac_key == self.aes_key:
            raise KeyConfigurationError(
                "HMAC key and AES key must be distinct (key separation requirement)"
            )


def generate_ephemeral_keys() -> KeyBundle:
    """Generate fresh cryptographically secure random 256-bit keys."""
    hmac_key = secrets.token_bytes(KEY_LENGTH_BYTES)
    aes_key = secrets.token_bytes(KEY_LENGTH_BYTES)
    while aes_key == hmac_key:
        aes_key = secrets.token_bytes(KEY_LENGTH_BYTES)
    return KeyBundle(hmac_key=hmac_key, aes_key=aes_key)


def _parse_hex_key(raw_hex: str, name: str) -> bytes:
    cleaned = raw_hex.strip()
    try:
        key_bytes = bytes.fromhex(cleaned)
    except ValueError as exc:
        raise KeyConfigurationError(f"{name} is not valid hexadecimal") from exc
    if len(key_bytes) != KEY_LENGTH_BYTES:
        raise KeyConfigurationError(
            f"{name} must decode to {KEY_LENGTH_BYTES} bytes, got {len(key_bytes)}"
        )
    if key_bytes == b"\x00" * KEY_LENGTH_BYTES:
        raise KeyConfigurationError(f"{name} cannot be an all-zero placeholder key")
    return key_bytes


def load_keys_from_env(allow_ephemeral_fallback: bool = True) -> KeyBundle:
    """Load keys from environment variables, or generate ephemeral keys if unset."""
    hmac_hex = os.getenv("OFFLINE_TOKEN_HMAC_KEY_HEX")
    aes_hex = os.getenv("OFFLINE_TOKEN_AES_KEY_HEX")

    if not hmac_hex and not aes_hex:
        if allow_ephemeral_fallback:
            return generate_ephemeral_keys()
        raise KeyConfigurationError(
            "Environment keys OFFLINE_TOKEN_HMAC_KEY_HEX and OFFLINE_TOKEN_AES_KEY_HEX are not set"
        )

    if not hmac_hex or not aes_hex:
        raise KeyConfigurationError(
            "Both OFFLINE_TOKEN_HMAC_KEY_HEX and OFFLINE_TOKEN_AES_KEY_HEX must be set together"
        )

    return KeyBundle(
        hmac_key=_parse_hex_key(hmac_hex, "OFFLINE_TOKEN_HMAC_KEY_HEX"),
        aes_key=_parse_hex_key(aes_hex, "OFFLINE_TOKEN_AES_KEY_HEX"),
    )


def get_default_data_dir() -> Path:
    """Return configured runtime storage directory."""
    raw = os.getenv("OFFLINE_TOKEN_DATA_DIR", "./data")
    return Path(raw).resolve()
