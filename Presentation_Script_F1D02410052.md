# English Presentation Script & Q&A Guide

- **Title:** Analysis of State Rollback Attacks on Offline Token Authentication Using HMAC-SHA-256
- **Presenter:** I Kadek Mahesa Permana Putra (`F1D02410052`)
- **Course:** Cryptography and Information Security (`MKL1304132`)
- **Estimated Duration:** 7 - 9 minutes (including a 1.5-minute Live Demo)
- **Slide Deck:** `Presentation_F1D02410052.pptx`
- **Repository:** `https://github.com/Vuxyn/offline-token-lab` (release tag `v1.0.0`)

---

## Pre-Presentation Setup
1. Open `Presentation_F1D02410052.pptx` in PowerPoint.
2. Start the local demo server beforehand so it is ready when you reach Slide 6:
   ```powershell
   python run_demo.py --no-browser
   ```
3. Open `http://127.0.0.1:8000` in a browser tab behind PowerPoint so you can switch cleanly with `Alt + Tab`.

---

## Slide-by-Slide Spoken Script

### Slide 1: Cover (~30 seconds)
> "Good morning/afternoon, everyone, and thank you for the opportunity. My name is I Kadek Mahesa Permana Putra, Student ID F1D02410052, from Informatics Engineering at the University of Mataram.
>
> Today I will present my final project for Cryptography and Information Security, titled *Analysis of State Rollback Attacks on Offline Token Authentication Using HMAC-SHA-256*. In this project, I built a reproducible laboratory and prototype to examine how state rollback attacks defeat offline token devices, and to evaluate a practical defense against them."

### Slide 2: Background & Problem (~1 minute)
> "Many real-world payment and control devices cannot rely on an active internet connection. Think of prepaid electricity meters, remote vending terminals, or field-deployed IoT locks. These devices verify credit or access tokens locally using shared secret keys.
>
> The core problem is that message cryptography alone does not enforce single use. AES-256-GCM and HMAC-SHA-256 prove that a token is genuine and unmodified, not that it has never been spent before. To stop replays, offline devices keep a used-token list and a sequence counter in local non-volatile storage.
>
> On the right, you can see how a state rollback attack breaks that assumption. First, an attacker dumps a backup of local storage at version v1. Second, the attacker enters a legitimate Token #2 worth +125 kWh and consumes the credit, advancing storage to v2. Third, the attacker flashes the old v1 backup back onto the device, erasing the record of Token #2. Fourth, the attacker replays Token #2. Because the HMAC is still valid and local storage forgot the token, a basic device accepts it a second time. One valid token becomes double or triple credit."

### Slide 3: Objectives & Threat Model (~45 seconds)
> "Our design targets three security goals: G1 ensures only genuine, unmodified tokens for this specific device are accepted; G2 guarantees each valid token is accepted at most once; and G3 ensures any storage rollback or direct local balance tampering is caught before credit is dispensed.
>
> Grounded in recent work by Safkhani (2022), Fukami (2024), and Keshavarzi (2025), our threat model allows an attacker to replay or tamper with tokens, roll back `local_state.json` to an earlier snapshot, edit local state directly, or cut power mid-commit.
>
> To keep the comparison fair, I built a controlled A/B lab where `Basic` and `Protected` share the exact same token cryptography. The only difference is how local state is protected."

### Slide 4: System Architecture (~45 seconds)
> "This diagram shows the lab architecture. An offline Token Issuer generates Encrypt-then-MAC tokens that both validators verify offline.
>
> The **Basic** validator writes accepted transactions only to `local_state.json` using a single atomic write. It has no hash chain and no external counter.
>
> The **Protected** validator adds two defenses: first, a **SHA-256 hash chain** over every committed ledger entry; second, a separately stored **Trusted Counter** holding the monotonic version, last counter, and chain head. If power fails between writing local state and updating the counter, startup logic detects the gap and performs roll-forward recovery so the interrupted token can never be accepted twice."

### Slide 5: Cryptographic Design & Rationale (~1 minute)
> "Every cryptographic choice in this prototype is backed by recent peer-reviewed literature from the last five years:
> 1. **AES-256-GCM** with a fresh 96-bit OS CSPRNG nonce and length-prefixed AAD binding `device_id` and `token_id`. Feroz Khan et al. (2023) show AES-GCM keeps payload encryption fast and lightweight on constrained IoT hardware.
> 2. **Outer HMAC-SHA-256 under Encrypt-then-MAC** using a separate 256-bit key and constant-time verification. Bellare and Hoang (EUROCRYPT 2022) showed that plain AES-GCM lacks key-committing security; adding a key-separated HMAC layer strengthens commitment and rejects forged envelopes before decryption ever runs.
> 3. **SHA-256 Hash Chain** over the local ledger. Suwarno et al. (2026) demonstrated that hash-chained logs achieve 100% manipulation detection without the heavy overhead of a blockchain.
> 4. **Separate Trusted Counter with atomic `tmp + fsync + replace` and roll-forward recovery**, following rollback and crash-consistency findings from Fukami et al. (2024), Keshavarzi et al. (2025), and Han et al. (2025)."

### Slide 6: Live Demo - Prepaid Meter Simulator (~1.5 minutes)
> *(Press `Alt + Tab` to switch to `http://127.0.0.1:8000`)*
>
> "Let me demonstrate this live using our interactive prepaid meter simulator. Just to clarify up front, a real commercial meter does not have a rollback button; the *Simulasi Rollback* button here simulates an attacker flashing an older storage backup onto the meter.
>
> **First, in Basic mode:**
> - I click **Generate Token** to load a valid 20-digit +100 kWh token into the LCD, then press **ENTER** on the keypad. Balance rises to 100 kWh, `KELUAR` shows 100 kWh, and the balance starts ticking down automatically as simulated electricity usage.
> - Now suppose the attacker triggers **Simulasi Rollback**, rewinding local memory from v1 back to v0, and replays the exact same token.
> - When I press **ENTER**, notice what happens: the Basic meter behaves completely normally, gives a success beep, refills +100 kWh, and `KELUAR` jumps to **200 kWh**. One token just produced twice the electricity.
>
> **Now let's switch to Protected mode:**
> - I click **Generate Token** and press **ENTER**. Balance rises to 100 kWh, and the LCD shows `MEMORI v1 / SE v1`.
> - Now I click **Simulasi Rollback**. Local memory rewinds to v0, but the Trusted Counter (`SE`) stays at v1. The meter immediately triggers a red alarm.
> - When I press **ENTER**, the replay is blocked immediately with **`DIBLOKIR - ROLLBACK TERDETEKSI!`**, and `KELUAR` stays strictly at 100 kWh."
>
> *(Switch back to PowerPoint for Slide 7)*

### Slide 7: Security & Resilience Results (~1 minute)
> "Beyond the visual demo, all **29 automated `pytest` tests** pass, including official NIST and RFC cryptographic test vectors for SHA-256, HMAC-SHA-256, and AES-256-GCM.
>
> Across ten threat scenarios (T01 to T10, 20 trials each): when storage is untouched (T01-T05), Basic and Protected perform identically, blocking 100% of direct replays, tampered tokens, wrong-device tokens, and wrong-key inputs.
>
> The bar chart highlights the exact divergence under storage attacks. After rollback (T06-T07), Basic accepts 20 out of 20 replays (100% RAR, 0% detection), while Protected detects 20 out of 20 rollbacks (100% RDR, 0% RAR), matching the 100% replay-detection improvement reported by Byeon (2026). For direct edits to `local_state.json` (T08), Protected catches 20 out of 20 manipulations (100%), consistent with Suwarno et al. (2026). Protected also recovers from 10 out of 10 mid-commit power cuts (T10) with a 0% false positive rate."

### Slide 8: Performance & Overhead Analysis (~1 minute)
> "Moving to performance, our benchmarks uncover a clear bottleneck. Pure in-memory cryptography (HMAC-SHA-256 verification plus AES-256-GCM decryption) takes only **0.0103 milliseconds** at 0 B and **0.0176 milliseconds** at 4 KB, which is less than 0.1% of total validation time.
>
> In contrast, the latency chart shows end-to-end validation staying flat across 0 B to 4 KB payloads while nearly doubling from **12.89 ms** on Basic to **25.27 ms** on Protected. That 2x factor comes directly from performing two synchronous `os.fsync()` commits instead of one, confirming the non-volatile synchronization overhead analyzed by Han et al. (2025).
>
> On storage, Protected adds +161.02 bytes per transaction (+146.5%, ratio 1:2.46). This closely tracks the +135.02% linear storage overhead (ratio 1:2.35) measured for hash-chained logs by Suwarno et al. (2026), with our extra 11.5% coming from storing both `prev_head` and `state_head` plus the 164-byte trusted counter file."

### Slide 9: Hardware Reality, Limitations & Future Work (~45 seconds)
> "This raises a practical architectural question: why combine a hash chain with a separate hardware counter instead of using just one? A hash chain alone detects direct edits, but rolling back the whole file still leaves a valid chain from genesis. On the other hand, hardware monotonic counters like eMMC RPMB, Secure Elements, or TPM NV counters have very small capacities and cannot store thousands of transactions. Compressing unbounded history into a single 32-byte `state_head` inside a hardware monotonic counter raises the physical attack barrier from cheap flash cloning to invasive silicon-level tampering whose cost far exceeds prepaid utility credits.
>
> Honestly noting our prototype limits: first, `trusted_counter.json` is currently simulated as a separate file on the same Windows host; second, the full hash-chained ledger grows linearly at ~271 bytes per transaction. Future work will bind the counter to real RPMB or TPM hardware, add signed checkpoint pruning, and port the validator to an embedded microcontroller like ESP32."

### Slide 10: Conclusion (~30 seconds)
> "To wrap up, three key takeaways stand out from our experiments:
> 1. Token cryptography alone does not prevent replay when local storage can be rolled back.
> 2. Combining a SHA-256 hash chain, a separate trusted counter, and roll-forward recovery achieves 100% rollback and tamper detection with zero false positives.
> 3. The true runtime cost of rollback protection is one extra durable disk sync (+12.38 ms on NTFS) and +161 bytes per transaction, not cryptography itself.
>
> All source code, interactive demos, 29 automated tests, and the 4-page IEEE paper are available in my GitHub repository under release tag `v1.0.0`. Thank you for your attention, and I am happy to take any questions."

---

## Tough Lecturer Q&A Cheat Sheet (English)

### Q1. "Real commercial prepaid meters lock their memory and do not have a rollback button. Why is this project relevant?"
> "That is true for modern commercial meters, and the rollback button in our simulator represents an attacker's storage-restore action, not a meter feature. Commercial meters resist rollback precisely because they add physical tamper protection and protected monotonic storage *on top of* token cryptography. This project experimentally proves why that extra state layer is mandatory: if an offline IoT or payment device relies only on token cryptography and plain local flash (our Basic mode), even valid HMAC tags and monotonic counters are completely defeated by a storage rollback."

### Q2. "What if the attacker rolls back the hash chain along with the local state?"
> "Rolling back the entire `local_state.json` file does preserve a valid hash chain from genesis. That is exactly why a hash chain alone is insufficient and why we anchor `(version, state_head)` in a separate Trusted Counter. When local state is rolled back from v2 to v1, internal chain verification passes, but checking against the Trusted Counter immediately detects `local.version < tc.version` and `local.state_head != tc.state_head`, raising `ROLLBACK_DETECTED`. So the hash chain prevents in-place tampering, while the Trusted Counter prevents rewinding the chain."

### Q3. "In the end, if an attacker has physical access to both chips, isn't it still breakable?"
> "In our lab prototype, yes, host root access could roll back both files, and we explicitly state that in our Limitations section. In production hardware, however, physical attacks are not equal in cost. Dumping and re-flashing an external EEPROM or flash chip requires a cheap commodity programmer, whereas rewinding a silicon-enforced monotonic counter in eMMC RPMB, a Secure Element, or a TPM cannot be done through normal interfaces and requires invasive lab equipment costing far more than the value of prepaid electricity credits. Good security engineering aims to make attack cost vastly exceed attacker gain."

### Q4. "Why use both AES-256-GCM and HMAC-SHA-256? Isn't AES-GCM already authenticated?"
> "Yes, AES-256-GCM is an AEAD scheme. We add an outer Encrypt-then-MAC HMAC-SHA-256 layer with a separate 256-bit key for two reasons: first, Bellare and Hoang (EUROCRYPT 2022) showed that standard AES-GCM is not key-committing, and a key-separated MAC strengthens commitment over the header and ciphertext; second, verifying HMAC in constant time first lets the validator reject malformed or forged envelopes before invoking decryption."

### Q5. "Why did Protected latency double from 12.89 ms to 25.27 ms? Is the SHA-256 hash chain slow?"
> "Not at all. Our in-memory microbenchmark in Table IV shows that pure HMAC verification plus AES-GCM decryption takes only 0.0103 milliseconds, under 0.1% of total runtime. Latency doubled purely because Protected executes two synchronous `os.fsync()` atomic writes per commit (`local_state.json` and `trusted_counter.json`), compared to one `fsync` on Basic. That also explains why end-to-end latency stays completely flat from 0 B to 4 KB in Figure 2."

### Q6. "Why not store the entire used-token registry directly inside the Secure Element or RPMB?"
> "Hardware monotonic counters and Secure Elements have very limited non-volatile capacity and slow write speeds, so they cannot hold thousands of historical token records. By hashing the entire ledger into a single 32-byte `state_head` via a SHA-256 hash chain, we keep bulk history on inexpensive local flash while storing only a tiny fixed-size anchor (`version`, `last_counter`, `state_head`) inside the trusted hardware."
