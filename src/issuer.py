"""Offline token generator / issuer."""

from __future__ import annotations

import secrets
from collections import defaultdict

from src.config import KeyBundle
from src.crypto import compute_token_hmac, encrypt_payload
from src.models import Token, TokenPayload


class TokenIssuer:
    """Issues AES-256-GCM encrypted and HMAC-SHA-256 authenticated offline tokens."""

    def __init__(self, keys: KeyBundle) -> None:
        self._keys = keys
        self._device_counters: dict[str, int] = defaultdict(int)

    def next_counter(self, device_id: str) -> int:
        """Peek at the next counter value for a device without incrementing."""
        return self._device_counters[device_id] + 1

    def set_counter(self, device_id: str, value: int) -> None:
        """Explicitly set the issuer counter (useful for custom test setups)."""
        if value < 0:
            raise ValueError("Counter cannot be negative")
        self._device_counters[device_id] = value

    def issue_token(
        self,
        device_id: str,
        credit: int,
        counter: int | None = None,
        token_id: str | None = None,
        memo: str = "",
    ) -> Token:
        """Create an authenticated, confidential offline token for a target device."""
        if not device_id or not isinstance(device_id, str):
            raise ValueError("device_id must be a non-empty string")
        if credit <= 0:
            raise ValueError("credit must be a positive integer")

        if counter is None:
            self._device_counters[device_id] += 1
            assigned_counter = self._device_counters[device_id]
        else:
            if counter <= 0:
                raise ValueError("counter must be a positive integer")
            assigned_counter = counter
            if counter > self._device_counters[device_id]:
                self._device_counters[device_id] = counter

        assigned_token_id = token_id or f"TOK-{secrets.token_hex(6).upper()}"
        payload = TokenPayload(credit=credit, counter=assigned_counter, memo=memo)

        nonce, ciphertext = encrypt_payload(
            aes_key=self._keys.aes_key,
            device_id=device_id,
            token_id=assigned_token_id,
            payload=payload,
        )
        mac = compute_token_hmac(
            hmac_key=self._keys.hmac_key,
            device_id=device_id,
            token_id=assigned_token_id,
            nonce=nonce,
            ciphertext=ciphertext,
        )

        return Token(
            device_id=device_id,
            token_id=assigned_token_id,
            nonce_hex=nonce.hex(),
            ciphertext_hex=ciphertext.hex(),
            hmac_hex=mac.hex(),
            version=1,
        )
