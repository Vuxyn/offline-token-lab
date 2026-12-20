"""Offline token validators: Basic (local state only) vs Protected (counter + hash chain)."""

from __future__ import annotations

import hmac
import time
from pathlib import Path
from typing import Union

from src.config import KeyBundle
from src.crypto import (
    CryptoDecryptionError,
    compute_next_head,
    decrypt_payload,
    verify_hash_chain,
    verify_token_hmac,
)
from src.models import (
    LedgerEntry,
    LocalState,
    StatusCode,
    Token,
    TokenPayload,
    TrustedCounterState,
    ValidationResult,
)
from src.storage import DurableLocalStore, TrustedCounterStore


class CommitCrashSimulatedError(RuntimeError):
    """Raised deliberately between local-state commit and trusted-counter commit."""


class BaseTokenValidator:
    """Shared offline token validation logic for Basic and Protected systems."""

    device_type: str = "base"

    def __init__(
        self,
        device_id: str,
        keys: KeyBundle,
        state_dir: Path,
        enable_hash_chain: bool = False,
    ) -> None:
        self.device_id = device_id
        self._keys = keys
        self.local_store = DurableLocalStore(
            state_dir,
            device_id,
            enable_hash_chain=enable_hash_chain,
        )

    def _parse_and_verify_crypto(
        self,
        raw_token: Union[Token, dict, str],
        start_ns: int,
    ) -> tuple[Token | None, TokenPayload | None, ValidationResult | None]:
        # Step 1: Parse token envelope and hex fields
        try:
            if isinstance(raw_token, Token):
                token = raw_token
            elif isinstance(raw_token, str):
                token = Token.from_json(raw_token)
            elif isinstance(raw_token, dict):
                token = Token.from_dict(raw_token)
            else:
                raise ValueError("Unsupported token type")

            nonce = bytes.fromhex(token.nonce_hex)
            ciphertext = bytes.fromhex(token.ciphertext_hex)
            provided_mac = bytes.fromhex(token.hmac_hex)
        except Exception as exc:
            return None, None, ValidationResult(
                accepted=False,
                status=StatusCode.INVALID_FORMAT,
                message=f"Token format error: {exc}",
                device_type=self.device_type,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
            )

        # Step 2: Recompute and compare HMAC-SHA-256 in constant time (Encrypt-then-MAC)
        if not verify_token_hmac(
            hmac_key=self._keys.hmac_key,
            device_id=token.device_id,
            token_id=token.token_id,
            nonce=nonce,
            ciphertext=ciphertext,
            provided_mac=provided_mac,
        ):
            return token, None, ValidationResult(
                accepted=False,
                status=StatusCode.HMAC_INVALID,
                message="HMAC-SHA-256 verification failed (tampered token or wrong HMAC key)",
                device_type=self.device_type,
                token_id=token.token_id,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                hmac_verified=False,
            )

        # Step 3: Decrypt AES-256-GCM payload and verify GCM tag + AAD
        try:
            payload = decrypt_payload(
                aes_key=self._keys.aes_key,
                device_id=token.device_id,
                token_id=token.token_id,
                nonce=nonce,
                ciphertext=ciphertext,
            )
        except CryptoDecryptionError as exc:
            return token, None, ValidationResult(
                accepted=False,
                status=StatusCode.DECRYPTION_FAILED,
                message=str(exc),
                device_type=self.device_type,
                token_id=token.token_id,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                hmac_verified=True,
            )

        # Step 4: Verify target device identifier
        if token.device_id != self.device_id:
            return token, payload, ValidationResult(
                accepted=False,
                status=StatusCode.WRONG_DEVICE,
                message=(
                    f"Token bound to device '{token.device_id}', "
                    f"cannot be redeemed on '{self.device_id}'"
                ),
                device_type=self.device_type,
                token_id=token.token_id,
                counter=payload.counter,
                credit=payload.credit,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                hmac_verified=True,
            )

        return token, payload, None

    def get_state(self) -> LocalState:
        return self.local_store.load()

    def total_storage_bytes(self) -> int:
        return self.local_store.storage_bytes()

    def total_durable_writes(self) -> int:
        return self.local_store.durable_writes

    def take_local_snapshot(self, snapshot_path: Path) -> Path:
        return self.local_store.take_snapshot(snapshot_path)

    def restore_local_snapshot(self, snapshot_path: Path) -> None:
        self.local_store.restore_snapshot(snapshot_path)


class BasicDeviceValidator(BaseTokenValidator):
    """Basic offline validator: HMAC + AES-GCM + local anti-replay state only.

    Vulnerable to local state rollback attacks because anti-replay state resides
    entirely in mutable local storage without external monotonic binding.
    """

    device_type: str = "basic"

    def validate(self, raw_token: Union[Token, dict, str]) -> ValidationResult:
        start_ns = time.perf_counter_ns()
        token, payload, error_result = self._parse_and_verify_crypto(raw_token, start_ns)
        if error_result is not None or token is None or payload is None:
            return error_result  # type: ignore[return-value]

        state = self.local_store.load()

        # Step 5: Check used-token registry and monotonic counter
        if token.token_id in state.used_tokens:
            return ValidationResult(
                accepted=False,
                status=StatusCode.REPLAY_DETECTED,
                message=f"Token '{token.token_id}' already present in used-token registry",
                device_type=self.device_type,
                token_id=token.token_id,
                counter=payload.counter,
                credit=payload.credit,
                balance_after=state.balance,
                state_version=state.version,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                hmac_verified=True,
            )

        if payload.counter <= state.last_counter:
            return ValidationResult(
                accepted=False,
                status=StatusCode.STALE_COUNTER,
                message=(
                    f"Token counter {payload.counter} is not strictly greater than "
                    f"last accepted counter {state.last_counter}"
                ),
                device_type=self.device_type,
                token_id=token.token_id,
                counter=payload.counter,
                credit=payload.credit,
                balance_after=state.balance,
                state_version=state.version,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                hmac_verified=True,
            )

        # Step 6: Commit locally without hash chain or external counter (1 durable write)
        new_version = state.version + 1
        new_balance = state.balance + payload.credit
        entry = LedgerEntry(
            version=new_version,
            counter=payload.counter,
            token_id=token.token_id,
            credit=payload.credit,
            balance_after=new_balance,
        )
        state.version = new_version
        state.last_counter = payload.counter
        state.balance = new_balance
        state.used_tokens.append(token.token_id)
        state.ledger.append(entry)
        self.local_store.save(state)

        return ValidationResult(
            accepted=True,
            status=StatusCode.ACCEPTED,
            message=f"Token accepted on Basic device (+{payload.credit} credit)",
            device_type=self.device_type,
            token_id=token.token_id,
            counter=payload.counter,
            credit=payload.credit,
            balance_after=state.balance,
            state_version=state.version,
            state_head=None,
            latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
            hmac_verified=True,
        )


class ProtectedDeviceValidator(BaseTokenValidator):
    """Protected offline validator adding a trusted counter and SHA-256 hash chain."""

    device_type: str = "protected"

    def __init__(
        self,
        device_id: str,
        keys: KeyBundle,
        state_dir: Path,
        counter_dir: Path,
    ) -> None:
        super().__init__(
            device_id=device_id,
            keys=keys,
            state_dir=state_dir,
            enable_hash_chain=True,
        )
        self.counter_store = TrustedCounterStore(counter_dir, device_id)

    def get_trusted_counter(self) -> TrustedCounterState:
        return self.counter_store.load()

    def total_storage_bytes(self) -> int:
        return self.local_store.storage_bytes() + self.counter_store.storage_bytes()

    def total_durable_writes(self) -> int:
        return self.local_store.durable_writes + self.counter_store.durable_writes

    def inspect_state_integrity(
        self,
        allow_roll_forward: bool = True,
    ) -> tuple[StatusCode, str, bool]:
        """Verify SHA-256 hash chain and trusted counter synchronization.

        Returns (status, detail_message, recovered_from_crash).
        """
        state = self.local_store.load()
        tc = self.counter_store.load()

        # Verify hash chain from genesis first to detect local tampering
        chain_ok, chain_msg = verify_hash_chain(
            device_id=self.device_id,
            ledger=state.ledger,
            expected_head=state.state_head,
        )
        if not chain_ok or state.version != len(state.ledger):
            return (
                StatusCode.STATE_TAMPERED,
                f"Local state integrity check failed: {chain_msg}",
                False,
            )

        # Normal synchronized state
        if (
            state.version == tc.version
            and state.last_counter == tc.last_counter
            and hmac.compare_digest(state.state_head, tc.state_head)
        ):
            return StatusCode.ACCEPTED, "State and trusted counter synchronized", False

        # Roll-forward crash recovery: local state advanced by exactly 1 valid
        # chained commit whose predecessor head matches the trusted counter head.
        if (
            allow_roll_forward
            and state.version == tc.version + 1
            and len(state.ledger) >= 1
            and hmac.compare_digest(state.ledger[-1].prev_head, tc.state_head)
            and state.last_counter > tc.last_counter
        ):
            recovered_tc = TrustedCounterState(
                device_id=self.device_id,
                version=state.version,
                last_counter=state.last_counter,
                state_head=state.state_head,
            )
            self.counter_store.save(recovered_tc)
            return (
                StatusCode.ACCEPTED,
                f"Roll-forward crash recovery completed (advanced trusted counter to v{state.version})",
                True,
            )

        # Rollback detected: local state version lags behind trusted counter or diverged
        if state.version < tc.version:
            return (
                StatusCode.ROLLBACK_DETECTED,
                (
                    f"State rollback detected: local state version is v{state.version} "
                    f"(counter={state.last_counter}) while trusted counter is v{tc.version} "
                    f"(counter={tc.last_counter})"
                ),
                False,
            )

        return (
            StatusCode.ROLLBACK_DETECTED,
            (
                f"State head divergence detected between local state (v{state.version}) "
                f"and trusted counter (v{tc.version})"
            ),
            False,
        )

    def validate(
        self,
        raw_token: Union[Token, dict, str],
        inject_mid_commit_crash: bool = False,
    ) -> ValidationResult:
        start_ns = time.perf_counter_ns()
        token, payload, error_result = self._parse_and_verify_crypto(raw_token, start_ns)
        if error_result is not None or token is None or payload is None:
            return error_result  # type: ignore[return-value]

        # Verify state integrity and trusted counter BEFORE accepting on potentially stale state (Goal G3)
        integrity_status, integrity_msg, recovered = self.inspect_state_integrity(
            allow_roll_forward=True
        )
        state = self.local_store.load()
        if integrity_status != StatusCode.ACCEPTED:
            return ValidationResult(
                accepted=False,
                status=integrity_status,
                message=integrity_msg,
                device_type=self.device_type,
                token_id=token.token_id,
                counter=payload.counter,
                credit=payload.credit,
                balance_after=state.balance,
                state_version=state.version,
                state_head=state.state_head,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                rollback_detected=(integrity_status == StatusCode.ROLLBACK_DETECTED),
                hmac_verified=True,
                recovered_from_crash=recovered,
            )

        # Check used-token registry and monotonic counter
        if token.token_id in state.used_tokens:
            return ValidationResult(
                accepted=False,
                status=StatusCode.REPLAY_DETECTED,
                message=f"Token '{token.token_id}' already present in used-token registry",
                device_type=self.device_type,
                token_id=token.token_id,
                counter=payload.counter,
                credit=payload.credit,
                balance_after=state.balance,
                state_version=state.version,
                state_head=state.state_head,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                hmac_verified=True,
                recovered_from_crash=recovered,
            )

        if payload.counter <= state.last_counter:
            return ValidationResult(
                accepted=False,
                status=StatusCode.STALE_COUNTER,
                message=(
                    f"Token counter {payload.counter} is not strictly greater than "
                    f"last accepted counter {state.last_counter}"
                ),
                device_type=self.device_type,
                token_id=token.token_id,
                counter=payload.counter,
                credit=payload.credit,
                balance_after=state.balance,
                state_version=state.version,
                state_head=state.state_head,
                latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
                hmac_verified=True,
                recovered_from_crash=recovered,
            )

        # Commit step 1: write local state atomically
        new_version = state.version + 1
        new_balance = state.balance + payload.credit
        new_head = compute_next_head(
            prev_head=state.state_head,
            counter=payload.counter,
            token_id=token.token_id,
            balance_after=new_balance,
        )
        entry = LedgerEntry(
            version=new_version,
            counter=payload.counter,
            token_id=token.token_id,
            credit=payload.credit,
            balance_after=new_balance,
            prev_head=state.state_head,
            state_head=new_head,
        )
        state.version = new_version
        state.last_counter = payload.counter
        state.balance = new_balance
        state.used_tokens.append(token.token_id)
        state.state_head = new_head
        state.ledger.append(entry)
        self.local_store.save(state)

        if inject_mid_commit_crash:
            raise CommitCrashSimulatedError(
                "Simulated power loss after local state commit and before trusted counter update"
            )

        # Commit step 2: write trusted counter atomically (2 durable writes total)
        new_tc = TrustedCounterState(
            device_id=self.device_id,
            version=new_version,
            last_counter=payload.counter,
            state_head=new_head,
        )
        self.counter_store.save(new_tc)

        return ValidationResult(
            accepted=True,
            status=StatusCode.ACCEPTED,
            message=f"Token accepted on Protected device (+{payload.credit} credit)",
            device_type=self.device_type,
            token_id=token.token_id,
            counter=payload.counter,
            credit=payload.credit,
            balance_after=state.balance,
            state_version=state.version,
            state_head=state.state_head,
            latency_ms=(time.perf_counter_ns() - start_ns) / 1_000_000.0,
            hmac_verified=True,
            recovered_from_crash=recovered,
        )
