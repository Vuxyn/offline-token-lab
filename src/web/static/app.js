/* Minimal Single-Meter Interactive Controller */

let activeMode = "basic"; // "basic" | "protected"
let latestState = null;
let audioCtx = null;

const DRAIN_KWH_PER_SEC = 1.5;
const DRAIN_INTERVAL_MS = 100;
const DRAIN_STEP = (DRAIN_KWH_PER_SEC * DRAIN_INTERVAL_MS) / 1000;

const keypadBuffers = {
  basic: "",
  protected: "",
};

const displayBalances = {
  basic: 0,
  protected: 0,
};

const statusOverrides = {
  basic: null,
  protected: null,
};

function playTone(freq = 1750, durationMs = 55, gainVal = 0.04) {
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
    // AudioContext may require a user gesture first
  }
}

function beepKey() {
  playTone(1900, 35, 0.03);
}

function beepSuccess() {
  playTone(2100, 65, 0.04);
  setTimeout(() => playTone(2600, 95, 0.04), 85);
}

function beepAlarm() {
  playTone(720, 120, 0.05);
  setTimeout(() => playTone(540, 180, 0.05), 140);
}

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

function formatDigits(raw) {
  const digits = raw.replace(/\D/g, "").slice(0, 20);
  return digits.replace(/(.{4})(?=.)/g, "$1-");
}

function flashLcd() {
  const lcd = document.getElementById("lcd-screen");
  lcd.classList.add("lcd-flash");
  setTimeout(() => lcd.classList.remove("lcd-flash"), 200);
}

function statusTextFromResult(res) {
  if (!res) return "MENUNGGU TOKEN";
  switch (res.status) {
    case "ACCEPTED":
      return `DITERIMA (+${res.credit} kWh)`;
    case "REPLAY_DETECTED":
      return "DITOLAK - TOKEN SUDAH DIPAKAI";
    case "STALE_COUNTER":
      return "DITOLAK - URUTAN TOKEN LAMA";
    case "HMAC_INVALID":
      return "DITOLAK - TOKEN TIDAK VALID";
    case "DECRYPTION_FAILED":
      return "DITOLAK - ISI TOKEN RUSAK";
    case "WRONG_DEVICE":
      return "DITOLAK - SALAH METERAN";
    case "INVALID_FORMAT":
      return "DITOLAK - FORMAT TOKEN SALAH";
    case "ROLLBACK_DETECTED":
      return "DIBLOKIR - ROLLBACK TERDETEKSI!";
    case "STATE_TAMPERED":
      return "DIBLOKIR - MEMORI DIMANIPULASI!";
    default:
      return res.status;
  }
}

function renderEntry() {
  const entryEl = document.getElementById("lcd-entry");
  const buf = keypadBuffers[activeMode];
  if (buf) {
    entryEl.textContent = formatDigits(buf);
    entryEl.classList.add("has-token");
  } else {
    entryEl.textContent = "SIAP - MASUKKAN TOKEN";
    entryEl.classList.remove("has-token");
  }
}

function render() {
  if (!latestState) return;

  const isProt = activeMode === "protected";
  const meter = isProt ? latestState.protected : latestState.basic;
  const res = meter.last_result;
  const isCompromised = isProt && meter.integrity_status !== "ACCEPTED";

  document.getElementById("device-id").textContent = latestState.device_id;

  const chassis = document.getElementById("meter-chassis");
  chassis.classList.toggle("mode-protected", isProt);

  document.getElementById("mode-basic").classList.toggle("active", !isProt);
  document.getElementById("mode-protected").classList.toggle("active", isProt);

  // LCD meta & balance
  const verEl = document.getElementById("lcd-ver");
  if (isProt) {
    const seVer = meter.trusted_counter.version;
    verEl.textContent = isCompromised
      ? `MEMORI v${meter.state.version} != SE v${seVer}`
      : `MEMORI v${meter.state.version} / SE v${seVer}`;
  } else {
    verEl.textContent = `MEMORI: v${meter.state.version}`;
  }

  document.getElementById("lcd-dispensed").textContent = `KELUAR: ${meter.total_dispensed_credit} kWh`;
  document.getElementById("lcd-balance").textContent = Number(displayBalances[activeMode]).toFixed(2);

  renderEntry();

  // Status line & alarm state
  const lcd = document.getElementById("lcd-screen");
  const statusEl = document.getElementById("lcd-status");
  const override = statusOverrides[activeMode];
  statusEl.textContent = override || statusTextFromResult(res);

  const showAlarm = isCompromised || (res && !res.accepted && !override);
  lcd.classList.toggle("lcd-alarm", Boolean(showAlarm));

  // LEDs
  const ledToken = document.getElementById("led-token");
  const ledSync = document.getElementById("led-sync");
  const ledSyncLabel = document.getElementById("led-sync-label");
  const ledAlarm = document.getElementById("led-alarm");

  ledToken.className = "led" + (res ? (res.hmac_verified ? " led-green on" : " led-red on") : "");
  ledSyncLabel.textContent = isProt ? "SINKRON" : "LISTRIK";

  if (isProt) {
    ledSync.className = isCompromised ? "led led-red on" : "led led-green on";
  } else {
    ledSync.className = displayBalances.basic > 0 ? "led led-green on" : "led";
  }

  if (isCompromised) {
    ledAlarm.className = "led led-red on blink";
  } else if (res && !res.accepted) {
    ledAlarm.className = "led led-amber on";
  } else {
    ledAlarm.className = "led";
  }

  // Rollback button state
  document.getElementById("btn-rollback").disabled = !meter.can_rollback;
}

async function handleGenerateToken() {
  try {
    const data = await api("/api/tokens/issue", "POST", {
      credit: 100,
      device_id: latestState ? latestState.device_id : "METER-001",
      memo: "Token +100 kWh",
    });
    latestState = data.state;
    keypadBuffers[activeMode] = data.issued.meter_code.replace(/-/g, "");
    statusOverrides[activeMode] = "TOKEN SIAP (+100 kWh) - TEKAN ENTER";
    beepKey();
    flashLcd();
    render();
  } catch (err) {
    beepAlarm();
    statusOverrides[activeMode] = err.message;
    render();
  }
}

async function handleRollback() {
  try {
    const data = await api("/api/meter/rollback", "POST", { target: activeMode });
    latestState = data.state;
    const meter = activeMode === "protected" ? latestState.protected : latestState.basic;
    displayBalances[activeMode] = Number(meter.state.balance);
    if (data.replay_meter_code) {
      keypadBuffers[activeMode] = data.replay_meter_code.replace(/-/g, "");
    }
    statusOverrides[activeMode] = `ROLLBACK v${data.from_version} -> v${data.to_version} - TEKAN ENTER`;
    beepAlarm();
    flashLcd();
    render();
  } catch (err) {
    beepAlarm();
    statusOverrides[activeMode] = err.message;
    render();
  }
}

async function handleEnter() {
  const code = keypadBuffers[activeMode];
  if (!code) {
    beepAlarm();
    statusOverrides[activeMode] = "KLIK GENERATE TOKEN DULU";
    render();
    return;
  }

  try {
    const data = await api("/api/tokens/redeem-one", "POST", {
      target: activeMode,
      meter_code: code,
    });
    latestState = data.state;
    keypadBuffers[activeMode] = "";
    statusOverrides[activeMode] = null;
    flashLcd();
    if (data.result.accepted) {
      displayBalances[activeMode] = Number(
        (displayBalances[activeMode] + Number(data.result.credit || 0)).toFixed(2)
      );
      beepSuccess();
    } else {
      beepAlarm();
    }
    render();
  } catch (err) {
    beepAlarm();
    statusOverrides[activeMode] = err.message;
    render();
  }
}

async function handleReset() {
  latestState = await api("/api/reset", "POST");
  keypadBuffers.basic = "";
  keypadBuffers.protected = "";
  displayBalances.basic = 0;
  displayBalances.protected = 0;
  statusOverrides.basic = null;
  statusOverrides.protected = null;
  beepKey();
  render();
}

// Simulated live electricity usage (in-memory display only, zero disk writes)
setInterval(() => {
  if (!latestState) return;
  const isProt = activeMode === "protected";
  const isCompromised = isProt && latestState.protected.integrity_status !== "ACCEPTED";
  if (isCompromised) return;

  if (displayBalances[activeMode] > 0) {
    const nextVal = Math.max(0, Number((displayBalances[activeMode] - DRAIN_STEP).toFixed(2)));
    displayBalances[activeMode] = nextVal;
    document.getElementById("lcd-balance").textContent = nextVal.toFixed(2);
    if (nextVal === 0) {
      if (!isProt) {
        document.getElementById("led-sync").className = "led";
      }
      if (!keypadBuffers[activeMode] && !statusOverrides[activeMode]) {
        document.getElementById("lcd-status").textContent = "SALDO HABIS - ISI TOKEN";
      }
    }
  }
}, DRAIN_INTERVAL_MS);

// Mode switcher
document.querySelectorAll(".mode-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    activeMode = btn.dataset.mode;
    beepKey();
    render();
  });
});

// Keypad clicks
document.querySelectorAll("#keypad .kbtn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const key = btn.dataset.key;
    if (key === "CLR") {
      beepKey();
      keypadBuffers[activeMode] = "";
      statusOverrides[activeMode] = null;
      render();
      return;
    }
    if (key === "ENT") {
      await handleEnter();
      return;
    }
    if (keypadBuffers[activeMode].length < 20) {
      beepKey();
      keypadBuffers[activeMode] += key;
      statusOverrides[activeMode] = null;
      renderEntry();
    }
  });
});

// Physical keyboard support
document.addEventListener("keydown", async (ev) => {
  if (ev.key >= "0" && ev.key <= "9") {
    if (keypadBuffers[activeMode].length < 20) {
      beepKey();
      keypadBuffers[activeMode] += ev.key;
      statusOverrides[activeMode] = null;
      renderEntry();
    }
  } else if (ev.key === "Backspace") {
    if (keypadBuffers[activeMode].length > 0) {
      beepKey();
      keypadBuffers[activeMode] = keypadBuffers[activeMode].slice(0, -1);
      renderEntry();
    }
  } else if (ev.key === "Escape") {
    beepKey();
    keypadBuffers[activeMode] = "";
    statusOverrides[activeMode] = null;
    render();
  } else if (ev.key === "Enter") {
    ev.preventDefault();
    await handleEnter();
  }
});

// Main 2 action buttons + reset
document.getElementById("btn-generate").addEventListener("click", handleGenerateToken);
document.getElementById("btn-rollback").addEventListener("click", handleRollback);
document.getElementById("btn-reset").addEventListener("click", handleReset);

// Initialize
(async () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }
  try {
    latestState = await api("/api/state");
    displayBalances.basic = Number(latestState.basic.state.balance);
    displayBalances.protected = Number(latestState.protected.state.balance);
    render();
  } catch (err) {
    document.getElementById("lcd-status").textContent = `ERROR: ${err.message}`;
  }
})();
