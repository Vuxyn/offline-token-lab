"""Data models for tokens, device states, hash-chain ledger, and results."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class StatusCode(str, Enum):
    """Deterministic validation outcome codes."""

    ACCEPTED = "ACCEPTED"
    INVALID_FORMAT = "INVALID_FORMAT"
    HMAC_INVALID = "HMAC_INVALID"
    DECRYPTION_FAILED = "DECRYPTION_FAILED"
    WRONG_DEVICE = "WRONG_DEVICE"
    STALE_COUNTER = "STALE_COUNTER"
    REPLAY_DETECTED = "REPLAY_DETECTED"
    ROLLBACK_DETECTED = "ROLLBACK_DETECTED"
    STATE_TAMPERED = "STATE_TAMPERED"


@dataclass(frozen=True)
class TokenPayload:
    """Confidential payload protected inside AES-256-GCM ciphertext."""

    credit: int
    counter: int
    memo: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "credit": self.credit,
            "counter": self.counter,
        }
        if self.memo:
            data["memo"] = self.memo
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TokenPayload":
        if not isinstance(data, dict):
            raise ValueError("Payload must be a JSON object")
        if "credit" not in data or "counter" not in data:
            raise ValueError("Payload missing required 'credit' or 'counter' fields")
        credit = data["credit"]
        counter = data["counter"]
        memo = data.get("memo", "")
        if not isinstance(credit, int) or isinstance(credit, bool) or credit <= 0:
            raise ValueError("Payload 'credit' must be a positive integer")
        if not isinstance(counter, int) or isinstance(counter, bool) or counter <= 0:
            raise ValueError("Payload 'counter' must be a positive integer")
        if not isinstance(memo, str):
            raise ValueError("Payload 'memo' must be a string")
        return cls(credit=credit, counter=counter, memo=memo)


@dataclass(frozen=True)
class Token:
    """Authenticated and encrypted offline token envelope."""

    device_id: str
    token_id: str
    nonce_hex: str
    ciphertext_hex: str
    hmac_hex: str
    version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "device_id": self.device_id,
            "token_id": self.token_id,
            "nonce_hex": self.nonce_hex,
            "ciphertext_hex": self.ciphertext_hex,
            "hmac_hex": self.hmac_hex,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Token":
        if not isinstance(data, dict):
            raise ValueError("Token must be a dictionary")
        required = ("device_id", "token_id", "nonce_hex", "ciphertext_hex", "hmac_hex")
        for key in required:
            if key not in data or not isinstance(data[key], str) or not data[key]:
                raise ValueError(f"Token field '{key}' is missing or invalid")
        version = data.get("version", 1)
        if not isinstance(version, int) or isinstance(version, bool) or version != 1:
            raise ValueError("Unsupported token version")
        return cls(
            device_id=data["device_id"],
            token_id=data["token_id"],
            nonce_hex=data["nonce_hex"],
            ciphertext_hex=data["ciphertext_hex"],
            hmac_hex=data["hmac_hex"],
            version=version,
        )

    @classmethod
    def from_json(cls, raw: str) -> "Token":
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("Malformed token JSON") from exc
        return cls.from_dict(parsed)


@dataclass(frozen=True)
class LedgerEntry:
    """Single committed transaction record (hash-chained on Protected devices)."""

    version: int
    counter: int
    token_id: str
    credit: int
    balance_after: int
    prev_head: str = ""
    state_head: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "version": self.version,
            "counter": self.counter,
            "token_id": self.token_id,
            "credit": self.credit,
            "balance_after": self.balance_after,
        }
        if self.prev_head or self.state_head:
            data["prev_head"] = self.prev_head
            data["state_head"] = self.state_head
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LedgerEntry":
        return cls(
            version=int(data["version"]),
            counter=int(data["counter"]),
            token_id=str(data["token_id"]),
            credit=int(data["credit"]),
            balance_after=int(data["balance_after"]),
            prev_head=str(data.get("prev_head", "")),
            state_head=str(data.get("state_head", "")),
        )


@dataclass
class LocalState:
    """Persisted device local state."""

    device_id: str
    version: int = 0
    last_counter: int = 0
    balance: int = 0
    used_tokens: list[str] = field(default_factory=list)
    state_head: str = ""
    ledger: list[LedgerEntry] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "version": self.version,
            "last_counter": self.last_counter,
            "balance": self.balance,
            "used_tokens": list(self.used_tokens),
            "state_head": self.state_head,
            "ledger": [entry.to_dict() for entry in self.ledger],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LocalState":
        return cls(
            device_id=str(data["device_id"]),
            version=int(data["version"]),
            last_counter=int(data["last_counter"]),
            balance=int(data["balance"]),
            used_tokens=[str(t) for t in data.get("used_tokens", [])],
            state_head=str(data.get("state_head", "")),
            ledger=[LedgerEntry.from_dict(e) for e in data.get("ledger", [])],
        )


@dataclass
class TrustedCounterState:
    """Separately stored monotonic counter state for the Protected device."""

    device_id: str
    version: int = 0
    last_counter: int = 0
    state_head: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "version": self.version,
            "last_counter": self.last_counter,
            "state_head": self.state_head,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TrustedCounterState":
        return cls(
            device_id=str(data["device_id"]),
            version=int(data["version"]),
            last_counter=int(data["last_counter"]),
            state_head=str(data.get("state_head", "")),
        )


@dataclass
class ValidationResult:
    """Structured result returned by token validation."""

    accepted: bool
    status: StatusCode
    message: str
    device_type: str
    token_id: str | None = None
    counter: int | None = None
    credit: int | None = None
    balance_after: int | None = None
    state_version: int | None = None
    state_head: str | None = None
    latency_ms: float = 0.0
    rollback_detected: bool = False
    hmac_verified: bool = False
    recovered_from_crash: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data
