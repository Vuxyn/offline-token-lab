"""Protected device: Basic device + trusted counter + hash-chain integrity.

Adds, on top of BasicDevice:
  * a TrustedCounter kept in a separate file, never rolled back with the
    local state snapshot;
  * a boot-time consistency check (and the same check before every
    validation): local (counter, chain head) must equal the trusted
    (counter, chain head), and the local hash chain must verify;
  * a commit order that makes a crash mid-commit detectable: local state
    is committed first, then the trusted counter. If the device crashes
    between the two, the next boot sees local == trusted + 1 with a valid
    chain and rolls the trusted counter forward (recovery handler);
  * rollback detection: if local counter < trusted counter, or the chain
    heads disagree, the device refuses all tokens until recovery.

Boot statuses:
  CONSISTENT          local and trusted state agree, chain verifies.
  CRASH_RECOVERED     local state is exactly one valid step ahead of the
                      trusted counter (crash after local commit); the
                      trusted counter was rolled forward.
  ROLLBACK_DETECTED   local state is older than the trusted counter.
  INCONSISTENT        any other mismatch (e.g. heads disagree at the same
                      counter): possible tampering with the state file.
"""

from pathlib import Path

from core.token_generator import Token
from core.token_validator import VerificationOutcome
from devices.basic_device import BasicDevice
from storage.trusted_counter import TrustedCounter


class CrashSimulated(Exception):
    """Raised when the simulated crash fires mid-commit (test only)."""


class ProtectedDevice(BasicDevice):
    def __init__(self, device_id: str, keys: dict, data_dir: str | Path):
        super().__init__(device_id, keys, data_dir)
        self.trusted = TrustedCounter(
            self.data_dir / f"{device_id}_trusted_counter.json", device_id
        )
        self.rollback_detected = False
        self.recovery_events: list[str] = []
        self.simulate_crash_after_commit = False
        self.boot_status = self._boot_check()

    # -- boot / recovery -------------------------------------------------
    def reload(self) -> None:
        """Re-read local state and trusted counter, then re-run the check."""
        self.state.reload()
        self.trusted.reload()
        self.boot_status = self._boot_check()

    def _boot_check(self) -> str:
        local = self.state
        trusted = self.trusted
        if (
            local.last_counter == trusted.counter
            and local.chain_head == trusted.chain_head
            and local.verify_chain()
        ):
            self.rollback_detected = False
            return "CONSISTENT"

        if (
            local.last_counter == trusted.counter + 1
            and local.verify_chain()
        ):
            # Crash happened after the local commit but before the trusted
            # counter update. The local step is valid, so roll forward.
            trusted.update(local.last_counter, local.chain_head)
            self.recovery_events.append(
                f"roll-forward: trusted counter advanced to "
                f"{local.last_counter}"
            )
            self.rollback_detected = False
            return "CRASH_RECOVERED"

        if local.last_counter < trusted.counter:
            self.rollback_detected = True
            return "ROLLBACK_DETECTED"

        self.rollback_detected = True
        return "INCONSISTENT"

    def _integrity_ok(self) -> bool:
        """Cheap per-validation integrity check against the trusted counter."""
        if self.rollback_detected:
            return False
        if (
            self.state.last_counter != self.trusted.counter
            or self.state.chain_head != self.trusted.chain_head
        ):
            self.rollback_detected = True
            return False
        return True

    # -- validation ------------------------------------------------------
    def validate(self, token: Token) -> VerificationOutcome:
        if not self._integrity_ok():
            return VerificationOutcome(
                False,
                "rollback detected: local state older than trusted counter",
            )
        result = super().validate(token)
        if not result.accepted:
            return result
        # Local state is committed. Now advance the trusted counter. The
        # window between the two writes is exactly what the crash
        # simulation (and a real crash) can hit.
        if self.simulate_crash_after_commit:
            raise CrashSimulated(
                "simulated crash after local commit, "
                "before trusted counter update"
            )
        self.trusted.update(self.state.last_counter, self.state.chain_head)
        return result

    @property
    def write_count(self) -> int:
        """Durable writes so far (local state + trusted counter)."""
        return self.state.save_count + self.trusted.save_count
