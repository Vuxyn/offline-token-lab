/* Prepaid Electricity Meter Interactive UI Controller */

let activeRecord = null;
let demoToken2 = null;
let soundEnabled = true;
let audioCtx = null;
let securityChart = null;
let latencyChart = null;
let demoRunning = false;

let currentStep = 0;
let rollbackEvent = null; // { from: number, to: number } when attacker rewinds memory

const keypadBuffers = {
  basic: "",
  protected: "",
};

const NEXT_STEP_CONFIG = [
  { label: "Mulai Langkah 1: Isi Token #1 (+100 kWh)", danger: false },
  { label: "Lanjut Langkah 2: Salin Memori (v1)", danger: false },
  { label: "Lanjut Langkah 3: Isi Token #2 (+125 kWh)", danger: false },
  { label: "Lanjut Langkah 4: Balikkan Memori (v2 -> v1)", danger: true },
  { label: "Lanjut Langkah 5: Pakai Ulang Token #2", danger: true },
  { label: "Ulangi Simulasi dari Awal", danger: false },
];

/* ==================== AUDIO FEEDBACK (PIEZO METER BEEP) ==================== */
function playTone(freq = 1750, durationMs = 55, gainVal = 0.045) {
  if (!soundEnabled) return;
  try {
    if (!audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      audioCtx = new Ctx();
    }
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = "square";
    osc.frequency.value = freq;
    gain.gain.value = gainVal;
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start();
    osc.stop(audioCtx.currentTime + durationMs / 1000);
  } catch (_) {
    // AudioContext may be blocked until first user gesture
  }
}

function beepKey() {
  playTone(1900, 38, 0.03);
}

function beepSuccess() {
  playTone(2100, 70, 0.045);
  setTimeout(() => playTone(2600, 100, 0.045), 90);
}

function beepAlarm() {
  playTone(720, 130, 0.055);
  setTimeout(() => playTone(540, 200, 0.055), 150);
}

/* ==================== API HELPER ==================== */
async function api(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(path, opts);
  const data = await resp.json();
  if (!resp.ok) {
    throw new Error(data.detail || `HTTP ${resp.status}`);
  }
  return data;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function shortHash(h) {
  if (!h) return "genesis";
  return `${h.slice(0, 8)}...${h.slice(-6)}`;
}

function formatDigits(raw) {
  const digits = raw.replace(/\D/g, "").slice(0, 20);
  return digits.replace(/(.{4})(?=.)/g, "$1-");
}

function setGuide(title, htmlDesc, tone = "neutral") {
  const bar = document.getElementById("narration-bar");
  const titleEl = document.getElementById("guide-title");
  const txt = document.getElementById("narration-text");
  bar.className = `guide-main ${tone}`;
  titleEl.textContent = title;
  txt.innerHTML = htmlDesc;
}

function updateStepControls() {
  const cfg = NEXT_STEP_CONFIG[Math.min(currentStep, 5)];
  const nextBtn = document.getElementById("btn-next-step");
  const nextLabel = document.getElementById("btn-next-label");
  nextLabel.textContent = cfg.label;
  nextBtn.classList.toggle("btn-danger-next", cfg.danger);

  for (let i = 1; i <= 5; i++) {
    const el = document.getElementById(`step-btn-${i}`);
    el.classList.remove("step-active", "step-done");
    if (i === currentStep) {
      el.classList.add("step-active");
    } else if (i < currentStep) {
      el.classList.add("step-done");
    }
  }
}

function flashLcd(id) {
  const el = document.getElementById(id);
  el.classList.add("lcd-flash");
  setTimeout(() => el.classList.remove("lcd-flash"), 220);
}

function updateReceipt(record) {
  activeRecord = record;
  const codeEl = document.getElementById("receipt-meter-code");
  const idEl = document.getElementById("receipt-token-id");
  const nomEl = document.getElementById("receipt-nominal");
  const btnRedeem = document.getElementById("btn-redeem-receipt");
  const btnLoad = document.getElementById("btn-load-keypad");
  const cryptoPre = document.getElementById("crypto-token-json");

  if (!record) {
    codeEl.textContent = "---- ---- ---- ---- ----";
    if (idEl) idEl.textContent = "Encrypt-then-MAC";
    nomEl.textContent = "Belum ada kode";
    btnRedeem.disabled = true;
    btnLoad.disabled = true;
    cryptoPre.textContent = "Belum ada token yang dicetak.";
    return;
  }

  codeEl.textContent = record.meter_code || record.token.token_id;
  if (idEl) idEl.textContent = record.token.token_id;
  nomEl.textContent = `+${record.credit} kWh (Token #${record.counter})`;
  btnRedeem.disabled = false;
  btnLoad.disabled = false;
  cryptoPre.textContent = JSON.stringify(record.token, null, 2);
}

function renderKeypadDisplay(target) {
  const el = document.getElementById(`${target === "basic" ? "basic" : "prot"}-keypad-display`);
  const buf = keypadBuffers[target];
  el.textContent = buf ? formatDigits(buf) : "SIAP - MASUKKAN TOKEN";
}

function plainStatusLabel(res, isLeak = false) {
  if (!res) return "MENUNGGU TOKEN";
  switch (res.status) {
    case "ACCEPTED":
      return isLeak
        ? `TERTIPU! TOKEN LAMA DITERIMA (+${res.credit} kWh)`
        : `DITERIMA (+${res.credit} kWh)`;
    case "REPLAY_DETECTED":
      return "DITOLAK - TOKEN SUDAH DIPAKAI";
    case "STALE_COUNTER":
      return "DITOLAK - URUTAN TOKEN LAMA";
    case "HMAC_INVALID":
      return "DITOLAK - TOKEN PALSU / DIUBAH";
    case "DECRYPTION_FAILED":
      return "DITOLAK - ISI TOKEN RUSAK";
    case "WRONG_DEVICE":
      return "DITOLAK - BUKAN UNTUK METERAN INI";
    case "ROLLBACK_DETECTED":
      return "DIBLOKIR - MEMORI TERDETEKSI MUNDUR!";
    case "STATE_TAMPERED":
      return "DIBLOKIR - SALDO MEMORI DIMANIPULASI!";
    default:
      return res.status;
  }
}

function formatShortStatus(res, isLeak = false) {
  if (!res) return "-";
  switch (res.status) {
    case "ACCEPTED":
      return isLeak ? `Diterima lagi (+${res.credit} kWh)` : `Diterima (+${res.credit} kWh)`;
    case "REPLAY_DETECTED":
      return "Ditolak (sudah dipakai)";
    case "STALE_COUNTER":
      return "Ditolak (urutan lama)";
    case "HMAC_INVALID":
      return "Ditolak (token palsu/diubah)";
    case "WRONG_DEVICE":
      return "Ditolak (salah meteran)";
    case "ROLLBACK_DETECTED":
      return "Diblokir (rollback terdeteksi)";
    case "STATE_TAMPERED":
      return "Diblokir (memori diubah)";
    default:
      return res.status;
  }
}

function formatUsedTokens(stateObj) {
  const ledger = stateObj.ledger || [];
  if (ledger.length === 0) return "Belum ada";
  const labels = ledger.map((e) => `Token #${e.counter}`);
  if (labels.length <= 3) return labels.join(", ");
  return `${labels.slice(0, 2).join(", ")} ... (${labels.length} token)`;
}

/* ==================== LIVE COMPARISON MATRIX ==================== */
function renderComparison(state) {
  const b = state.basic;
  const p = state.protected;
  const bRes = b.last_result;
  const pRes = p.last_result;
  const isCompromised = p.integrity_status !== "ACCEPTED";
  const hasLeak = b.total_dispensed_credit > p.total_dispensed_credit;
  const isRolledBackNow = rollbackEvent !== null && b.state.version === rollbackEvent.to;

  const summaryTag = document.getElementById("compare-summary-tag");
  if (hasLeak) {
    summaryTag.textContent = `Hasil akhir: Meteran Biasa bocor +${b.total_dispensed_credit - p.total_dispensed_credit} kWh, Terlindungi aman`;
  } else if (isCompromised) {
    summaryTag.textContent = "Peringatan: Memori dibalikkan penyerang";
  } else if (b.total_dispensed_credit > 0) {
    summaryTag.textContent = `Total pembelian sah: ${p.total_dispensed_credit} kWh`;
  } else {
    summaryTag.textContent = "Belum ada transaksi";
  }

  // 1. Version Comparison
  const cmpBVer = document.getElementById("cmp-basic-ver");
  const cmpPVer = document.getElementById("cmp-prot-ver");
  const cmpDiffVer = document.getElementById("cmp-diff-ver");
  cmpBVer.className = "mono-cell";
  cmpPVer.className = "mono-cell";
  cmpDiffVer.className = "";

  if (isRolledBackNow) {
    cmpBVer.textContent = `v${rollbackEvent.from} -> v${b.state.version} (mundur)`;
    cmpBVer.classList.add("cell-warn");
  } else {
    cmpBVer.textContent = `Versi ${b.state.version}`;
  }
  cmpPVer.textContent = `Memori v${p.state.version} | Penghitung v${p.trusted_counter.version}`;

  if (isCompromised && p.state.version < p.trusted_counter.version) {
    cmpPVer.classList.add("cell-danger");
    cmpDiffVer.textContent = `Penyerang membalikkan memori ke v${p.state.version}; Penghitung Anti-Mundur tetap di v${p.trusted_counter.version} (langsung ketahuan!)`;
    cmpDiffVer.className = "cell-danger";
  } else if (isCompromised) {
    cmpPVer.classList.add("cell-danger");
    cmpDiffVer.textContent = "Isi memori diubah paksa; Meteran Terlindungi langsung memblokir";
    cmpDiffVer.className = "cell-danger";
  } else if (b.state.version === 0) {
    cmpDiffVer.textContent = "Masih di kondisi awal (Versi 0)";
  } else {
    cmpDiffVer.textContent = "Versi memori kedua meteran sama dan sinkron";
    cmpDiffVer.className = "cell-ok";
  }

  // 2. Used Token Records
  const cmpBTok = document.getElementById("cmp-basic-tokens");
  const cmpPTok = document.getElementById("cmp-prot-tokens");
  const cmpDiffTok = document.getElementById("cmp-diff-tokens");
  cmpBTok.className = "mono-cell";
  cmpPTok.className = "mono-cell";
  cmpDiffTok.className = "";

  cmpBTok.textContent = formatUsedTokens(b.state);
  cmpPTok.textContent = formatUsedTokens(p.state);

  if (hasLeak) {
    cmpBTok.classList.add("cell-danger");
    cmpDiffTok.textContent = "Token #2 tercatat ulang karena catatan sebelumnya sempat hilang saat rollback";
    cmpDiffTok.className = "cell-danger";
  } else if (isCompromised && p.state.version < p.trusted_counter.version) {
    cmpBTok.classList.add("cell-warn");
    cmpPTok.classList.add("cell-danger");
    cmpDiffTok.textContent = "Catatan Token #2 terhapus dari memori biasa, tetapi Penghitung Terlindungi tetap ingat Versi " + p.trusted_counter.version;
    cmpDiffTok.className = "cell-danger";
  } else if ((b.state.ledger || []).length === 0) {
    cmpDiffTok.textContent = "Menunggu pengisian token pertama";
  } else {
    cmpDiffTok.textContent = "Kedua meteran mencatat token yang sudah dipakai";
  }

  // 3. Total Dispensed Electricity
  const cmpBDisp = document.getElementById("cmp-basic-dispensed");
  const cmpPDisp = document.getElementById("cmp-prot-dispensed");
  const cmpDiffDisp = document.getElementById("cmp-diff-dispensed");
  cmpBDisp.className = "mono-cell";
  cmpPDisp.className = "mono-cell";
  cmpDiffDisp.className = "";

  cmpBDisp.textContent = `${b.total_dispensed_credit} kWh`;
  cmpPDisp.textContent = `${p.total_dispensed_credit} kWh`;

  if (hasLeak) {
    const leak = b.total_dispensed_credit - p.total_dispensed_credit;
    cmpBDisp.classList.add("cell-danger");
    cmpPDisp.classList.add("cell-ok");
    cmpDiffDisp.textContent = `Meteran Biasa kebobolan +${leak} kWh gratis; Terlindungi aman (${p.total_dispensed_credit} kWh)`;
    cmpDiffDisp.className = "cell-danger";
  } else if (b.total_dispensed_credit === 0 && p.total_dispensed_credit === 0) {
    cmpDiffDisp.textContent = "Belum ada listrik disalurkan";
  } else {
    cmpDiffDisp.textContent = "Sama dan sesuai nominal token yang dibeli";
    cmpDiffDisp.className = "cell-ok";
  }

  // 4. Last Validation Result
  const cmpBLast = document.getElementById("cmp-basic-last");
  const cmpPLast = document.getElementById("cmp-prot-last");
  const cmpDiffLast = document.getElementById("cmp-diff-last");
  cmpBLast.className = "mono-cell";
  cmpPLast.className = "mono-cell";
  cmpDiffLast.className = "";

  cmpBLast.textContent = formatShortStatus(bRes, hasLeak);
  cmpPLast.textContent = formatShortStatus(pRes, false);

  if (!bRes && !pRes) {
    cmpDiffLast.textContent = "Klik Mulai Langkah 1 di atas";
  } else if (bRes && pRes && bRes.accepted && !pRes.accepted) {
    cmpBLast.classList.add("cell-danger");
    cmpPLast.classList.add("cell-ok");
    cmpDiffLast.textContent = "Meteran Biasa tertipu; Meteran Terlindungi berhasil memblokir serangan";
    cmpDiffLast.className = "cell-danger";
  } else if (bRes && pRes && bRes.accepted && pRes.accepted) {
    cmpBLast.classList.add("cell-ok");
    cmpPLast.classList.add("cell-ok");
    cmpDiffLast.textContent = "Kedua meteran menerima token sah";
    cmpDiffLast.className = "cell-ok";
  } else if (bRes && pRes && !bRes.accepted && !pRes.accepted) {
    cmpDiffLast.textContent = "Kedua meteran menolak token yang tidak valid";
  } else {
    cmpDiffLast.textContent = "Pengisian tunggal lewat keypad";
  }
}

/* ==================== RENDER FULL APPLICATION STATE ==================== */
function renderState(state) {
  document.getElementById("target-device-label").textContent = state.device_id;

  // Attacker Backup Pocket indicator
  const pocketEl = document.getElementById("attacker-pocket");
  const snapPill = document.getElementById("snapshot-pill");
  pocketEl.classList.remove("has-backup", "restored");
  if (rollbackEvent !== null) {
    pocketEl.classList.add("restored");
    snapPill.textContent = `Salinan v${rollbackEvent.to} ditimpakan balik (v${rollbackEvent.from} -> v${rollbackEvent.to})`;
  } else if (state.has_snapshot) {
    pocketEl.classList.add("has-backup");
    snapPill.textContent = `Salinan Penyerang: Memori Versi ${state.snapshot_version} tersimpan`;
  } else {
    snapPill.textContent = "Salinan Penyerang: Belum ada";
  }

  const b = state.basic;
  const p = state.protected;
  const bRes = b.last_result;
  const pRes = p.last_result;
  const isCompromised = p.integrity_status !== "ACCEPTED";
  const hasLeak = b.total_dispensed_credit > p.total_dispensed_credit;
  const isBasicRewoundNow = rollbackEvent !== null && b.state.version === rollbackEvent.to;
  const isProtRewoundNow = rollbackEvent !== null && p.state.version === rollbackEvent.to && p.state.version < p.trusted_counter.version;

  // ----- BASIC METER -----
  document.getElementById("basic-balance").textContent = Number(b.state.balance).toFixed(2);
  document.getElementById("basic-lcd-ctr").textContent = `TOKEN #${b.state.last_counter}`;
  document.getElementById("basic-lcd-ver").textContent = isBasicRewoundNow
    ? `MEMORI: v${rollbackEvent.from} -> v${b.state.version}!`
    : `MEMORI: v${b.state.version}`;
  document.getElementById("basic-lcd-hmac").textContent = bRes ? (bRes.hmac_verified ? "CEK: ASLI" : "CEK: PALSU") : "CEK: --";
  document.getElementById("basic-lcd-status").textContent = isBasicRewoundNow
    ? `MEMORI DIBALIKKAN: v${rollbackEvent.from} -> v${b.state.version}`
    : plainStatusLabel(bRes, hasLeak);

  const bLedHmac = document.getElementById("basic-led-hmac");
  const bLedRelay = document.getElementById("basic-led-relay");
  const bLedAlarm = document.getElementById("basic-led-alarm");
  bLedHmac.className = "led" + (bRes ? (bRes.hmac_verified ? " led-green on" : " led-red on") : "");
  bLedRelay.className = "led" + (b.total_dispensed_credit > 0 ? " led-green on" : "");
  bLedAlarm.className = "led" + (bRes && !bRes.accepted ? " led-amber on" : "");

  const bBadge = document.getElementById("basic-status-badge");
  const bDisp = document.getElementById("basic-dispensed-pill");
  const leakEl = document.getElementById("basic-leak-alert");
  bDisp.textContent = `Listrik Keluar: ${b.total_dispensed_credit} kWh`;

  if (hasLeak) {
    const extra = b.total_dispensed_credit - p.total_dispensed_credit;
    bBadge.textContent = `Bocor +${extra} kWh`;
    bBadge.className = "state-pill pill-danger";
    bDisp.classList.add("stat-danger");
    leakEl.classList.remove("hidden");
    document.getElementById("basic-leak-text").textContent =
      `KEBOBOLAN: Token #2 diterima 2 kali (+${extra} kWh listrik gratis lolos!)`;
  } else if (isBasicRewoundNow) {
    bBadge.textContent = `Memori Mundur v${b.state.version}`;
    bBadge.className = "state-pill pill-danger";
    bDisp.classList.remove("stat-danger");
    leakEl.classList.add("hidden");
  } else {
    bBadge.textContent = "Tanpa Lapis 2";
    bBadge.className = "state-pill pill-warn";
    bDisp.classList.remove("stat-danger");
    leakEl.classList.add("hidden");
  }

  const bChip = document.getElementById("basic-chip-flash");
  bChip.classList.toggle("chip-rewind", isBasicRewoundNow);
  document.getElementById("basic-chip-title").textContent = isBasicRewoundNow
    ? `Memori Biasa: v${rollbackEvent.from} -> v${b.state.version} (Mundur!)`
    : `Memori Biasa: Versi ${b.state.version}`;
  document.getElementById("basic-chip-meta").textContent = isBasicRewoundNow
    ? `Catatan Token #${rollbackEvent.from} terhapus!`
    : `Catatan: ${formatUsedTokens(b.state)}`;

  // ----- PROTECTED METER -----
  document.getElementById("prot-balance").textContent = Number(p.state.balance).toFixed(2);
  document.getElementById("prot-lcd-ctr").textContent = `TOKEN #${p.state.last_counter}`;
  document.getElementById("prot-lcd-ver").textContent = isCompromised
    ? `MEMORI v${p.state.version} != KUNCI v${p.trusted_counter.version}!`
    : `MEMORI v${p.state.version} / KUNCI v${p.trusted_counter.version}`;
  document.getElementById("prot-lcd-hmac").textContent = pRes ? (pRes.hmac_verified ? "CEK: ASLI" : "CEK: PALSU") : "CEK: --";

  const protLcd = document.getElementById("prot-lcd");
  const protBadge = document.getElementById("prot-status-badge");
  const protBlock = document.getElementById("prot-block-alert");
  const pLedHmac = document.getElementById("prot-led-hmac");
  const pLedSync = document.getElementById("prot-led-sync");
  const pLedAlarm = document.getElementById("prot-led-alarm");
  const bridge = document.getElementById("prot-sync-bridge");
  const syncSymbol = document.getElementById("prot-sync-symbol");
  const chipFlash = document.getElementById("prot-chip-flash");

  pLedHmac.className = "led" + (pRes ? (pRes.hmac_verified ? " led-green on" : " led-red on") : "");

  if (isCompromised) {
    protLcd.classList.add("lcd-alarm");
    protBadge.textContent = p.integrity_status === "ROLLBACK_DETECTED" ? "Rollback Diblokir" : "Manipulasi Diblokir";
    protBadge.className = "state-pill pill-danger";
    pLedSync.className = "led led-red on";
    pLedAlarm.className = "led led-red on blink";
    bridge.className = "sync-bridge mismatch";
    syncSymbol.textContent = "!=";
    chipFlash.classList.add("chip-stale");
    chipFlash.classList.toggle("chip-rewind", isProtRewoundNow);
    protBlock.classList.remove("hidden");
    document.getElementById("prot-block-text").textContent =
      p.integrity_status === "ROLLBACK_DETECTED"
        ? `DIBLOKIR LAPIS 2: Memori mundur ke v${p.state.version}, padahal Penghitung sudah v${p.trusted_counter.version}!`
        : "DIBLOKIR LAPIS 2: Isi memori diubah langsung dan tidak cocok dengan segel!";
    document.getElementById("prot-lcd-status").textContent =
      pRes && !pRes.accepted
        ? plainStatusLabel(pRes, false)
        : `ALARM! MEMORI DIBALIKKAN (v${p.state.version} < v${p.trusted_counter.version})`;
  } else {
    protLcd.classList.remove("lcd-alarm");
    protBadge.textContent = "Lapis 2 Aktif";
    protBadge.className = "state-pill pill-ok";
    pLedSync.className = "led led-green on";
    pLedAlarm.className = "led" + (pRes && !pRes.accepted ? " led-amber on" : "");
    bridge.className = "sync-bridge ok";
    syncSymbol.textContent = "=";
    chipFlash.classList.remove("chip-stale", "chip-rewind");
    protBlock.classList.add("hidden");
    document.getElementById("prot-lcd-status").textContent = pRes
      ? plainStatusLabel(pRes, false)
      : "AMAN - MEMORI SINKRON";
  }

  document.getElementById("prot-dispensed-pill").textContent = `Listrik Keluar: ${p.total_dispensed_credit} kWh`;
  document.getElementById("prot-chip-flash-title").textContent = isProtRewoundNow
    ? `Memori: v${rollbackEvent.from} -> v${p.state.version} (Mundur!)`
    : `Memori Biasa: Versi ${p.state.version}`;
  document.getElementById("prot-chip-flash-meta").textContent = isProtRewoundNow
    ? `Catatan #${rollbackEvent.from} terhapus`
    : `Catatan: ${formatUsedTokens(p.state)}`;
  document.getElementById("prot-chip-se-title").textContent = isProtRewoundNow
    ? `Penghitung: Tetap v${p.trusted_counter.version}!`
    : `Penghitung: Versi ${p.trusted_counter.version}`;
  document.getElementById("prot-chip-se-meta").textContent = isProtRewoundNow
    ? "Tidak ikut mundur!"
    : "Tidak bisa dibalikkan";

  renderComparison(state);

  if (!activeRecord && state.issued_tokens.length > 0) {
    updateReceipt(state.issued_tokens[0]);
  }

  renderHashChain(p);

  const logEl = document.getElementById("event-log");
  logEl.innerHTML = state.event_log
    .map(
      (ev) => `<div class="audit-row">
        <span class="audit-time">${ev.timestamp}</span>
        <span class="audit-tag">${ev.category}</span>
        <span>${ev.summary}</span>
      </div>`
    )
    .join("");

  if (window.lucide) {
    window.lucide.createIcons();
  }
}

function renderHashChain(protData) {
  const track = document.getElementById("hash-chain-visual");
  const note = document.getElementById("chain-summary-note");
  const ledger = protData.state.ledger || [];
  const broken = protData.integrity_status !== "ACCEPTED";

  note.textContent = broken
    ? `Status: ${protData.integrity_status} (Flash v${protData.state.version} vs SE v${protData.trusted_counter.version})`
    : `Terverifikasi dari Genesis (${ledger.length} transaksi, SE v${protData.trusted_counter.version})`;

  const blocks = [];
  const genesisHead = ledger.length > 0 ? ledger[0].prev_head : protData.state.state_head;
  blocks.push(`
    <div class="chain-block genesis">
      <div class="chain-block-title"><span>GENESIS (v0)</span><span>INIT</span></div>
      <div class="chain-hash">head_0: ${shortHash(genesisHead)}</div>
    </div>
  `);

  ledger.forEach((entry) => {
    blocks.push(`<i data-lucide="arrow-right" class="chain-arrow"></i>`);
    blocks.push(`
      <div class="chain-block ${broken ? "broken" : ""}">
        <div class="chain-block-title"><span>Block v${entry.version} (ctr #${entry.counter})</span><span>+${entry.credit} kWh</span></div>
        <div>Token: <code>${entry.token_id}</code></div>
        <div>Saldo: <strong>${entry.balance_after} kWh</strong></div>
        <div class="chain-hash">prev: ${shortHash(entry.prev_head)}</div>
        <div class="chain-hash">head: ${shortHash(entry.state_head)}</div>
      </div>
    `);
  });

  if (broken && protData.state.version < protData.trusted_counter.version) {
    blocks.push(`<i data-lucide="shield-alert" class="chain-arrow" style="color:#bf2626"></i>`);
    blocks.push(`
      <div class="chain-block broken">
        <div class="chain-block-title"><span>TRUSTED COUNTER</span><span>v${protData.trusted_counter.version}</span></div>
        <div><strong>ROLLBACK TERDETEKSI</strong></div>
        <div class="chain-hash">Expected: ${shortHash(protData.trusted_counter.state_head)}</div>
      </div>
    `);
  }

  track.innerHTML = blocks.join("");
}

/* ==================== TAB SWITCHING ==================== */
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.dataset.tab;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b === btn);
      b.setAttribute("aria-selected", b === btn ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${target}`);
    });
    if (target === "pengujian" && !securityChart) {
      loadSavedBenchmarks();
    }
  });
});

/* ==================== RESET HELPER ==================== */
async function resetSimulation(silent = false) {
  const state = await api("/api/reset", "POST");
  demoToken2 = null;
  currentStep = 0;
  rollbackEvent = null;
  updateReceipt(null);
  keypadBuffers.basic = "";
  keypadBuffers.protected = "";
  renderKeypadDisplay("basic");
  renderKeypadDisplay("protected");
  updateStepControls();
  renderState(state);
  if (!silent) {
    setGuide(
      "Siap Memulai Simulasi (0 / 5)",
      "Simulasi direset ke awal (0.00 kWh, Versi 0). Klik <strong>Mulai Langkah 1</strong> untuk memulai skenario serangan rollback langkah demi langkah.",
      "neutral"
    );
  }
}

/* ==================== STEP-BY-STEP ROLLBACK SIMULATION ==================== */
async function executeStep(stepNum) {
  if (stepNum === 1) {
    if (currentStep >= 1) {
      await resetSimulation(true);
    }
    const issued = await api("/api/tokens/issue", "POST", { credit: 100, device_id: "METER-001", memo: "Token #1" });
    updateReceipt(issued.issued);
    keypadBuffers.basic = issued.issued.meter_code.replace(/-/g, "");
    keypadBuffers.protected = issued.issued.meter_code.replace(/-/g, "");
    renderKeypadDisplay("basic");
    renderKeypadDisplay("protected");
    const res = await api("/api/tokens/redeem", "POST", { token: issued.issued.token });
    flashLcd("basic-lcd");
    flashLcd("prot-lcd");
    beepSuccess();
    currentStep = 1;
    rollbackEvent = null;
    updateStepControls();
    renderState(res.state);
    setGuide(
      "Langkah 1 / 5 - Pengisian Normal: Token #1 (+100 kWh)",
      "Token #1 masuk ke kedua meteran secara normal. Saldo menjadi <strong>100 kWh</strong> dan memori keduanya naik dari <strong>Versi 0 ke Versi 1</strong> (mencatat Token #1 sudah terpakai).",
      "success"
    );
    return;
  }

  if (stepNum === 2) {
    if (currentStep < 1) {
      setGuide("Urutan Langkah", "Jalankan <strong>Langkah 1</strong> terlebih dahulu agar meteran berada di Versi 1 sebelum disalin.", "info");
      return;
    }
    const state = await api("/api/snapshot/take", "POST");
    beepKey();
    currentStep = 2;
    rollbackEvent = null;
    updateStepControls();
    renderState(state);
    setGuide(
      "Langkah 2 / 5 - Penyerang Menyalin Memori (Versi 1)",
      `Penyerang diam-diam menyimpan salinan isi memori biasa saat masih <strong>Versi ${state.snapshot_version}</strong> (di salinan ini baru tercatat Token #1, belum ada Token #2).`,
      "info"
    );
    return;
  }

  if (stepNum === 3) {
    if (currentStep < 2) {
      setGuide("Urutan Langkah", "Jalankan <strong>Langkah 1 dan 2</strong> terlebih dahulu agar penyerang punya salinan memori Versi 1.", "info");
      return;
    }
    const issued = await api("/api/tokens/issue", "POST", { credit: 125, device_id: "METER-001", memo: "Token #2" });
    demoToken2 = issued.issued;
    updateReceipt(issued.issued);
    keypadBuffers.basic = issued.issued.meter_code.replace(/-/g, "");
    keypadBuffers.protected = issued.issued.meter_code.replace(/-/g, "");
    renderKeypadDisplay("basic");
    renderKeypadDisplay("protected");
    const res = await api("/api/tokens/redeem", "POST", { token: issued.issued.token });
    flashLcd("basic-lcd");
    flashLcd("prot-lcd");
    beepSuccess();
    currentStep = 3;
    rollbackEvent = null;
    updateStepControls();
    renderState(res.state);
    setGuide(
      "Langkah 3 / 5 - Pengisian Normal: Token #2 (+125 kWh)",
      "Token #2 masuk dan listrik +125 kWh keluar (total sah <strong>225 kWh</strong>). Kedua meteran naik ke <strong>Versi 2</strong> dan mencatat Token #2 sudah terpakai. Pada Meteran Terlindungi, <strong>Penghitung Anti-Mundur</strong> ikut naik ke Versi 2.",
      "success"
    );
    return;
  }

  if (stepNum === 4) {
    if (currentStep < 3) {
      setGuide("Urutan Langkah", "Jalankan <strong>Langkah 1 sampai 3</strong> terlebih dahulu agar meteran berada di Versi 2 sebelum dibalikkan.", "info");
      return;
    }
    const beforeState = await api("/api/state");
    const prevVer = beforeState.basic.state.version;
    const state = await api("/api/snapshot/restore", "POST");
    rollbackEvent = { from: prevVer, to: state.basic.state.version };
    flashLcd("basic-lcd");
    flashLcd("prot-lcd");
    beepAlarm();
    currentStep = 4;
    updateStepControls();
    renderState(state);
    setGuide(
      `Langkah 4 / 5 - Penyerang Membalikkan Memori (v${prevVer} -> v${state.basic.state.version})`,
      `Lihat di kedua meteran: memori biasa mundur <strong>Versi ${prevVer} ke Versi ${state.basic.state.version}</strong> sehingga catatan Token #2 terhapus! <strong>Meteran Biasa tidak sadar</strong>, tetapi di <strong>Meteran Terlindungi</strong>, Penghitung Anti-Mundur tetap di <strong>Versi ${state.protected.trusted_counter.version}</strong> (<code>v${state.protected.state.version} != v${state.protected.trusted_counter.version}</code>) sehingga ALARM langsung menyala.`,
      "danger"
    );
    return;
  }

  if (stepNum === 5) {
    if (currentStep < 4 || !demoToken2) {
      setGuide("Urutan Langkah", "Jalankan <strong>Langkah 4 (Balikkan Memori)</strong> terlebih dahulu sebelum mencoba memakai ulang Token #2.", "info");
      return;
    }
    const res = await api("/api/tokens/redeem", "POST", { token: demoToken2.token });
    flashLcd("basic-lcd");
    flashLcd("prot-lcd");
    beepAlarm();
    currentStep = 5;
    updateStepControls();
    renderState(res.state);
    setGuide(
      "Langkah 5 / 5 - Penyerang Memakai Ulang Token #2 (+125 kWh)",
      `<strong>Meteran Biasa TERTIPU</strong> karena mengira Token #2 belum pernah dipakai, lalu mengeluarkan +125 kWh gratis lagi (total <strong>${res.state.basic.total_dispensed_credit} kWh</strong> dari 225 kWh yang dibeli). <strong>Meteran Terlindungi MEMBLOKIR</strong> karena Lapis 2 mendeteksi memori dibalikkan (total tetap <strong>${res.state.protected.total_dispensed_credit} kWh</strong>).`,
      "danger"
    );
  }
}

document.getElementById("btn-next-step").addEventListener("click", async () => {
  if (demoRunning) return;
  try {
    if (currentStep >= 5) {
      await resetSimulation(false);
    } else {
      await executeStep(currentStep + 1);
    }
  } catch (err) {
    beepAlarm();
    setGuide("Terjadi Kesalahan", err.message, "danger");
  }
});

document.getElementById("btn-auto-demo").addEventListener("click", async () => {
  if (demoRunning) return;
  demoRunning = true;
  const btnAuto = document.getElementById("btn-auto-demo");
  const btnNext = document.getElementById("btn-next-step");
  btnAuto.disabled = true;
  btnNext.disabled = true;
  try {
    await resetSimulation(true);
    for (let step = 1; step <= 5; step++) {
      await executeStep(step);
      if (step < 5) await sleep(2200);
    }
  } catch (err) {
    setGuide("Demo Gagal", err.message, "danger");
  } finally {
    demoRunning = false;
    btnAuto.disabled = false;
    btnNext.disabled = false;
  }
});

for (let i = 1; i <= 5; i++) {
  document.getElementById(`step-btn-${i}`).addEventListener("click", async () => {
    if (demoRunning) return;
    try {
      await executeStep(i);
    } catch (err) {
      beepAlarm();
      setGuide(`Langkah ${i} Gagal`, err.message, "danger");
    }
  });
}

/* ==================== PHYSICAL KEYPAD HANDLERS ==================== */
document.querySelectorAll(".keypad-grid").forEach((grid) => {
  const meter = grid.dataset.meter;
  grid.querySelectorAll(".kbtn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const key = btn.dataset.key;
      if (key === "CLR") {
        beepKey();
        keypadBuffers[meter] = "";
        renderKeypadDisplay(meter);
        return;
      }
      if (key === "ENT") {
        const code = keypadBuffers[meter];
        if (!code && !activeRecord) {
          beepAlarm();
          setGuide("Keypad Kosong", "Buka <strong>Mode Coba Manual</strong> di bawah untuk membuat kode token atau klik <strong>Muat ke Keypad</strong>.", "info");
          return;
        }
        try {
          const payload = code
            ? { target: meter, meter_code: code }
            : { target: meter, token: activeRecord.token };
          const res = await api("/api/tokens/redeem-one", "POST", payload);
          flashLcd(meter === "basic" ? "basic-lcd" : "prot-lcd");
          if (res.result.accepted) beepSuccess();
          else beepAlarm();
          keypadBuffers[meter] = "";
          renderKeypadDisplay(meter);
          renderState(res.state);
          const meterLabel = meter === "basic" ? "Meteran Biasa" : "Meteran Terlindungi";
          setGuide(
            `Input Keypad - ${meterLabel}`,
            `${plainStatusLabel(res.result, false)}.`,
            res.result.accepted ? "success" : "danger"
          );
        } catch (err) {
          beepAlarm();
          setGuide("Gagal Memproses Keypad", err.message, "danger");
        }
        return;
      }
      if (keypadBuffers[meter].length < 20) {
        beepKey();
        keypadBuffers[meter] += key;
        renderKeypadDisplay(meter);
      }
    });
  });
});

/* ==================== MANUAL TOKEN CONTROLS ==================== */
document.querySelectorAll(".seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("input-credit").value = btn.dataset.nominal;
  });
});

document.getElementById("btn-issue-only").addEventListener("click", async () => {
  const credit = parseInt(document.getElementById("input-credit").value, 10) || 100;
  const out = await api("/api/tokens/issue", "POST", { credit, device_id: "METER-001", memo: "Struk manual" });
  beepKey();
  updateReceipt(out.issued);
  renderState(out.state);
  setGuide("Kode Token Dibuat", `Kode <code>${out.issued.meter_code}</code> (+${credit} kWh) siap dikirim atau dimuat ke keypad.`, "info");
});

document.getElementById("btn-issue-redeem").addEventListener("click", async () => {
  const credit = parseInt(document.getElementById("input-credit").value, 10) || 100;
  const issued = await api("/api/tokens/issue", "POST", { credit, device_id: "METER-001", memo: "Isi langsung" });
  updateReceipt(issued.issued);
  const res = await api("/api/tokens/redeem", "POST", { token: issued.issued.token });
  flashLcd("basic-lcd");
  flashLcd("prot-lcd");
  if (res.protected.accepted) beepSuccess();
  else beepAlarm();
  renderState(res.state);
  setGuide(
    `Pengisian Manual (+${credit} kWh)`,
    `Meteran Biasa: <strong>${formatShortStatus(res.basic)}</strong> | Meteran Terlindungi: <strong>${formatShortStatus(res.protected)}</strong>.`,
    res.protected.accepted ? "success" : "danger"
  );
});

document.getElementById("btn-redeem-receipt").addEventListener("click", async () => {
  if (!activeRecord) return;
  const res = await api("/api/tokens/redeem", "POST", { token: activeRecord.token });
  flashLcd("basic-lcd");
  flashLcd("prot-lcd");
  if (res.protected.accepted) beepSuccess();
  else beepAlarm();
  renderState(res.state);
  setGuide(
    "Kirim Ulang Kode Token",
    `Meteran Biasa: <strong>${formatShortStatus(res.basic)}</strong> | Meteran Terlindungi: <strong>${formatShortStatus(res.protected)}</strong>.`,
    res.basic.accepted !== res.protected.accepted ? "danger" : res.protected.accepted ? "success" : "info"
  );
});

document.getElementById("btn-load-keypad").addEventListener("click", () => {
  if (!activeRecord) return;
  beepKey();
  const digits = activeRecord.meter_code.replace(/-/g, "");
  keypadBuffers.basic = digits;
  keypadBuffers.protected = digits;
  renderKeypadDisplay("basic");
  renderKeypadDisplay("protected");
  setGuide("Kode Dimuat ke Keypad", "Tekan tombol hijau <strong>ENTER</strong> pada masing-masing meteran untuk memasukkannya.", "info");
});

/* ==================== EXTRA SECURITY TESTS ==================== */
document.getElementById("btn-atk-replay").addEventListener("click", async () => {
  if (!activeRecord) {
    const issued = await api("/api/tokens/issue", "POST", { credit: 100, device_id: "METER-001", memo: "uji-replay" });
    updateReceipt(issued.issued);
    await api("/api/tokens/redeem", "POST", { token: issued.issued.token });
  }
  const res = await api("/api/tokens/redeem", "POST", { token: activeRecord.token });
  beepAlarm();
  renderState(res.state);
  setGuide(
    "Uji Pakai Ulang Tanpa Rollback",
    "Jika memori tidak dibalikkan, <strong>kedua meteran sama-sama menolak</strong> token yang sudah pernah dipakai (Lapis 1 masih bekerja).",
    "info"
  );
});

document.getElementById("btn-atk-tamper").addEventListener("click", async () => {
  if (!activeRecord) {
    const issued = await api("/api/tokens/issue", "POST", { credit: 100, device_id: "METER-001", memo: "uji-tamper" });
    updateReceipt(issued.issued);
  }
  const res = await api("/api/tokens/tamper-and-redeem", "POST", { token: activeRecord.token, target: "ciphertext" });
  beepAlarm();
  renderState(res.state);
  setGuide(
    "Uji Ubah Isi Token",
    "Isi token diubah sebelum dimasukkan. <strong>Kedua meteran langsung menolak</strong> karena tanda tangan keasliannya rusak.",
    "info"
  );
});

document.getElementById("btn-atk-wrong-device").addEventListener("click", async () => {
  const res = await api("/api/demo/wrong-device", "POST");
  beepAlarm();
  renderState(res.state);
  setGuide(
    "Uji Token Meteran Lain",
    "Token ini ditujukan untuk meteran lain (<code>METER-OTHER-999</code>), sehingga <strong>kedua meteran menolaknya</strong>.",
    "info"
  );
});

document.getElementById("btn-atk-wrong-key").addEventListener("click", async () => {
  const res = await api("/api/demo/wrong-key", "POST");
  beepAlarm();
  renderState(res.state);
  setGuide(
    "Uji Token Palsu",
    "Token dibuat oleh pihak tanpa kunci resmi. <strong>Kedua meteran langsung menolaknya</strong>.",
    "info"
  );
});

document.getElementById("btn-atk-state-tamper").addEventListener("click", async () => {
  const res = await api("/api/demo/state-tamper", "POST");
  beepAlarm();
  renderState(res.state);
  setGuide(
    "Uji Edit Saldo Langsung di Memori (+5000 kWh)",
    "Saldo di file memori dinaikkan paksa +5000 kWh. <strong>Meteran Biasa tidak sadar</strong> dan tetap berjalan, sedangkan <strong>Meteran Terlindungi langsung memblokir</strong> karena segel riwayat transaksi rusak.",
    "danger"
  );
});

document.getElementById("btn-atk-crash").addEventListener("click", async () => {
  const res = await api("/api/demo/mid-commit-crash", "POST");
  beepSuccess();
  renderState(res.state);
  setGuide(
    "Uji Simulasi Mati Listrik Saat Penyimpanan",
    "Daya diputus saat transaksi baru setengah tersimpan. Saat menyala kembali, <strong>Meteran Terlindungi otomatis menyelaraskan memori</strong>, menolak pemakaian ulang token terputus, dan tetap menerima token berikutnya dengan normal.",
    "success"
  );
});

/* ==================== RESET & SOUND TOGGLE ==================== */
document.getElementById("btn-reset").addEventListener("click", () => {
  if (!demoRunning) resetSimulation(false);
});

document.getElementById("btn-sound").addEventListener("click", () => {
  soundEnabled = !soundEnabled;
  document.getElementById("sound-label").textContent = soundEnabled ? "Suara" : "Bisu";
  const icon = document.getElementById("sound-icon");
  icon.setAttribute("data-lucide", soundEnabled ? "volume-2" : "volume-x");
  if (window.lucide) window.lucide.createIcons();
});

/* ==================== TAB 3: CHART.JS BENCHMARKS ==================== */
function renderBenchmarkData(data) {
  const env = data.environment;
  document.getElementById("bench-env-desc").textContent =
    `${env.platform} | Python ${env.python_version} | cryptography ${env.cryptography_version} | ${env.timestamp_utc.slice(0, 19).replace("T", " ")} UTC`;

  const scenBody = document.querySelector("#tbl-scenarios tbody");
  scenBody.innerHTML = Object.entries(data.security_scenarios)
    .map(([key, sc]) => {
      const id = key.split("_")[0];
      const bVal = sc.basic_accepted ?? sc.basic_detected ?? sc.basic_ok ?? "-";
      const pVal = sc.protected_accepted ?? sc.protected_detected ?? sc.protected_ok ?? "-";
      return `<tr>
        <td><code>${id}</code></td>
        <td>${sc.name}</td>
        <td class="mono-cell">${bVal}/${sc.trials}</td>
        <td class="mono-cell">${pVal}/${sc.trials}</td>
        <td class="${sc.passed ? "cell-ok" : "cell-danger"}">${sc.passed ? "PASS" : "CHECK"}</td>
      </tr>`;
    })
    .join("");

  const b = data.performance_100tx.basic;
  const p = data.performance_100tx.protected;
  const rows = [
    ["Mean latensi (fsync)", `${b.mean_latency_ms.toFixed(2)} ms`, `${p.mean_latency_ms.toFixed(2)} ms`],
    ["Median / p95 latensi", `${b.median_latency_ms.toFixed(2)} / ${b.p95_latency_ms.toFixed(2)} ms`, `${p.median_latency_ms.toFixed(2)} / ${p.p95_latency_ms.toFixed(2)} ms`],
    ["Throughput", `${b.throughput_tx_per_s} tx/s`, `${p.throughput_tx_per_s} tx/s`],
    ["False positive rate", `${b.false_positive_rate_pct}%`, `${p.false_positive_rate_pct}%`],
    ["tracemalloc peak", `${b.tracemalloc_peak_mb.toFixed(3)} MB`, `${p.tracemalloc_peak_mb.toFixed(3)} MB`],
    ["Storage setelah 100 tx", `${b.storage_total_bytes.toLocaleString()} B`, `${p.storage_total_bytes.toLocaleString()} B`],
    ["Storage per transaksi", `${b.storage_per_tx_bytes} B`, `${p.storage_per_tx_bytes} B`],
    ["Durable writes / tx", `${b.durable_writes_per_tx}`, `${p.durable_writes_per_tx}`],
  ];
  document.querySelector("#tbl-perf tbody").innerHTML = rows
    .map((r) => `<tr><td>${r[0]}</td><td class="mono-cell">${r[1]}</td><td class="mono-cell">${r[2]}</td></tr>`)
    .join("");

  if (!window.Chart) return;

  const sc = data.security_scenarios;
  const t08Basic = (sc.T08_local_state_tampering.basic_detected / sc.T08_local_state_tampering.trials) * 100;
  const t08Prot = (sc.T08_local_state_tampering.protected_detected / sc.T08_local_state_tampering.trials) * 100;

  if (securityChart) securityChart.destroy();
  securityChart = new Chart(document.getElementById("chart-security"), {
    type: "bar",
    data: {
      labels: ["T06 Replay Pasca-Rollback (RAR %)", "T07 Deteksi Rollback (RDR %)", "T08 Deteksi Tamper Flash (%)"],
      datasets: [
        {
          label: "Basic",
          data: [sc.T06_replay_after_rollback.basic_rar_pct, sc.T07_rollback_detection.basic_rdr_pct, t08Basic],
          backgroundColor: "#b4650e",
          borderRadius: 4,
        },
        {
          label: "Protected",
          data: [sc.T06_replay_after_rollback.protected_rar_pct, sc.T07_rollback_detection.protected_rdr_pct, t08Prot],
          backgroundColor: "#147a4b",
          borderRadius: 4,
        },
      ],
    },
    options: {
      responsive: true,
      scales: { y: { beginAtZero: true, max: 110, ticks: { callback: (v) => `${v}%` } } },
    },
  });

  const scaling = data.payload_scaling || [];
  if (latencyChart) latencyChart.destroy();
  latencyChart = new Chart(document.getElementById("chart-latency"), {
    type: "line",
    data: {
      labels: scaling.map((r) => `${r.memo_size_bytes} B`),
      datasets: [
        {
          label: "Basic (1 durable write)",
          data: scaling.map((r) => r.basic_mean_ms),
          borderColor: "#b4650e",
          backgroundColor: "#b4650e",
          tension: 0.2,
          borderWidth: 2,
        },
        {
          label: "Protected (2 durable writes + hash chain)",
          data: scaling.map((r) => r.protected_mean_ms),
          borderColor: "#147a4b",
          backgroundColor: "#147a4b",
          tension: 0.2,
          borderWidth: 2,
        },
      ],
    },
    options: {
      responsive: true,
      scales: { y: { beginAtZero: true, title: { display: true, text: "Mean Latency (ms)" } } },
    },
  });
}

async function loadSavedBenchmarks() {
  try {
    const out = await api("/api/experiments/latest");
    if (out.available && out.data) {
      renderBenchmarkData(out.data);
    } else {
      document.getElementById("bench-env-desc").textContent =
        "Belum ada data tersimpan. Klik Jalankan Benchmark Live.";
    }
  } catch (err) {
    document.getElementById("bench-env-desc").textContent = `Gagal memuat benchmark: ${err.message}`;
  }
}

document.getElementById("btn-run-experiments").addEventListener("click", async () => {
  const btn = document.getElementById("btn-run-experiments");
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader"></i><span>Menjalankan...</span>`;
  if (window.lucide) window.lucide.createIcons();
  try {
    const data = await api("/api/experiments/run", "POST", { scenario_trials: 20, perf_tokens: 100 });
    renderBenchmarkData(data);
  } catch (err) {
    document.getElementById("bench-env-desc").textContent = `Benchmark error: ${err.message}`;
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="play"></i><span>Jalankan Benchmark Live</span>`;
    if (window.lucide) window.lucide.createIcons();
  }
});

/* ==================== INITIALIZE ==================== */
(async function init() {
  updateStepControls();
  const state = await api("/api/state");
  renderState(state);
})();
