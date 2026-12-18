"""Local device state, stored as JSON on disk.

The state file holds everything a device needs to validate tokens:
balance, last accepted counter, the used-token registry, the SHA-256 hash
chain head, and the full transaction log (so the chain can be recomputed
and verified).

Writes are atomic: write to a temp file in the same directory, fsync,
os.replace() over the old file, then fsync the directory. A crash can
therefore never leave a half-written state file behind; it either sees
the old state or the new one.

``save_count`` counts every durable write, which the benchmark uses as
the write-overhead metric.
"""

import json
import os
from pathlib import Path

from core.crypto import chain_step, genesis_head, verify_chain


class LocalState:
    def __init__(self, path: str | Path, device_id: str):
        self.path = Path(path)
        self.device_id = device_id
        self.save_count = 0
        if self.path.exists():
            self._load()
        else:
            self._init_fresh()

    # -- lifecycle ------------------------------------------------------
    def _init_fresh(self) -> None:
        self.balance = 0
        self.last_counter = 0
        self.used_tokens: list[str] = []
        self.chain_head = genesis_head(self.device_id).hex()
        self.tx_log: list[dict] = []
        self.version = 0
        self.save()

    def _load(self) -> None:
        with open(self.path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        self.balance = int(raw["balance"])
        self.last_counter = int(raw["last_counter"])
        self.used_tokens = list(raw["used_tokens"])
        self.chain_head = str(raw["chain_head"])
        self.tx_log = list(raw["tx_log"])
        self.version = int(raw["version"])

    def reload(self) -> None:
        """Re-read the state file from disk (used after a snapshot restore)."""
        self._load()

    # -- persistence ----------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "balance": self.balance,
            "last_counter": self.last_counter,
            "used_tokens": self.used_tokens,
            "chain_head": self.chain_head,
            "tx_log": self.tx_log,
            "version": self.version,
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
        dir_fd = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        self.save_count += 1

    # -- state transitions ----------------------------------------------
    def apply_commit(self, token_id: str, credit: int, counter: int) -> str:
        """Apply one accepted token and persist. Returns the new chain head."""
        new_balance = self.balance + int(credit)
        new_head = chain_step(
            bytes.fromhex(self.chain_head), int(counter), token_id, new_balance
        ).hex()
        self.tx_log.append({
            "counter": int(counter),
            "token_id": token_id,
            "credit": int(credit),
            "balance_after": new_balance,
            "head": new_head,
        })
        self.balance = new_balance
        self.last_counter = int(counter)
        self.used_tokens.append(token_id)
        self.chain_head = new_head
        self.version += 1
        self.save()
        return new_head

    def verify_chain(self) -> bool:
        """Recompute the hash chain and compare with the stored head."""
        return verify_chain(self.device_id, self.tx_log, self.chain_head)
