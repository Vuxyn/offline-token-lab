"""Trusted counter: a separate trust source, independent of local state.

In the research design this component models a secure element / RPMB-style
monotonic counter: it stores the latest accepted (counter, chain head) and
is NOT restored when the local state snapshot is rolled back. That is the
whole point of the Protected device: the trusted counter is the reference
that exposes a rollback of the local state.

In this lab the trusted counter is a second file in the same data
directory, kept separate from local_state.json. The limitation is stated
honestly in the README: on a single machine an attacker with full control
could roll back both files. Real protection needs a hardware monotonic
counter or secure element.
"""

import json
import os
from pathlib import Path

from core.crypto import genesis_head


class TrustedCounter:
    def __init__(self, path: str | Path, device_id: str):
        self.path = Path(path)
        self.device_id = device_id
        self.save_count = 0
        if self.path.exists():
            self._load()
        else:
            self.counter = 0
            self.chain_head = genesis_head(device_id).hex()
            self.version = 0
            self.save()

    def _load(self) -> None:
        with open(self.path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        self.counter = int(raw["counter"])
        self.chain_head = str(raw["chain_head"])
        self.version = int(raw["version"])

    def reload(self) -> None:
        self._load()

    def to_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "counter": self.counter,
            "chain_head": self.chain_head,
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

    def update(self, counter: int, chain_head: str) -> None:
        """Advance the trusted counter to a new (counter, chain head)."""
        self.counter = int(counter)
        self.chain_head = chain_head
        self.version += 1
        self.save()
