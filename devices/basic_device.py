"""Basic device: HMAC + AES-GCM token authentication with local state.

Validation order:
  1. HMAC-SHA-256 over the token envelope (stateless).
  2. AES-256-GCM decryption of the payload (stateless).
  3. Device ID must match this device.
  4. Counter must be strictly greater than the last accepted counter.
  5. Token ID must not be in the used-token registry.

If all checks pass, the token is accepted and the state is committed
(balance, registry, counter, hash chain) in one atomic file write.

Vulnerable by design: the whole history lives in local_state.json. If
that file is restored to an earlier snapshot, the registry and counter
revert and an already-used token validates again. Nothing in this device
can notice, because there is no independent reference.
"""

from pathlib import Path

from core.token_generator import Token
from core.token_validator import (
    DecryptionFailed,
    MacMismatch,
    MalformedToken,
    VerificationOutcome,
    verify_token_payload,
)
from storage.local_state import LocalState


class BasicDevice:
    def __init__(self, device_id: str, keys: dict, data_dir: str | Path):
        self.device_id = device_id
        self.keys = keys
        self.data_dir = Path(data_dir)
        self.state = LocalState(
            self.data_dir / f"{device_id}_local_state.json", device_id
        )

    # -- state ----------------------------------------------------------
    def reload(self) -> None:
        """Re-read the local state file from disk."""
        self.state.reload()

    # -- validation -----------------------------------------------------
    def validate(self, token: Token) -> VerificationOutcome:
        try:
            payload = verify_token_payload(self.keys, token)
        except MacMismatch:
            return VerificationOutcome(False, "HMAC verification failed")
        except DecryptionFailed:
            return VerificationOutcome(False, "payload decryption failed")
        except MalformedToken:
            return VerificationOutcome(False, "malformed token payload")

        if token.device_id != self.device_id:
            return VerificationOutcome(False, "device ID mismatch")

        if payload.counter <= self.state.last_counter:
            return VerificationOutcome(
                False, "counter not increasing (replay/stale token)"
            )

        if token.token_id in self.state.used_tokens:
            return VerificationOutcome(False, "token already used")

        self.state.apply_commit(token.token_id, payload.credit, payload.counter)
        return VerificationOutcome(
            True, "accepted", credit=payload.credit, counter=payload.counter
        )

    @property
    def write_count(self) -> int:
        """Durable state writes performed so far (write-overhead metric)."""
        return self.state.save_count
