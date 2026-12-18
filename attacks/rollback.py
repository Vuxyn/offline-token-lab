"""State rollback attack: restore the local state to an earlier snapshot,
then replay a token that was already accepted.

Protocol per trial:
  1. Snapshot the local state file (before the token is used).
  2. Submit the token: it must be accepted.
  3. Restore the snapshot over the local state file and reload the device.
  4. Submit the same token again.

On the Basic device the replay is accepted: the registry and the counter
have reverted, so the device has no memory of the first use. On the
Protected device the trusted counter still holds the newer (counter,
chain head), so the restored state is exposed and the replay is refused.
"""

from pathlib import Path

from core.token_generator import Token
from storage.snapshot import restore_snapshot


def rollback_attack(device, token: Token, snapshot_path: str | Path) -> dict:
    """Run one rollback trial. Returns acceptance and detection flags."""
    first = device.validate(token)
    restore_snapshot(snapshot_path, device.state.path)
    device.reload()
    second = device.validate(token)
    return {
        "first_accepted": first.accepted,
        "first_reason": first.reason,
        "replay_after_rollback_accepted": second.accepted,
        "replay_after_rollback_reason": second.reason,
        "rollback_detected": bool(getattr(device, "rollback_detected", False)),
        "boot_status": getattr(device, "boot_status", "n/a"),
    }
