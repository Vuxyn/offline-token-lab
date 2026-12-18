"""Token tampering: alter one field of a token without re-computing the MAC.

Modes:
  * "ciphertext" -- flip one byte of the AES-GCM ciphertext.
  * "mac"        -- flip one byte of the HMAC.
  * "token_id"   -- change the token id string.

Because the construction is encrypt-then-MAC, every mode must fail at the
HMAC check before any decryption or state lookup happens.
"""

import copy

from core.token_generator import Token


def _flip(data: bytes) -> bytes:
    mutated = bytearray(data)
    mutated[0] ^= 0x01
    return bytes(mutated)


def tamper_attack(device, token: Token, mode: str = "ciphertext") -> dict:
    """Submit a tampered copy of the token. Returns the outcome."""
    mutated = copy.deepcopy(token)
    if mode == "ciphertext":
        mutated.ciphertext = _flip(token.ciphertext)
    elif mode == "mac":
        mutated.mac = _flip(token.mac)
    elif mode == "token_id":
        mutated.token_id = token.token_id + "-X"
    else:
        raise ValueError(f"unknown tamper mode: {mode}")
    result = device.validate(mutated)
    return {
        "mode": mode,
        "accepted": result.accepted,
        "reason": result.reason,
    }
