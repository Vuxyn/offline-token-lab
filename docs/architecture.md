# System Architecture and Threat Model

## 1. Overview

The Offline Token Authentication Lab compares two offline token validation designs that share identical cryptographic token protection (AES-256-GCM + HMAC-SHA-256) and differ exclusively in how anti-replay device state is protected:

1. **Basic Device (`BasicDeviceValidator`)**: Verifies HMAC-SHA-256 and AES-256-GCM, checks `device_id`, enforces strictly increasing `counter` and a `used_tokens` registry stored in local durable storage (`local_state.json`).
2. **Protected Device (`ProtectedDeviceValidator`)**: Adds a **SHA-256 hash chain** over every committed transaction in `local_state.json` and binds the chain head and monotonic state version to a separately stored **Trusted Counter** (`trusted_counter.json`), with atomic persistence and roll-forward recovery after mid-commit crashes.

![System Architecture](architecture.svg)

## 2. Cryptographic Primitives and Parameters

| Primitive | Standard | Parameters | Security Purpose |
| :--- | :--- | :--- | :--- |
| AES-256-GCM | NIST SP 800-38D | 256-bit key (`K_AES`), fresh 96-bit CSPRNG nonce per token, 128-bit auth tag, length-prefixed AAD (`device_id`, `token_id`) | Confidentiality and authenticated encryption of token payload (`{credit, counter, memo}`) |
| HMAC-SHA-256 | NIST FIPS 198-1 | 256-bit key (`K_HMAC`, distinct from `K_AES`), length-prefixed Encrypt-then-MAC over domain separator + `device_id` + `token_id` + `nonce` + `ciphertext`, verified via `hmac.compare_digest` | Token authenticity and integrity before decryption |
| SHA-256 Hash Chain | NIST FIPS 180-4 / Lamport chaining | Genesis `SHA-256("GENESIS|" || device_id)`, commit step `head_i = SHA-256(head_{i-1} || "|" || counter || "|" || token_id || "|" || balance_after)` | Tamper-evident history binding local ledger state to the trusted counter |

## 3. Threat Model

- **Key Provisioning**: Issuer and device share two distinct 32-byte keys (`K_HMAC` and `K_AES`) provisioned out of band. Key separation is enforced programmatically (`KeyBundle` rejects identical keys or non-32-byte keys).
- **Attacker Capabilities**:
  - Observe, capture, replay, or modify any token in transit.
  - Forge tokens using wrong keys or tokens destined for a different device.
  - Capture a snapshot of the device's local storage (`local_state.json`) and restore it later (state rollback attack), or directly edit `local_state.json`.
- **Assumptions and Scope**:
  - The attacker does not know `K_HMAC` or `K_AES` and cannot break AES-256-GCM, HMAC-SHA-256, or SHA-256.
  - On the Protected device, the attacker cannot roll back or modify the separate Trusted Counter without detection. In this laboratory prototype, the Trusted Counter is simulated as a separate file on the same host; production deployments require hardware isolation (e.g., RPMB, secure element, or TEE monotonic counter).

## 4. Validation Pipeline and Crash Recovery

1. Parse token JSON envelope and hex fields (`INVALID_FORMAT` on malformed input).
2. Recompute and constant-time compare HMAC-SHA-256 (`HMAC_INVALID` on mismatch).
3. Decrypt payload with AES-256-GCM and verify GCM tag + AAD (`DECRYPTION_FAILED` on mismatch).
4. Verify `token.device_id == validator.device_id` (`WRONG_DEVICE` on mismatch).
5. **(Protected only)** Verify SHA-256 hash chain from genesis (`STATE_TAMPERED` on mismatch) and verify `(local.version, local.last_counter, local.state_head)` against `trusted_counter`:
   - If synchronized: proceed.
   - If `local.version == tc.version + 1` with a valid chain whose predecessor matches `tc.state_head`: execute **roll-forward recovery** by atomically advancing `trusted_counter` to match `local_state` (handles power loss between write 1 and write 2).
   - Otherwise (e.g., `local.version < tc.version` after snapshot restoration): immediately reject with `ROLLBACK_DETECTED`.
6. Reject if `token_id` is in `used_tokens` (`REPLAY_DETECTED`) or `counter <= last_counter` (`STALE_COUNTER`).
7. Commit atomically using write-temporary-file, `flush()`, `os.fsync()`, and `os.replace()`:
   - Basic: 1 durable write (`local_state.json`).
   - Protected: 2 durable writes (`local_state.json`, then `trusted_counter.json`).

## 5. Threat-to-Test Verification Matrix

Every threat in the model and every cryptographic standard requirement is mapped directly to automated tests in `tests/` (full raw output preserved in [results/pytest_output.txt](../results/pytest_output.txt)):

| Threat / Security Requirement | Mechanism / Mitigation | Verified By |
| :--- | :--- | :--- |
| Cryptographic standard compliance (SHA-256, HMAC-SHA-256, AES-256-GCM) | FIPS 180-4, RFC 4231 / FIPS 198-1, and NIST SP 800-38D known-answer test vectors | `test_fips_180_4_sha256_standard_vector`, `test_rfc_4231_hmac_sha256_standard_vectors`, `test_nist_sp_800_38d_aes_256_gcm_standard_vectors` |
| Weak, reused, or placeholder keys | Programmatic 256-bit length check, key separation (`K_HMAC != K_AES`), all-zero rejection | `test_key_bundle_enforces_length_and_separation`, `test_load_keys_from_env_rejects_all_zero_placeholder` |
| Concatenation / field-boundary ambiguity | 4-byte big-endian length-prefixed domain separation for AAD and Encrypt-then-MAC input | `test_length_prefixed_domain_separation_prevents_boundary_collision` |
| Nonce reuse on identical payloads | Fresh 96-bit OS CSPRNG nonce (`secrets.token_bytes(12)`) per token | `test_aes_gcm_roundtrip_and_unique_nonces` |
| Token ciphertext, tag, nonce, or HMAC tampering | Encrypt-then-MAC constant-time HMAC verification (`hmac.compare_digest`) before AES-256-GCM decrypt | `test_t03_tampered_token_rejected`, `test_aes_gcm_rejects_wrong_key_aad_and_tampered_ciphertext`, `test_hmac_verification_and_tampering` |
| Malformed token parser abuse | Strict JSON/hex schema validation returning `INVALID_FORMAT` | `test_malformed_token_rejected` |
| Cross-device token replay | `device_id` bound in AAD, HMAC input, and validator target check (`WRONG_DEVICE`) | `test_t04_wrong_device_token_rejected` |
| Forged token with wrong HMAC or AES key | Separate 256-bit HMAC and AES-GCM authentication checks (`HMAC_INVALID` / `DECRYPTION_FAILED`) | `test_t05_wrong_hmac_key_and_wrong_aes_key` |
| Direct token replay and stale monotonic counter | Persistent `used_tokens` registry and strict `counter > last_counter` enforcement | `test_t02_direct_replay_rejected_on_both`, `test_stale_counter_with_new_token_id_rejected` |
| Local storage snapshot rollback attack | Protected validator binds local state version and hash-chain head to separate Trusted Counter (`ROLLBACK_DETECTED`) | `test_t06_t07_rollback_attack_defeats_basic_but_blocked_by_protected`, `test_web_guided_rollback_demo_endpoint` |
| Direct tampering of `local_state.json` | Full SHA-256 hash-chain recomputation from genesis (`STATE_TAMPERED`) | `test_t08_local_state_tampering_detected_by_hash_chain`, `test_hash_chain_verification_and_tamper_detection` |
| Clean power cycle / process restart | Atomic `tmp + fsync + replace` durable persistence | `test_t09_clean_restart_preserves_state` |
| Mid-commit power failure between local state and counter write | Startup roll-forward recovery advancing Trusted Counter without double-accepting interrupted token | `test_t10_mid_commit_crash_roll_forward_recovery` |
| End-to-end Web UI, keypad redeem, and automated simulator | FastAPI integration tests and full scenario simulator assertions | `test_web_ui_served_and_state_endpoint`, `test_web_single_meter_keypad_redeem`, `test_web_manual_issue_snapshot_rollback_and_attacks`, `test_simulator_live_demo_and_scenarios` |
