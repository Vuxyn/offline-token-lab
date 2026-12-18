"""Stateless token verification (no device state involved).

Checks, in order:
  1. HMAC-SHA-256 over the token envelope (constant-time compare).
  2. AES-256-GCM decryption of the payload (fails on any tampering).
  3. Payload structure (credit and counter are integers, counter > 0).

Device binding, counter monotonicity and the used-token registry are
stateful checks and live in the device classes, not here.
"""

import hmac as hmac_mod
import json
from dataclasses import dataclass

from .crypto import InvalidTag, aes_gcm_decrypt, token_mac
from .token_generator import Token


class TokenError(Exception):
    """Base class for token verification failures."""


class MacMismatch(TokenError):
    """HMAC verification failed: the token was altered or mis-issued."""


class DecryptionFailed(TokenError):
    """AES-256-GCM decryption failed: the ciphertext was tampered with."""


class MalformedToken(TokenError):
    """Payload does not decode to a valid credit/counter pair."""


@dataclass
class Payload:
    credit: int
    counter: int


@dataclass
class VerificationOutcome:
    accepted: bool
    reason: str
    credit: int | None = None
    counter: int | None = None


def verify_token_payload(keys: dict, token: Token) -> Payload:
    """Verify MAC, decrypt the payload, return (credit, counter).

    Raises MacMismatch / DecryptionFailed / MalformedToken on failure.
    """
    expected = token_mac(
        keys["mac"], token.device_id, token.token_id,
        token.nonce, token.ciphertext,
    )
    if not hmac_mod.compare_digest(expected, token.mac):
        raise MacMismatch("HMAC verification failed")
    try:
        plaintext = aes_gcm_decrypt(keys["enc"], token.nonce, token.ciphertext)
    except InvalidTag as exc:
        raise DecryptionFailed("AES-GCM authentication failed") from exc
    try:
        data = json.loads(plaintext.decode("utf-8"))
        credit = int(data["credit"])
        counter = int(data["counter"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise MalformedToken("payload is not a valid credit/counter pair") from exc
    if credit < 0 or counter <= 0:
        raise MalformedToken("credit/counter out of range")
    return Payload(credit=credit, counter=counter)
