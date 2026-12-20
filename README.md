# Offline Token Authentication Lab: Analysis of State Rollback Attacks

- **Student Name**: I Kadek Mahesa Permana Putra
- **Student ID**: F1D02410052
- **Course**: Cryptography and Information Security (MKL1304132)
- **Institution**: Department of Informatics Engineering, Faculty of Engineering, University of Mataram
- **Repository URL**: https://github.com/Vuxyn/offline-token-lab
- **Release Tag**: `v1.0.0`

## 1. Overview and Objectives

Offline token authentication enables disconnected devices (such as prepaid electricity meters and IoT access controllers) to verify digital tokens locally without contacting a central server. While `HMAC-SHA-256` and `AES-256-GCM` guarantee token authenticity, integrity, and confidentiality, they cannot by themselves prevent **state rollback attacks**: if an attacker restores a device's local storage to an earlier snapshot, previously spent tokens appear unused and are accepted again even though their cryptographic MACs verify cleanly.

This project designs, implements, and experimentally evaluates two comparable offline token authentication systems:

1. **Basic System (`BasicDeviceValidator`)**: Authenticates tokens with Encrypt-then-MAC (`AES-256-GCM` + `HMAC-SHA-256`) and stores anti-replay state (used-token registry and monotonic counter) in durable local storage only.
2. **Protected System (`ProtectedDeviceValidator`)**: Adds a **SHA-256 hash chain** over every committed ledger transition and binds the state version and chain head to a separately stored **Trusted Counter**, complete with atomic persistence and roll-forward recovery for mid-commit crashes.

## 2. Key Features

- **Three Standard Cryptographic Primitives**:
  - `AES-256-GCM` (NIST SP 800-38D): 256-bit key, fresh 96-bit CSPRNG nonce per token, 128-bit authentication tag, and length-prefixed AAD (`device_id`, `token_id`).
  - `HMAC-SHA-256` (NIST FIPS 198-1): Separate 256-bit key, length-prefixed Encrypt-then-MAC envelope, verified in constant time via `hmac.compare_digest`.
  - `SHA-256 Hash Chain` (NIST FIPS 180-4): Tamper-evident history binding each committed state to its predecessor (`head_i = SHA-256(head_{i-1} || "|" || counter || "|" || token_id || "|" || balance_after)`).
- **One-Command Interactive Web Demo**: Local FastAPI dashboard (`python run_demo.py`) for side-by-side live comparison of Basic vs Protected devices, one-click guided rollback demonstration, manual snapshot/restore, tampering simulations, crash recovery, and in-browser experiment runner.
- **CLI Demo & Reproducible Benchmark Runner**: Terminal live demonstration (`python run_demo.py --cli`) and full automated security + performance evaluation (`python run_demo.py --benchmark`).
- **Comprehensive Automated Test Suite**: 29 `pytest` tests covering official FIPS 180-4 / RFC 4231 / NIST SP 800-38D cryptographic test vectors, domain separation, positive functionality, wrong keys, tampering, replay, rollback, local state modification, restart, crash recovery, and Web API endpoints (raw output saved in [results/pytest_output.txt](results/pytest_output.txt)).

## 3. Architecture

![System Architecture](docs/architecture.svg)

Full architectural specifications, threat model, key separation rules, and roll-forward crash recovery details are documented in [docs/architecture.md](docs/architecture.md).

### Repository Structure

```text
.
|-- src/
|   |-- config.py          # 256-bit key separation and environment loading
|   |-- crypto.py          # AES-256-GCM, HMAC-SHA-256, SHA-256 hash chain
|   |-- models.py          # Token, LocalState, LedgerEntry, TrustedCounter, ValidationResult
|   |-- issuer.py          # Offline token generator
|   |-- storage.py         # Atomic write-tmp + fsync + replace persistence and snapshots
|   |-- validator.py       # BasicDeviceValidator and ProtectedDeviceValidator
|   |-- simulator.py       # Attack simulator (T01-T10) and performance/scaling benchmarks
|   |-- cli.py             # CLI demo and benchmark report/chart generator
|   `-- web/               # FastAPI server and interactive HTML/CSS/JS dashboard
|-- tests/                 # 29 pytest unit, standard-vector, security, and integration tests
|-- results/               # Generated JSON/Markdown/pytest reports and PNG charts
|-- docs/                  # Architecture diagram (SVG) and threat model documentation
|-- examples/              # Sample token JSON and sample CLI demo transcript
|-- paper/                 # IEEE two-column conference paper source and PDF builder
|-- run_demo.py            # Single-command launcher (Web UI, CLI, Benchmark)
|-- FinalProject_F1D02410052.pdf
|-- requirements.txt
|-- .env.example
`-- .gitignore
```

## 4. Prerequisites and Installation

- Python 3.10 or newer (tested on Python 3.14.7 with `cryptography 51.0.1` on Windows 11).

```bash
# 1. Clone the repository
git clone https://github.com/Vuxyn/offline-token-lab.git
cd offline-token-lab

# 2. (Optional) Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

# 3. Install dependencies
python -m pip install -r requirements.txt
```

## 5. Configuration

By default, the demo and benchmark tools generate fresh ephemeral 256-bit keys in memory per session so no real keys are stored in the repository.

If you want to supply persistent local keys via environment variables:

1. Copy `.env.example` to `.env` (`.env` is excluded by `.gitignore`).
2. Generate two distinct 32-byte keys locally:
   ```bash
   python -c "import secrets; print('HMAC:', secrets.token_hex(32)); print('AES :', secrets.token_hex(32))"
   ```
3. Populate `OFFLINE_TOKEN_HMAC_KEY_HEX` and `OFFLINE_TOKEN_AES_KEY_HEX`. All-zero placeholder keys and identical HMAC/AES keys are rejected automatically by `src/config.py`.

## 6. User Manual (Easy Demo Guide)

### Option A: Interactive Web Dashboard (Recommended for Live Demo)

```bash
python run_demo.py
```

This starts a local server at `http://127.0.0.1:8000` and opens your browser automatically.

- **Fastest 10-second demo**: Click **"Run Guided State Rollback Demo"**. The dashboard automatically:
  1. Issues and redeems Token #1 (+100 credit) on both devices.
  2. Captures a local storage snapshot at state v1.
  3. Issues and redeems Token #2 (+125 credit, balance = 225).
  4. Restores the local storage snapshot back to v1 (simulating disk/flash rollback).
  5. Replays Token #2: the **Basic** device accepts the replay (HMAC passes, total credit dispensed jumps to 350 - double-spend), while the **Protected** device blocks it with `ROLLBACK_DETECTED` (total credit dispensed stays 225).
- **Manual step-by-step demo**: Use the Issuer form, **Take Local Snapshot**, **Restore Local Snapshot**, and individual attack buttons (**Replay**, **Tamper Ciphertext**, **Wrong Device**, **Wrong Secret Key**, **Tamper Local State**, **Mid-Commit Crash + Recovery**).
- **In-browser evaluation**: Click **"Run Full Experiment Suite"** to execute all T01-T10 scenarios and 100-tx benchmarks live.

To run without auto-opening a browser or on a custom port:
```bash
python run_demo.py --port 8080 --no-browser
```

### Option B: Terminal CLI Live Demo

```bash
python run_demo.py --cli
```

Prints the complete 5-step side-by-side rollback demonstration directly in the terminal (see sample transcript in [examples/sample_demo_output.txt](examples/sample_demo_output.txt)).

### Option C: Reproduce All Benchmarks and Charts

```bash
python run_demo.py --benchmark
```

Runs all 10 security/resilience scenarios, 100-transaction durability benchmarks, payload-size scaling benchmarks (0 B to 4096 B), and pure in-memory cryptographic microbenchmarks, saving fresh outputs to `results/`:
- [results/experiment_results.json](results/experiment_results.json)
- [results/experiment_report.md](results/experiment_report.md)
- [results/pytest_output.txt](results/pytest_output.txt)
- [results/security_comparison.png](results/security_comparison.png)
- [results/latency_scaling.png](results/latency_scaling.png)

## 7. Automated Testing and Summary of Results

Run the full automated `pytest` suite (29 positive, negative, and official standard-vector test cases; see the Threat-to-Test matrix in [docs/architecture.md](docs/architecture.md) and raw log in [results/pytest_output.txt](results/pytest_output.txt)):

```bash
python -m pytest -v
```

### Summary of Measured Results (Windows 11, Python 3.14.7, cryptography 51.0.1)

| Scenario | Basic | Protected | Outcome |
| :--- | :---: | :---: | :--- |
| T01 Valid token, first use (20 trials) | 20/20 accepted | 20/20 accepted | Normal functionality verified |
| T02 Direct replay without rollback (20 trials) | 0/20 accepted | 0/20 accepted | Both reject replays |
| T03 Tampered token: ciphertext/HMAC/nonce/tag (20 trials) | 0/20 accepted | 0/20 accepted | Both reject tampering |
| T04 Wrong-device token (20 trials) | 0/20 accepted | 0/20 accepted | Both reject wrong device |
| T05 Wrong HMAC or AES key (20 trials) | 0/20 accepted | 0/20 accepted | Both reject wrong keys |
| T06 Replay after local state rollback (20 trials) | 20/20 accepted (RAR 100%) | 0/20 accepted (RAR 0%) | Rollback defeats Basic |
| T07 Rollback detection rate (20 trials) | 0/20 detected (RDR 0%) | 20/20 detected (RDR 100%) | Protected detects all rollbacks |
| T08 Direct local state tampering (20 trials) | 0/20 detected (0%) | 20/20 detected (100%) | Hash chain catches local edits |
| T09 Clean restart + new token (20 trials) | 20/20 ok | 20/20 ok | Durable persistence verified |
| T10 Mid-commit crash recovery (10 trials) | N/A | 10/10 recovered | Roll-forward prevents double-accept |

| Performance Metric (100 Fresh Valid Tokens) | Basic | Protected |
| :--- | :---: | :---: |
| Mean end-to-end latency (with `fsync`) | 12.89 ms | 25.27 ms |
| Median / p95 latency | 12.70 / 16.77 ms | 24.77 / 30.77 ms |
| Throughput | 77.3 tx/s | 39.5 tx/s |
| Pure in-memory crypto (verify + decrypt, 0 B memo) | 0.0103 ms (96,697 ops/s) | 0.0103 ms (96,697 ops/s) |
| False positive rate (FPR) | 0.0% (0/100) | 0.0% (0/100) |
| `tracemalloc` peak memory | 0.185 MB | 0.227 MB |
| Storage after 100 tx (bytes / tx) | 10,992 B (109.92 B/tx) | 27,094 B (270.94 B/tx) |
| Durable writes per accepted tx | 1.0 | 2.0 |

## 8. Limitations

1. **Simulated Trusted Counter**: In this laboratory prototype, `trusted_counter.json` is stored in a separate directory on the same host machine. An attacker with full host root privileges could roll back both files. Production deployments require a hardware trust anchor such as eMMC RPMB, a Secure Element, TPM NV monotonic counter, or TEE-backed storage.
2. **Linear Ledger Growth**: Storing the full hash-chained ledger grows linearly at ~271 bytes per transaction. Long-lived embedded devices should implement periodic signed checkpointing and ledger pruning.
3. **Storage-Dominated Latency**: Absolute latency figures (~12.9 ms Basic vs ~25.3 ms Protected) depend on host filesystem `fsync` behavior (Windows 11 NTFS in our measurements). Pure cryptography accounts for less than 0.1% of total validation time (~0.010 ms), while the second durable write explains the ~2x latency factor.

## 9. AI Assistance Disclosure

In accordance with the course academic integrity guidelines (RTM Section 11), AI coding assistance was used as a development and editing aid during software implementation, test scaffolding, interactive dashboard creation, and documentation refinement. All cryptographic design choices, threat model assumptions, code verification, experimental executions, test results, and cited scholarly references were reviewed and validated directly by the author (`I Kadek Mahesa Permana Putra`, `F1D02410052`). No experimental measurements or citations were fabricated; all metrics reported in this repository and accompanying conference paper were generated directly by executing the codebase in this repository.
