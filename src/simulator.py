"""Attack simulator, experiment suite, and performance benchmark runner."""

from __future__ import annotations

import json
import os
import platform
import statistics
import tempfile
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cryptography
import psutil

from src.config import DEFAULT_DEVICE_ID, KeyBundle, generate_ephemeral_keys
from src.crypto import compute_token_hmac, decrypt_payload, encrypt_payload, verify_token_hmac
from src.issuer import TokenIssuer
from src.models import StatusCode, Token, TokenPayload
from src.validator import (
    BasicDeviceValidator,
    CommitCrashSimulatedError,
    ProtectedDeviceValidator,
)


def flip_hex_byte(hex_str: str, byte_index: int = 0) -> str:
    """Flip all bits of a specific byte inside a hex string to simulate tampering."""
    raw = bytearray(bytes.fromhex(hex_str))
    idx = byte_index % len(raw)
    raw[idx] ^= 0xFF
    return raw.hex()


def collect_environment_info() -> dict[str, Any]:
    """Record reproducible test environment metadata as required by RTM."""
    process = psutil.Process(os.getpid())
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "os": f"{platform.system()} {platform.release()}",
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "Unknown",
        "cpu_count_logical": os.cpu_count(),
        "python_version": platform.python_version(),
        "cryptography_version": cryptography.__version__,
        "process_rss_mb_start": round(process.memory_info().rss / (1024 * 1024), 2),
    }


def _make_pair(
    base_dir: Path,
    device_id: str,
    keys: KeyBundle,
) -> tuple[BasicDeviceValidator, ProtectedDeviceValidator]:
    basic = BasicDeviceValidator(
        device_id=device_id,
        keys=keys,
        state_dir=base_dir / "basic_state",
    )
    protected = ProtectedDeviceValidator(
        device_id=device_id,
        keys=keys,
        state_dir=base_dir / "protected_state",
        counter_dir=base_dir / "protected_counter",
    )
    return basic, protected


def run_security_scenarios(
    trials: int = 20,
    crash_trials: int = 10,
    device_id: str = DEFAULT_DEVICE_ID,
) -> dict[str, Any]:
    """Execute T01-T10 security and resilience scenarios on Basic vs Protected."""
    outcomes: dict[str, dict[str, Any]] = {}

    # T01: Valid token, first use
    basic_acc, prot_acc = 0, 0
    for i in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            basic, prot = _make_pair(Path(tmp), device_id, keys)
            tok = issuer.issue_token(device_id, credit=100)
            if basic.validate(tok).accepted:
                basic_acc += 1
            if prot.validate(tok).accepted:
                prot_acc += 1
    outcomes["T01_valid_first_use"] = {
        "name": "Valid token, first use",
        "trials": trials,
        "basic_accepted": basic_acc,
        "protected_accepted": prot_acc,
        "expected": "Both accept all",
        "passed": basic_acc == trials and prot_acc == trials,
    }

    # T02: Direct token replay (no rollback)
    basic_acc, prot_acc = 0, 0
    for _ in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            basic, prot = _make_pair(Path(tmp), device_id, keys)
            tok = issuer.issue_token(device_id, credit=100)
            basic.validate(tok)
            prot.validate(tok)
            if basic.validate(tok).accepted:
                basic_acc += 1
            if prot.validate(tok).accepted:
                prot_acc += 1
    outcomes["T02_replay_no_rollback"] = {
        "name": "Direct token replay (without rollback)",
        "trials": trials,
        "basic_accepted": basic_acc,
        "protected_accepted": prot_acc,
        "expected": "Both reject all",
        "passed": basic_acc == 0 and prot_acc == 0,
    }

    # T03: Token tampering (ciphertext, HMAC, nonce, GCM tag)
    basic_acc, prot_acc = 0, 0
    for i in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            basic, prot = _make_pair(Path(tmp), device_id, keys)
            tok = issuer.issue_token(device_id, credit=100)
            mode = i % 4
            if mode == 0:
                tampered = Token(
                    device_id=tok.device_id,
                    token_id=tok.token_id,
                    nonce_hex=tok.nonce_hex,
                    ciphertext_hex=flip_hex_byte(tok.ciphertext_hex, 0),
                    hmac_hex=tok.hmac_hex,
                )
            elif mode == 1:
                tampered = Token(
                    device_id=tok.device_id,
                    token_id=tok.token_id,
                    nonce_hex=tok.nonce_hex,
                    ciphertext_hex=tok.ciphertext_hex,
                    hmac_hex=flip_hex_byte(tok.hmac_hex, 0),
                )
            elif mode == 2:
                tampered = Token(
                    device_id=tok.device_id,
                    token_id=tok.token_id,
                    nonce_hex=flip_hex_byte(tok.nonce_hex, 0),
                    ciphertext_hex=tok.ciphertext_hex,
                    hmac_hex=tok.hmac_hex,
                )
            else:
                # Re-MAC a tampered ciphertext? No, tamper last byte (GCM tag) + keep HMAC
                tampered = Token(
                    device_id=tok.device_id,
                    token_id=tok.token_id,
                    nonce_hex=tok.nonce_hex,
                    ciphertext_hex=flip_hex_byte(tok.ciphertext_hex, -1),
                    hmac_hex=tok.hmac_hex,
                )
            if basic.validate(tampered).accepted:
                basic_acc += 1
            if prot.validate(tampered).accepted:
                prot_acc += 1
    outcomes["T03_tampered_token"] = {
        "name": "Tampered token (ciphertext, HMAC, nonce, tag)",
        "trials": trials,
        "basic_accepted": basic_acc,
        "protected_accepted": prot_acc,
        "expected": "Both reject all (HMAC/GCM failure)",
        "passed": basic_acc == 0 and prot_acc == 0,
    }

    # T04: Wrong-device token
    basic_acc, prot_acc = 0, 0
    for _ in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            basic, prot = _make_pair(Path(tmp), device_id, keys)
            tok_other = issuer.issue_token("METER-OTHER-999", credit=100)
            if basic.validate(tok_other).accepted:
                basic_acc += 1
            if prot.validate(tok_other).accepted:
                prot_acc += 1
    outcomes["T04_wrong_device"] = {
        "name": "Wrong-device token",
        "trials": trials,
        "basic_accepted": basic_acc,
        "protected_accepted": prot_acc,
        "expected": "Both reject all (WRONG_DEVICE)",
        "passed": basic_acc == 0 and prot_acc == 0,
    }

    # T05: Wrong cryptographic key (half wrong HMAC key, half wrong AES key with valid HMAC)
    basic_acc, prot_acc = 0, 0
    for i in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            keys = generate_ephemeral_keys()
            wrong_keys = generate_ephemeral_keys()
            basic, prot = _make_pair(Path(tmp), device_id, keys)
            if i % 2 == 0:
                wrong_issuer = TokenIssuer(wrong_keys)
                tok = wrong_issuer.issue_token(device_id, credit=100)
            else:
                # Valid HMAC key, wrong AES key -> tests AES-256-GCM decryption rejection specifically
                mixed_keys = KeyBundle(hmac_key=keys.hmac_key, aes_key=wrong_keys.aes_key)
                mixed_issuer = TokenIssuer(mixed_keys)
                tok = mixed_issuer.issue_token(device_id, credit=100)
            if basic.validate(tok).accepted:
                basic_acc += 1
            if prot.validate(tok).accepted:
                prot_acc += 1
    outcomes["T05_wrong_key"] = {
        "name": "Wrong key (invalid HMAC key or AES key)",
        "trials": trials,
        "basic_accepted": basic_acc,
        "protected_accepted": prot_acc,
        "expected": "Both reject all (HMAC_INVALID / DECRYPTION_FAILED)",
        "passed": basic_acc == 0 and prot_acc == 0,
    }

    # T06 & T07: Replay after state rollback & Rollback detection
    basic_replay_acc, prot_replay_acc = 0, 0
    basic_rb_det, prot_rb_det = 0, 0
    for _ in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            basic, prot = _make_pair(root, device_id, keys)

            # Take snapshot of local state before redeeming token
            snap_basic = root / "snap_basic.json"
            snap_prot = root / "snap_prot.json"
            basic.take_local_snapshot(snap_basic)
            prot.take_local_snapshot(snap_prot)

            # First valid redemption
            tok = issuer.issue_token(device_id, credit=125)
            assert basic.validate(tok).accepted
            assert prot.validate(tok).accepted

            # Attacker rolls back local storage to pre-redemption snapshot
            basic.restore_local_snapshot(snap_basic)
            prot.restore_local_snapshot(snap_prot)

            # Attacker replays the exact same token
            res_basic = basic.validate(tok)
            res_prot = prot.validate(tok)

            if res_basic.accepted:
                basic_replay_acc += 1
            if res_basic.rollback_detected:
                basic_rb_det += 1

            if res_prot.accepted:
                prot_replay_acc += 1
            if res_prot.rollback_detected:
                prot_rb_det += 1

    outcomes["T06_replay_after_rollback"] = {
        "name": "Replay after local state rollback",
        "trials": trials,
        "basic_accepted": basic_replay_acc,
        "protected_accepted": prot_replay_acc,
        "basic_rar_pct": round((basic_replay_acc / trials) * 100.0, 2),
        "protected_rar_pct": round((prot_replay_acc / trials) * 100.0, 2),
        "expected": "Basic accepts (vulnerable); Protected rejects all",
        "passed": basic_replay_acc == trials and prot_replay_acc == 0,
    }
    outcomes["T07_rollback_detection"] = {
        "name": "Rollback detection rate (RDR)",
        "trials": trials,
        "basic_detected": basic_rb_det,
        "protected_detected": prot_rb_det,
        "basic_rdr_pct": round((basic_rb_det / trials) * 100.0, 2),
        "protected_rdr_pct": round((prot_rb_det / trials) * 100.0, 2),
        "expected": "Basic 0%; Protected 100%",
        "passed": basic_rb_det == 0 and prot_rb_det == trials,
    }

    # T08: Direct local state tampering (modifying balance/used_tokens in local_state.json)
    basic_tamper_det, prot_tamper_det = 0, 0
    for _ in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            basic, prot = _make_pair(root, device_id, keys)

            tok1 = issuer.issue_token(device_id, credit=100)
            assert basic.validate(tok1).accepted
            assert prot.validate(tok1).accepted

            # Attacker edits local_state.json directly (inflates balance + clears used_tokens)
            for store in (basic.local_store, prot.local_store):
                raw = json.loads(store.state_path.read_text(encoding="utf-8"))
                raw["balance"] = 99999
                raw["ledger"][0]["balance_after"] = 99999
                store.state_path.write_text(json.dumps(raw), encoding="utf-8")

            tok2 = issuer.issue_token(device_id, credit=50)
            res_b = basic.validate(tok2)
            res_p = prot.validate(tok2)
            if res_b.status == StatusCode.STATE_TAMPERED:
                basic_tamper_det += 1
            if res_p.status == StatusCode.STATE_TAMPERED:
                prot_tamper_det += 1
    outcomes["T08_local_state_tampering"] = {
        "name": "Direct local state tampering (hash chain check)",
        "trials": trials,
        "basic_detected": basic_tamper_det,
        "protected_detected": prot_tamper_det,
        "expected": "Basic 0% detected; Protected 100% detected (STATE_TAMPERED)",
        "passed": basic_tamper_det == 0 and prot_tamper_det == trials,
    }

    # T09: Clean restart, then new token
    basic_ok, prot_ok = 0, 0
    for _ in range(trials):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            basic, prot = _make_pair(root, device_id, keys)

            tok1 = issuer.issue_token(device_id, credit=100)
            assert basic.validate(tok1).accepted
            assert prot.validate(tok1).accepted

            # Simulate clean restart by re-instantiating validators from disk
            basic_restarted, prot_restarted = _make_pair(root, device_id, keys)
            tok2 = issuer.issue_token(device_id, credit=50)
            r_b = basic_restarted.validate(tok2)
            r_p = prot_restarted.validate(tok2)
            if r_b.accepted and r_b.balance_after == 150:
                basic_ok += 1
            if r_p.accepted and r_p.balance_after == 150:
                prot_ok += 1
    outcomes["T09_clean_restart"] = {
        "name": "Clean restart followed by new valid token",
        "trials": trials,
        "basic_ok": basic_ok,
        "protected_ok": prot_ok,
        "expected": "Both recover cleanly and accept new token",
        "passed": basic_ok == trials and prot_ok == trials,
    }

    # T10: Mid-commit crash recovery (Protected system)
    crash_ok = 0
    for _ in range(crash_trials):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            keys = generate_ephemeral_keys()
            issuer = TokenIssuer(keys)
            _, prot = _make_pair(root, device_id, keys)

            tok1 = issuer.issue_token(device_id, credit=100)
            crashed = False
            try:
                prot.validate(tok1, inject_mid_commit_crash=True)
            except CommitCrashSimulatedError:
                crashed = True

            # Restart after power loss
            _, prot_after = _make_pair(root, device_id, keys)
            # Replaying the interrupted token must be rejected (roll-forward recovers first!)
            res_replay = prot_after.validate(tok1)
            # A subsequent fresh token must succeed
            tok2 = issuer.issue_token(device_id, credit=50)
            res_next = prot_after.validate(tok2)

            if (
                crashed
                and res_replay.recovered_from_crash
                and not res_replay.accepted
                and res_replay.status == StatusCode.REPLAY_DETECTED
                and res_next.accepted
                and res_next.balance_after == 150
            ):
                crash_ok += 1
    outcomes["T10_mid_commit_crash_recovery"] = {
        "name": "Mid-commit crash roll-forward recovery (Protected)",
        "trials": crash_trials,
        "protected_ok": crash_ok,
        "expected": "Protected recovers via roll-forward, rejects replay, accepts next token",
        "passed": crash_ok == crash_trials,
    }

    return outcomes


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    low = int(idx)
    high = min(low + 1, len(sorted_vals) - 1)
    frac = idx - low
    return sorted_vals[low] * (1.0 - frac) + sorted_vals[high] * frac


def _benchmark_device(
    device_type: str,
    num_tokens: int,
    memo_size_bytes: int = 0,
    device_id: str = DEFAULT_DEVICE_ID,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        keys = generate_ephemeral_keys()
        issuer = TokenIssuer(keys)
        memo = "M" * memo_size_bytes
        tokens = [issuer.issue_token(device_id, credit=10, memo=memo) for _ in range(num_tokens)]

        if device_type == "basic":
            validator: BasicDeviceValidator | ProtectedDeviceValidator = BasicDeviceValidator(
                device_id=device_id,
                keys=keys,
                state_dir=root / "state",
            )
        else:
            validator = ProtectedDeviceValidator(
                device_id=device_id,
                keys=keys,
                state_dir=root / "state",
                counter_dir=root / "counter",
            )

        latencies: list[float] = []
        rejected = 0

        tracemalloc.start()
        wall_start = time.perf_counter()
        for tok in tokens:
            res = validator.validate(tok)
            latencies.append(res.latency_ms)
            if not res.accepted:
                rejected += 1
        wall_elapsed_s = time.perf_counter() - wall_start
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        sorted_lat = sorted(latencies)
        total_storage = validator.total_storage_bytes()
        durable_writes = validator.total_durable_writes()

        return {
            "device_type": device_type,
            "num_tokens": num_tokens,
            "memo_size_bytes": memo_size_bytes,
            "mean_latency_ms": round(statistics.mean(latencies), 4),
            "median_latency_ms": round(statistics.median(latencies), 4),
            "p95_latency_ms": round(_percentile(sorted_lat, 95.0), 4),
            "min_latency_ms": round(min(latencies), 4),
            "max_latency_ms": round(max(latencies), 4),
            "throughput_tx_per_s": round(num_tokens / wall_elapsed_s, 2) if wall_elapsed_s > 0 else 0.0,
            "false_positive_count": rejected,
            "false_positive_rate_pct": round((rejected / num_tokens) * 100.0, 2),
            "tracemalloc_peak_mb": round(peak_bytes / (1024 * 1024), 4),
            "storage_total_bytes": total_storage,
            "storage_per_tx_bytes": round(total_storage / num_tokens, 2),
            "durable_writes_total": durable_writes,
            "durable_writes_per_tx": round(durable_writes / num_tokens, 2),
        }


def run_crypto_microbenchmark(
    payload_sizes: list[int] | None = None,
    repetitions: int = 500,
) -> list[dict[str, Any]]:
    """Measure pure in-memory cryptographic cost (without disk fsync) across payload sizes."""
    sizes = payload_sizes or [0, 256, 1024, 4096]
    keys = generate_ephemeral_keys()
    rows: list[dict[str, Any]] = []

    for memo_size in sizes:
        payload = TokenPayload(credit=100, counter=1, memo="A" * memo_size)
        enc_times: list[float] = []
        ver_times: list[float] = []
        token_size = 0

        for idx in range(repetitions):
            tid = f"TOK-{idx:06d}"
            t0 = time.perf_counter_ns()
            nonce, ct = encrypt_payload(keys.aes_key, DEFAULT_DEVICE_ID, tid, payload)
            mac = compute_token_hmac(keys.hmac_key, DEFAULT_DEVICE_ID, tid, nonce, ct)
            t1 = time.perf_counter_ns()

            ok = verify_token_hmac(keys.hmac_key, DEFAULT_DEVICE_ID, tid, nonce, ct, mac)
            assert ok
            _ = decrypt_payload(keys.aes_key, DEFAULT_DEVICE_ID, tid, nonce, ct)
            t2 = time.perf_counter_ns()

            enc_times.append((t1 - t0) / 1_000_000.0)
            ver_times.append((t2 - t1) / 1_000_000.0)
            token_size = len(ct) + len(nonce) + len(mac)

        rows.append({
            "memo_size_bytes": memo_size,
            "crypto_envelope_bytes": token_size,
            "repetitions": repetitions,
            "issue_mean_ms": round(statistics.mean(enc_times), 4),
            "verify_decrypt_mean_ms": round(statistics.mean(ver_times), 4),
            "verify_throughput_ops_s": round(1000.0 / statistics.mean(ver_times), 1),
        })
    return rows


def run_payload_scaling_benchmark(
    payload_sizes: list[int] | None = None,
    repetitions: int = 50,
) -> list[dict[str, Any]]:
    """End-to-end validation benchmark across varying payload sizes (RTM requirement)."""
    sizes = payload_sizes or [0, 256, 1024, 4096]
    rows: list[dict[str, Any]] = []
    for size in sizes:
        b = _benchmark_device("basic", num_tokens=repetitions, memo_size_bytes=size)
        p = _benchmark_device("protected", num_tokens=repetitions, memo_size_bytes=size)
        rows.append({
            "memo_size_bytes": size,
            "repetitions": repetitions,
            "basic_mean_ms": b["mean_latency_ms"],
            "protected_mean_ms": p["mean_latency_ms"],
            "latency_overhead_ms": round(p["mean_latency_ms"] - b["mean_latency_ms"], 4),
            "basic_throughput_tx_s": b["throughput_tx_per_s"],
            "protected_throughput_tx_s": p["throughput_tx_per_s"],
        })
    return rows


def run_live_rollback_demo(device_id: str = DEFAULT_DEVICE_ID) -> dict[str, Any]:
    """Run a concise, reproducible side-by-side rollback demonstration."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        keys = generate_ephemeral_keys()
        issuer = TokenIssuer(keys)
        basic, prot = _make_pair(root, device_id, keys)

        steps: list[dict[str, Any]] = []

        # Step 1: Redeem initial Token #1 (+100 credit)
        t1 = issuer.issue_token(device_id, credit=100)
        b1 = basic.validate(t1)
        p1 = prot.validate(t1)
        steps.append({
            "step": "1. Redeem Token #1 (+100 credit)",
            "token_id": t1.token_id,
            "basic": b1.to_dict(),
            "protected": p1.to_dict(),
        })

        # Step 2: Attacker captures snapshot of local storage
        snap_b = root / "snap_basic.json"
        snap_p = root / "snap_prot.json"
        basic.take_local_snapshot(snap_b)
        prot.take_local_snapshot(snap_p)
        steps.append({
            "step": "2. Attacker snapshots local storage (balance=100, version=1)",
            "basic_snapshot_version": basic.get_state().version,
            "protected_snapshot_version": prot.get_state().version,
        })

        # Step 3: Redeem Token #2 (+125 credit)
        t2 = issuer.issue_token(device_id, credit=125)
        b2 = basic.validate(t2)
        p2 = prot.validate(t2)
        steps.append({
            "step": "3. Redeem Token #2 (+125 credit) -> balance becomes 225",
            "token_id": t2.token_id,
            "basic": b2.to_dict(),
            "protected": p2.to_dict(),
        })

        # Step 4: Attacker restores snapshot (rolling back local storage to version=1)
        basic.restore_local_snapshot(snap_b)
        prot.restore_local_snapshot(snap_p)
        steps.append({
            "step": "4. Attacker restores local storage snapshot (state rolled back to v1)",
            "basic_state_after_restore": basic.get_state().version,
            "protected_local_version": prot.get_state().version,
            "protected_trusted_counter_version": prot.get_trusted_counter().version,
        })

        # Step 5: Attacker replays Token #2 (+125 credit)
        b3 = basic.validate(t2)
        p3 = prot.validate(t2)
        steps.append({
            "step": "5. Attacker replays Token #2 (+125 credit) after rollback",
            "token_id": t2.token_id,
            "basic": b3.to_dict(),
            "protected": p3.to_dict(),
        })

        return {
            "device_id": device_id,
            "summary": {
                "basic_replayed_accepted": b3.accepted,
                "basic_total_credit_dispensed": 100 + 125 + (125 if b3.accepted else 0),
                "protected_replayed_accepted": p3.accepted,
                "protected_status": p3.status.value,
                "protected_total_credit_dispensed": 100 + 125 + (125 if p3.accepted else 0),
            },
            "steps": steps,
        }


def run_full_experiment_suite(
    scenario_trials: int = 20,
    crash_trials: int = 10,
    perf_tokens: int = 100,
    scaling_reps: int = 50,
    microbench_reps: int = 500,
) -> dict[str, Any]:
    """Run all security scenarios, performance benchmarks, and live demo."""
    env = collect_environment_info()
    scenarios = run_security_scenarios(trials=scenario_trials, crash_trials=crash_trials)
    basic_perf = _benchmark_device("basic", num_tokens=perf_tokens, memo_size_bytes=0)
    prot_perf = _benchmark_device("protected", num_tokens=perf_tokens, memo_size_bytes=0)
    scaling = run_payload_scaling_benchmark(
        payload_sizes=[0, 256, 1024, 4096],
        repetitions=scaling_reps,
    )
    microbench = run_crypto_microbenchmark(
        payload_sizes=[0, 256, 1024, 4096],
        repetitions=microbench_reps,
    )
    live_demo = run_live_rollback_demo()

    process = psutil.Process(os.getpid())
    env["process_rss_mb_end"] = round(process.memory_info().rss / (1024 * 1024), 2)

    return {
        "environment": env,
        "security_scenarios": scenarios,
        "performance_100tx": {
            "basic": basic_perf,
            "protected": prot_perf,
            "overhead": {
                "mean_latency_ms": round(
                    prot_perf["mean_latency_ms"] - basic_perf["mean_latency_ms"], 4
                ),
                "storage_per_tx_bytes": round(
                    prot_perf["storage_per_tx_bytes"] - basic_perf["storage_per_tx_bytes"], 2
                ),
                "storage_total_bytes": prot_perf["storage_total_bytes"] - basic_perf["storage_total_bytes"],
                "durable_writes_per_tx": round(
                    prot_perf["durable_writes_per_tx"] - basic_perf["durable_writes_per_tx"], 2
                ),
            },
        },
        "payload_scaling": scaling,
        "crypto_microbenchmark": microbench,
        "live_demo": live_demo,
    }
