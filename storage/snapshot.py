"""Snapshots: the mechanism the rollback attack uses.

A snapshot is a byte copy of the local state file taken at some point in
time. Restoring it puts the device's local state back to that earlier
point: balance, last counter, used-token registry and hash chain head all
revert. On the Basic device nothing notices. On the Protected device the
trusted counter still holds the newer (counter, chain head), so the
restored state is exposed as a rollback.
"""

import shutil
from pathlib import Path


def take_snapshot(src: str | Path, dst: str | Path) -> Path:
    """Copy a state file to a snapshot location. Returns the snapshot path."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def restore_snapshot(snap: str | Path, dst: str | Path) -> Path:
    """Overwrite a state file with a previously taken snapshot."""
    dst = Path(dst)
    shutil.copy2(snap, dst)
    return dst
