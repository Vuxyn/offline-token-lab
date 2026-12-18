# Benchmark Results (measured, not estimated)

Generated: 2026-12-18T14:39:34.372435+00:00  |  Trials per attack scenario: 20  |  Latency/false-positive runs per device: 100

## Test environment

- Python: 3.12.3
- Platform: Linux-7.0.0-57-generic-x86_64-with-glibc2.39
- CPU count: 4
- cryptography package: 51.0.1
- Keys: fresh ephemeral keys generated per run (32-byte HMAC key + 32-byte AES key, secrets.token_bytes).
- Storage: one JSON state file per device (+ one trusted counter file on the Protected device), atomic write-tmp + fsync + os.replace.

## Basic device

### Scenario outcomes (T01-T07)

| Scenario | Expected | Measured |
|---|---|---|
| T01 valid first use | accepted | 20/20 accepted |
| T02 replay (no rollback) | rejected | 0/20 accepted (RAR 0.0%) |
| T03 tampered token | rejected (HMAC fails) | 0/20 accepted |
| T04 wrong-device token | rejected | 0/20 accepted |
| T05/T06 replay after rollback | Basic: accepted (vulnerable); Protected: detected + rejected | 20/20 accepted, 0/20 detected (RAR after rollback 100.0%, RDR 0.0%) |
| T07 clean restart | state recovered, next token accepted | 20/20 ok |

### Metrics

- Authentication latency (validate incl. durable commit, n=100): mean 2.935 ms, median 3.1882 ms, p95 4.2601 ms, min 0.5621 ms, max 6.9939 ms.
- False positive rate: 0.0% (0/100 fresh valid tokens wrongly rejected).
- Memory: tracemalloc current 0.077 MB, peak 0.144 MB (during the latency batch); process peak RSS 29.06 MB.
- Storage after 100 accepted transactions: local state 21298 bytes, trusted counter 0 bytes, total 21298 bytes (213.0 bytes per accepted tx; the transaction log grows linearly).
- Write overhead: 100 durable writes for 100 accepted transactions = 1.0 writes per accepted tx.

## Protected device

### Scenario outcomes (T01-T07)

| Scenario | Expected | Measured |
|---|---|---|
| T01 valid first use | accepted | 20/20 accepted |
| T02 replay (no rollback) | rejected | 0/20 accepted (RAR 0.0%) |
| T03 tampered token | rejected (HMAC fails) | 0/20 accepted |
| T04 wrong-device token | rejected | 0/20 accepted |
| T05/T06 replay after rollback | Basic: accepted (vulnerable); Protected: detected + rejected | 0/20 accepted, 20/20 detected (RAR after rollback 0.0%, RDR 100.0%) |
| T07 clean restart | state recovered, next token accepted | 20/20 ok |
| T07b crash mid-commit + restart | roll-forward recovery | 10/10 recovered, 10/10 post-recovery tokens ok |

### Metrics

- Authentication latency (validate incl. durable commit, n=100): mean 2.9666 ms, median 2.9648 ms, p95 4.4863 ms, min 1.1709 ms, max 5.4174 ms.
- False positive rate: 0.0% (0/100 fresh valid tokens wrongly rejected).
- Memory: tracemalloc current 0.078 MB, peak 0.138 MB (during the latency batch); process peak RSS 29.19 MB.
- Storage after 100 accepted transactions: local state 21298 bytes, trusted counter 148 bytes, total 21446 bytes (214.5 bytes per accepted tx; the transaction log grows linearly).
- Write overhead: 200 durable writes for 100 accepted transactions = 2.0 writes per accepted tx.

## How to reproduce

```bash
cd offline-token-lab
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python main.py bench
.venv/bin/python -m pytest tests/ -v
```

`main.py bench` re-runs every scenario and regenerates this file. Trial counts: 20 per attack scenario, 100 validation runs for latency/false positives, 20 clean restarts, 10 crash recoveries (Protected only).

## Notes and limitations

- The trusted counter is a separate file in this lab. On a single machine an attacker with full control could roll back both files; real protection needs a hardware monotonic counter or secure element (see README).
- Latency includes the durable commit (fsync + atomic rename) on every accepted token; it is therefore disk bound, not crypto bound.
- Memory figures are from the benchmark process itself; tracemalloc only tracks Python heap allocations.