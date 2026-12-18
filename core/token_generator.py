"""Token format and generation.

Token (wire format, JSON):

    {
      "device_id":  "DEV-001",        # identity of the target device
      "token_id":   "T-0000001",      # unique token identifier
      "nonce":      "<base64>",       # AES-256-GCM nonce (12 bytes)
      "ciphertext": "<base64>",       # AES-256-GCM of {"credit": int, "counter": int}
      "mac":        "<hex>",          # HMAC-SHA-256 over device_id|token_id|nonce|ciphertext
    }

The sensitive payload (credit and counter) is encrypted with AES-256-GCM,
and the whole envelope is authenticated with HMAC-SHA-256
(encrypt-then-MAC). A token therefore cannot be read, and no field of it
can be altered, without the keys.
"""

import base64
import json
from dataclasses import dataclass

from .crypto import aes_gcm_encrypt, token_mac


@dataclass
class Token:
    device_id: str
    token_id: str
    nonce: bytes
    ciphertext: bytes
    mac: bytes

    def to_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "token_id": self.token_id,
            "nonce": base64.b64encode(self.nonce).decode("ascii"),
            "ciphertext": base64.b64encode(self.ciphertext).decode("ascii"),
            "mac": self.mac.hex(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Token":
        return cls(
            device_id=str(data["device_id"]),
            token_id=str(data["token_id"]),
            nonce=base64.b64decode(data["nonce"]),
            ciphertext=base64.b64decode(data["ciphertext"]),
            mac=bytes.fromhex(data["mac"]),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, raw: str) -> "Token":
        return cls.from_dict(json.loads(raw))


class TokenGenerator:
    """Issues tokens for a device using the shared lab keys."""

    def __init__(self, keys: dict):
        self._keys = keys

    def generate(self, device_id: str, token_id: str, credit: int,
                 counter: int) -> Token:
        if credit < 0:
            raise ValueError("credit must be non-negative")
        if counter <= 0:
            raise ValueError("counter must be positive")
        plaintext = json.dumps(
            {"credit": int(credit), "counter": int(counter)}
        ).encode("utf-8")
        nonce, ciphertext = aes_gcm_encrypt(self._keys["enc"], plaintext)
        mac = token_mac(
            self._keys["mac"], device_id, token_id, nonce, ciphertext
        )
        return Token(
            device_id=device_id,
            token_id=token_id,
            nonce=nonce,
            ciphertext=ciphertext,
            mac=mac,
        )
