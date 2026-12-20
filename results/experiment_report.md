# Experimental Results Report

## Test Environment

- Timestamp (UTC): `2026-12-19T07:04:36.043559+00:00`
- OS / Platform: `Windows-11-10.0.26300-SP0`
- CPU: `AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD` (12 logical cores)
- Python: `3.14.7`
- cryptography: `51.0.1`
- Process RSS (start / end): `40.11 MB` / `42.75 MB`

## Security & Resilience Scenarios (T01-T10)

| ID | Scenario | Trials | Basic | Protected | Status |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `T01` | Valid token, first use | 20 | 20/20 | 20/20 | PASS |
| `T02` | Direct token replay (without rollback) | 20 | 0/20 | 0/20 | PASS |
| `T03` | Tampered token (ciphertext, HMAC, nonce, tag) | 20 | 0/20 | 0/20 | PASS |
| `T04` | Wrong-device token | 20 | 0/20 | 0/20 | PASS |
| `T05` | Wrong key (invalid HMAC key or AES key) | 20 | 0/20 | 0/20 | PASS |
| `T06` | Replay after local state rollback | 20 | 20/20 | 0/20 | PASS |
| `T07` | Rollback detection rate (RDR) | 20 | 0/20 | 20/20 | PASS |
| `T08` | Direct local state tampering (hash chain check) | 20 | 0/20 | 20/20 | PASS |
| `T09` | Clean restart followed by new valid token | 20 | 20/20 | 20/20 | PASS |
| `T10` | Mid-commit crash roll-forward recovery (Protected) | 10 | -/10 | 10/10 | PASS |

## Performance and Overhead Metrics (100 Fresh Valid Tokens per Device)

| Metric | Basic | Protected | Difference |
| :--- | :---: | :---: | :---: |
| Mean latency (ms) | 12.892 | 25.267 | +12.375 ms |
| Median / p95 latency (ms) | 12.698 / 16.774 | 24.772 / 30.770 | - |
| Throughput (tx/s) | 77.3 | 39.5 | - |
| False positive rate | 0.0% (0/100) | 0.0% (0/100) | 0.0% |
| tracemalloc peak (MB) | 0.1854 | 0.2267 | - |
| Storage after 100 tx (B) | 10,992 | 27,094 | +16,102 B |
| Storage per tx (B) | 109.92 | 270.94 | +161.02 B |
| Durable writes per tx | 1.0 | 2.0 | +1.0 |

## Payload Size Scaling Benchmark (50 Repetitions per Size)

| Payload Memo Size | Basic Mean (ms) | Protected Mean (ms) | Overhead (ms) | Basic Throughput (tx/s) | Protected Throughput (tx/s) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| 0 B | 12.890 | 24.491 | +11.601 | 77.3 | 40.7 |
| 256 B | 11.599 | 24.501 | +12.902 | 86.0 | 40.7 |
| 1024 B | 12.004 | 25.404 | +13.400 | 83.1 | 39.3 |
| 4096 B | 12.467 | 24.465 | +11.998 | 80.0 | 40.8 |

## Pure In-Memory Cryptographic Microbenchmark (500 Repetitions per Size)

| Payload Memo Size | Envelope Size (B) | Issue Mean (ms) | Verify+Decrypt Mean (ms) | Verify Throughput (ops/s) |
| :---: | :---: | :---: | :---: | :---: |
| 0 B | 86 | 0.0121 | 0.0103 | 96,696.8 |
| 256 B | 352 | 0.0122 | 0.0104 | 95,973.0 |
| 1024 B | 1120 | 0.0172 | 0.0139 | 71,989.1 |
| 4096 B | 4192 | 0.0225 | 0.0176 | 56,735.7 |
