"""Durable atomic persistence for local state and simulated trusted counter."""

from __future__ import annotations

import json
import os
import secrets
import shutil
from pathlib import Path
from typing import Any

from src.crypto import compute_genesis_head
from src.models import LocalState, TrustedCounterState


def atomic_write_json(path: Path, payload: dict[str, Any]) -> int:
    """Persist JSON atomically via write-tmp, flush, fsync, and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    tmp_path = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp_path, "wb") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return len(serialized)


def read_json(path: Path) -> dict[str, Any]:
    """Read JSON object from disk."""
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


class DurableLocalStore:
    """Local state storage (vulnerable to snapshot restoration by an attacker)."""

    def __init__(
        self,
        state_dir: Path,
        device_id: str,
        enable_hash_chain: bool = False,
    ) -> None:
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.device_id = device_id
        self.state_path = self.state_dir / "local_state.json"
        self.durable_writes = 0

        if not self.state_path.exists():
            genesis = LocalState(
                device_id=device_id,
                version=0,
                last_counter=0,
                balance=0,
                used_tokens=[],
                state_head=compute_genesis_head(device_id) if enable_hash_chain else "",
                ledger=[],
            )
            self.save(genesis, count_write=False)

    def load(self) -> LocalState:
        return LocalState.from_dict(read_json(self.state_path))

    def save(self, state: LocalState, count_write: bool = True) -> int:
        size = atomic_write_json(self.state_path, state.to_dict())
        if count_write:
            self.durable_writes += 1
        return size

    def storage_bytes(self) -> int:
        return self.state_path.stat().st_size if self.state_path.exists() else 0

    def take_snapshot(self, snapshot_path: Path) -> Path:
        """Copy local_state.json to snapshot_path (simulating flash/disk backup)."""
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.state_path, snapshot_path)
        return snapshot_path

    def restore_snapshot(self, snapshot_path: Path) -> None:
        """Restore local_state.json from snapshot_path (simulating state rollback)."""
        if not snapshot_path.exists():
            raise FileNotFoundError(f"Snapshot not found: {snapshot_path}")
        shutil.copy2(snapshot_path, self.state_path)


class TrustedCounterStore:
    """Separately stored monotonic counter modeling a hardware secure element.

    Laboratory limitation: stored as a separate file on the same host rather than
    a physical RPMB/TEE/hardware monotonic counter.
    """

    def __init__(self, counter_dir: Path, device_id: str) -> None:
        self.counter_dir = Path(counter_dir)
        self.counter_dir.mkdir(parents=True, exist_ok=True)
        self.device_id = device_id
        self.counter_path = self.counter_dir / "trusted_counter.json"
        self.durable_writes = 0

        if not self.counter_path.exists():
            genesis = TrustedCounterState(
                device_id=device_id,
                version=0,
                last_counter=0,
                state_head=compute_genesis_head(device_id),
            )
            self.save(genesis, count_write=False)

    def load(self) -> TrustedCounterState:
        return TrustedCounterState.from_dict(read_json(self.counter_path))

    def save(self, state: TrustedCounterState, count_write: bool = True) -> int:
        size = atomic_write_json(self.counter_path, state.to_dict())
        if count_write:
            self.durable_writes += 1
        return size

    def storage_bytes(self) -> int:
        return self.counter_path.stat().st_size if self.counter_path.exists() else 0
