"""Benchmark: runs scenarios T01-T07 and measures the real metrics.

Every number in evaluation/results.md comes from an actual run of this
module. No metric is invented: rates are counted over repeated trials,
latency is timed with perf_counter_ns, memory is measured with
tracemalloc + getrusage, storage is measured with real file sizes, and
write overhead is counted from the storage layer's own write counter.

Trial counts: 20 per attack scenario, 100 validation runs for latency /
false-positive measurement, 20 clean restarts, 10 crash recoveries.
"""

import platform
import resource
import sys
import tempfile
import time
import tracemalloc
import uuid
from datetime import datetime, timezone
from pathlib import Path

import cryptography

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from attacks.replay import replay_attack  # noqa: E402
from attacks.rollback import rollback_attack  # noqa: E402
from attacks.tampering import tamper_attack  # noqa: E402
from core.crypto import generate_key  # noqa: E402
from core.token_generator import TokenGenerator  # noqa: E402
from devices.basic_device import BasicDevice  # noqa: E402
from devices.protected_device import CrashSimulated, ProtectedDevice  # noqa: E402
from evaluation.metrics import (  # noqa: E402
    file_size_bytes,
    latency_stats,
    memory_stats,
    rate,
)
from storage.snapshot import take_snapshot  # noqa: E402

DEVICE_ID = "DEV-001"
OTHER_DEVICE_ID = "DEV-002"
CREDIT = 100


def _fresh_device(kind: str, keys: dict, workdir: Path, device_id: str = DEVICE_ID):
    sub = workdir / f"{kind}_{uuid.uuid4().hex[:8]}"
    if kind == "basic":
        return BasicDevice(device_id, keys, sub)
    return ProtectedDevice(device_id, keys, sub)


def _fresh_keys() -> dict:
    return {"mac": generate_key(32), "enc": generate_key(32)}


def run_benchmark(trials: int = 20, latency_runs: int = 100,
                  out_path: str | Path | None = None) -> dict:
    """Run all scenarios and return the measured results dict."""
    if out_path is None:
        out_path = Path(__file__).resolve().parent / "results.md"
    out_path = Path(out_path)
    keys = _fresh_keys()
    gen = TokenGenerator(keys)
    started = datetime.now(timezone.utc)
    results: dict = {
        "generated_at_utc": started.isoformat(),
        "trials_per_scenario": trials,
        "latency_runs": latency_runs,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "cpu_count": __import__("os").cpu_count(),
            "cryptography": cryptography.__version__,
        },
        "devices": {},
    }

    for kind in ("basic", "protected"):
        with tempfile.TemporaryDirectory(prefix=f"bench_{kind}_") as tmp:
            workdir = Path(tmp)
            dev_results = _run_device_scenarios(kind, keys, gen, workdir, trials)
            dev_results.update(
                _run_latency_fpr(kind, keys, gen, workdir, latency_runs)
            )
            results["devices"][kind] = dev_results

    _write_results_md(results, out_path)
    return results


def _run_device_scenarios(kind, keys, gen, workdir, trials) -> dict:
    """T01-T07, each repeated `trials` times on fresh devices."""
    r: dict = {}

    # T01: valid token, first use ---------------------------------------
    accepted = 0
    for i in range(trials):
        dev = _fresh_device(kind, keys, workdir)
        tok = gen.generate(DEVICE_ID, f"T01-{i:03d}", CREDIT, 1)
        if dev.validate(tok).accepted:
            accepted += 1
    r["T01_valid_first_use"] = {"accepted": accepted, "attempts": trials}

    # T02: reuse the same token ------------------------------------------
    replay_accepted = 0
    for i in range(trials):
        dev = _fresh_device(kind, keys, workdir)
        tok = gen.generate(DEVICE_ID, f"T02-{i:03d}", CREDIT, 1)
        outcome = replay_attack(dev, tok)
        if outcome["replay_accepted"]:
            replay_accepted += 1
    r["T02_replay"] = {
        "replay_accepted": replay_accepted,
        "attempts": trials,
        "replay_acceptance_rate_pct": round(rate(replay_accepted, trials), 2),
    }

    # T03: tampered token -------------------------------------------------
    tamper_accepted = 0
    modes = ["ciphertext", "mac", "token_id"]
    for i in range(trials):
        dev = _fresh_device(kind, keys, workdir)
        tok = gen.generate(DEVICE_ID, f"T03-{i:03d}", CREDIT, 1)
        outcome = tamper_attack(dev, tok, mode=modes[i % len(modes)])
        if outcome["accepted"]:
            tamper_accepted += 1
    r["T03_tampered"] = {
        "tampered_accepted": tamper_accepted,
        "attempts": trials,
    }

    # T04: token issued for another device --------------------------------
    wrong_device_accepted = 0
    for i in range(trials):
        dev = _fresh_device(kind, keys, workdir)
        tok = gen.generate(OTHER_DEVICE_ID, f"T04-{i:03d}", CREDIT, 1)
        if dev.validate(tok).accepted:
            wrong_device_accepted += 1
    r["T04_wrong_device"] = {
        "wrong_device_accepted": wrong_device_accepted,
        "attempts": trials,
    }

    # T05 (basic) / T06 (protected): rollback -----------------------------
    rollback_accepted = 0
    rollback_detected = 0
    for i in range(trials):
        dev = _fresh_device(kind, keys, workdir)
        snap = workdir / f"snap_{kind}_{i}.json"
        take_snapshot(dev.state.path, snap)
        tok = gen.generate(DEVICE_ID, f"T05-{i:03d}", CREDIT, 1)
        outcome = rollback_attack(dev, tok, snap)
        if outcome["replay_after_rollback_accepted"]:
            rollback_accepted += 1
        if outcome["rollback_detected"]:
            rollback_detected += 1
    r["T05_T06_rollback"] = {
        "replay_after_rollback_accepted": rollback_accepted,
        "rollback_detected": rollback_detected,
        "attempts": trials,
        "replay_acceptance_rate_after_rollback_pct": round(
            rate(rollback_accepted, trials), 2
        ),
        "rollback_detection_rate_pct": round(rate(rollback_detected, trials), 2),
    }

    # T07: clean restart ---------------------------------------------------
    restart_ok = 0
    for i in range(trials):
        dev = _fresh_device(kind, keys, workdir)
        tok = gen.generate(DEVICE_ID, f"T07-{i:03d}", CREDIT, 1)
        first = dev.validate(tok)
        if not first.accepted:
            continue
        # Restart = a new instance over the same data directory.
        cls = ProtectedDevice if kind == "protected" else BasicDevice
        dev2 = cls(DEVICE_ID, keys, dev.data_dir)
        state_ok = (
            dev2.state.balance == CREDIT and dev2.state.last_counter == 1
        )
        tok2 = gen.generate(DEVICE_ID, f"T07b-{i:03d}", CREDIT, 2)
        second = dev2.validate(tok2)
        if state_ok and second.accepted:
            restart_ok += 1
    r["T07_restart"] = {"clean_restart_ok": restart_ok, "attempts": trials}

    # T07b: crash mid-commit, then restart (protected only) ----------------
    if kind == "protected":
        crash_trials = 10
        recovered = 0
        post_recovery_ok = 0
        for i in range(crash_trials):
            dev = _fresh_device(kind, keys, workdir)
            dev.simulate_crash_after_commit = True
            tok = gen.generate(DEVICE_ID, f"T07c-{i:03d}", CREDIT, 1)
            crashed = False
            try:
                dev.validate(tok)
            except CrashSimulated:
                crashed = True
            dev2 = ProtectedDevice(DEVICE_ID, keys, dev.data_dir)
            if crashed and dev2.boot_status == "CRASH_RECOVERED":
                recovered += 1
                again = dev2.validate(tok)  # same token must NOT pass twice
                tok2 = gen.generate(DEVICE_ID, f"T07d-{i:03d}", CREDIT, 2)
                fresh = dev2.validate(tok2)
                if not again.accepted and fresh.accepted:
                    post_recovery_ok += 1
        r["T07b_crash_recovery"] = {
            "crash_recovered": recovered,
            "post_recovery_valid_token_ok": post_recovery_ok,
            "attempts": crash_trials,
        }

    return r


def _run_latency_fpr(kind, keys, gen, workdir, latency_runs) -> dict:
    """False-positive rate + latency + memory + storage + write overhead.

    One device accepts `latency_runs` fresh tokens in sequence; every
    validate() call is timed. Rejections of fresh valid tokens are false
    positives.
    """
    dev = _fresh_device(kind, keys, workdir)
    writes_before = dev.write_count
    tracemalloc.start()
    samples_ns: list[int] = []
    rejected = 0
    for i in range(latency_runs):
        tok = gen.generate(DEVICE_ID, f"LAT-{i:04d}", CREDIT, i + 1)
        t0 = time.perf_counter_ns()
        outcome = dev.validate(tok)
        samples_ns.append(time.perf_counter_ns() - t0)
        if not outcome.accepted:
            rejected += 1
    mem = memory_stats()
    tracemalloc.stop()
    writes_after = dev.write_count
    accepted = latency_runs - rejected

    state_bytes = file_size_bytes(dev.state.path)
    trusted_bytes = 0
    if kind == "protected":
        trusted_bytes = file_size_bytes(dev.trusted.path)

    return {
        "false_positive_rate_pct": round(rate(rejected, latency_runs), 2),
        "false_positives": rejected,
        "normal_attempts": latency_runs,
        "latency": latency_stats(samples_ns).as_row(),
        "memory_mb": {
            "tracemalloc_current_mb": round(mem.tracemalloc_current_mb, 3),
            "tracemalloc_peak_mb": round(mem.tracemalloc_peak_mb, 3),
            "peak_rss_mb": round(mem.peak_rss_mb, 2),
        },
        "storage_bytes_after_latency_run": {
            "local_state_json": state_bytes,
            "trusted_counter_json": trusted_bytes,
            "total": state_bytes + trusted_bytes,
            "bytes_per_accepted_tx": round(
                (state_bytes + trusted_bytes) / max(accepted, 1), 1
            ),
        },
        "write_overhead": {
            "durable_writes": writes_after - writes_before,
            "accepted_tx": accepted,
            "writes_per_accepted_tx": round(
                (writes_after - writes_before) / max(accepted, 1), 2
            ),
        },
    }


def _write_results_md(results: dict, out_path: Path) -> None:
    env = results["environment"]
    lines = []
    lines.append("# Benchmark Results (measured, not estimated)")
    lines.append("")
    lines.append(
        f"Generated: {results['generated_at_utc']}  |  "
        f"Trials per attack scenario: {results['trials_per_scenario']}  |  "
        f"Latency/false-positive runs per device: {results['latency_runs']}"
    )
    lines.append("")
    lines.append("## Test environment")
    lines.append("")
    lines.append(f"- Python: {env['python']}")
    lines.append(f"- Platform: {env['platform']}")
    lines.append(f"- CPU count: {env['cpu_count']}")
    lines.append(f"- cryptography package: {env['cryptography']}")
    lines.append("- Keys: fresh ephemeral keys generated per run (32-byte "
                 "HMAC key + 32-byte AES key, secrets.token_bytes).")
    lines.append("- Storage: one JSON state file per device (+ one trusted "
                 "counter file on the Protected device), atomic "
                 "write-tmp + fsync + os.replace.")
    lines.append("")

    for kind in ("basic", "protected"):
        d = results["devices"][kind]
        lines.append(f"## {kind.capitalize()} device")
        lines.append("")
        lines.append("### Scenario outcomes (T01-T07)")
        lines.append("")
        lines.append("| Scenario | Expected | Measured |")
        lines.append("|---|---|---|")
        t01 = d["T01_valid_first_use"]
        lines.append(
            f"| T01 valid first use | accepted | "
            f"{t01['accepted']}/{t01['attempts']} accepted |"
        )
        t02 = d["T02_replay"]
        lines.append(
            f"| T02 replay (no rollback) | rejected | "
            f"{t02['replay_accepted']}/{t02['attempts']} accepted "
            f"(RAR {t02['replay_acceptance_rate_pct']}%) |"
        )
        t03 = d["T03_tampered"]
        lines.append(
            f"| T03 tampered token | rejected (HMAC fails) | "
            f"{t03['tampered_accepted']}/{t03['attempts']} accepted |"
        )
        t04 = d["T04_wrong_device"]
        lines.append(
            f"| T04 wrong-device token | rejected | "
            f"{t04['wrong_device_accepted']}/{t04['attempts']} accepted |"
        )
        t56 = d["T05_T06_rollback"]
        lines.append(
            f"| T05/T06 replay after rollback | Basic: accepted (vulnerable); "
            f"Protected: detected + rejected | "
            f"{t56['replay_after_rollback_accepted']}/{t56['attempts']} accepted, "
            f"{t56['rollback_detected']}/{t56['attempts']} detected "
            f"(RAR after rollback {t56['replay_acceptance_rate_after_rollback_pct']}%, "
            f"RDR {t56['rollback_detection_rate_pct']}%) |"
        )
        t07 = d["T07_restart"]
        lines.append(
            f"| T07 clean restart | state recovered, next token accepted | "
            f"{t07['clean_restart_ok']}/{t07['attempts']} ok |"
        )
        if "T07b_crash_recovery" in d:
            t07b = d["T07b_crash_recovery"]
            lines.append(
                f"| T07b crash mid-commit + restart | roll-forward recovery | "
                f"{t07b['crash_recovered']}/{t07b['attempts']} recovered, "
                f"{t07b['post_recovery_valid_token_ok']}/{t07b['attempts']} "
                f"post-recovery tokens ok |"
            )
        lines.append("")
        lines.append("### Metrics")
        lines.append("")
        lat = d["latency"]
        lines.append(
            f"- Authentication latency (validate incl. durable commit, "
            f"n={lat['n']}): mean {lat['mean_ms']} ms, median "
            f"{lat['median_ms']} ms, p95 {lat['p95_ms']} ms, "
            f"min {lat['min_ms']} ms, max {lat['max_ms']} ms."
        )
        lines.append(
            f"- False positive rate: {d['false_positive_rate_pct']}% "
            f"({d['false_positives']}/{d['normal_attempts']} fresh valid "
            f"tokens wrongly rejected)."
        )
        mem = d["memory_mb"]
        lines.append(
            f"- Memory: tracemalloc current {mem['tracemalloc_current_mb']} MB, "
            f"peak {mem['tracemalloc_peak_mb']} MB (during the latency batch); "
            f"process peak RSS {mem['peak_rss_mb']} MB."
        )
        st = d["storage_bytes_after_latency_run"]
        lines.append(
            f"- Storage after {d['normal_attempts']} accepted transactions: "
            f"local state {st['local_state_json']} bytes, trusted counter "
            f"{st['trusted_counter_json']} bytes, total {st['total']} bytes "
            f"({st['bytes_per_accepted_tx']} bytes per accepted tx; the "
            f"transaction log grows linearly)."
        )
        wr = d["write_overhead"]
        lines.append(
            f"- Write overhead: {wr['durable_writes']} durable writes for "
            f"{wr['accepted_tx']} accepted transactions = "
            f"{wr['writes_per_accepted_tx']} writes per accepted tx."
        )
        lines.append("")

    lines.append("## How to reproduce")
    lines.append("")
    lines.append("```bash")
    lines.append("cd offline-token-lab")
    lines.append("python3 -m venv .venv && .venv/bin/pip install -r requirements.txt")
    lines.append(".venv/bin/python main.py bench")
    lines.append(".venv/bin/python -m pytest tests/ -v")
    lines.append("```")
    lines.append("")
    lines.append("`main.py bench` re-runs every scenario and regenerates this "
                 "file. Trial counts: 20 per attack scenario, 100 validation "
                 "runs for latency/false positives, 20 clean restarts, "
                 "10 crash recoveries (Protected only).")
    lines.append("")
    lines.append("## Notes and limitations")
    lines.append("")
    lines.append("- The trusted counter is a separate file in this lab. On a "
                 "single machine an attacker with full control could roll "
                 "back both files; real protection needs a hardware "
                 "monotonic counter or secure element (see README).")
    lines.append("- Latency includes the durable commit (fsync + atomic "
                 "rename) on every accepted token; it is therefore disk "
                 "bound, not crypto bound.")
    lines.append("- Memory figures are from the benchmark process itself; "
                 "tracemalloc only tracks Python heap allocations.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def print_summary(results: dict) -> None:
    """Print the headline metrics table to stdout."""
    print("\n================ BENCHMARK SUMMARY ================")
    for kind in ("basic", "protected"):
        d = results["devices"][kind]
        print(f"\n--- {kind.upper()} ---")
        t02 = d["T02_replay"]
        t56 = d["T05_T06_rollback"]
        print(f"  T01 valid accepted:        "
              f"{d['T01_valid_first_use']['accepted']}/{d['T01_valid_first_use']['attempts']}")
        print(f"  T02 replay accepted (RAR): {t02['replay_accepted']}/{t02['attempts']} "
              f"({t02['replay_acceptance_rate_pct']}%)")
        print(f"  T03 tampered accepted:     "
              f"{d['T03_tampered']['tampered_accepted']}/{d['T03_tampered']['attempts']}")
        print(f"  T04 wrong-device accepted: "
              f"{d['T04_wrong_device']['wrong_device_accepted']}/{d['T04_wrong_device']['attempts']}")
        print(f"  T05/06 replay after rollback accepted: {t56['replay_after_rollback_accepted']}/{t56['attempts']} "
              f"(RAR {t56['replay_acceptance_rate_after_rollback_pct']}%)")
        print(f"  T05/06 rollback detected (RDR):        {t56['rollback_detected']}/{t56['attempts']} "
              f"({t56['rollback_detection_rate_pct']}%)")
        print(f"  T07 clean restart ok:      {d['T07_restart']['clean_restart_ok']}/{d['T07_restart']['attempts']}")
        if "T07b_crash_recovery" in d:
            t07b = d["T07b_crash_recovery"]
            print(f"  T07b crash recovered:      {t07b['crash_recovered']}/{t07b['attempts']}, "
                  f"post-recovery ok {t07b['post_recovery_valid_token_ok']}/{t07b['attempts']}")
        lat = d["latency"]
        print(f"  Latency mean/median/p95:   {lat['mean_ms']}/{lat['median_ms']}/{lat['p95_ms']} ms (n={lat['n']})")
        print(f"  False positive rate:       {d['false_positive_rate_pct']}%")
        mem = d["memory_mb"]
        print(f"  Memory tracemalloc peak:   {mem['tracemalloc_peak_mb']} MB; peak RSS {mem['peak_rss_mb']} MB")
        st = d["storage_bytes_after_latency_run"]
        print(f"  Storage after {d['normal_attempts']} tx: {st['total']} bytes "
              f"({st['bytes_per_accepted_tx']} B/tx)")
        wr = d["write_overhead"]
        print(f"  Writes per accepted tx:    {wr['writes_per_accepted_tx']}")
    print("\nResults written to evaluation/results.md")
