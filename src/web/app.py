"""FastAPI application providing an interactive Prepaid Meter demo dashboard."""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config import DEFAULT_DEVICE_ID, KeyBundle, generate_ephemeral_keys
from src.issuer import TokenIssuer
from src.simulator import flip_hex_byte, run_full_experiment_suite
from src.validator import (
    BasicDeviceValidator,
    CommitCrashSimulatedError,
    ProtectedDeviceValidator,
)

STATIC_DIR = Path(__file__).parent / "static"
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SAVED_RESULTS_PATH = REPO_ROOT / "results" / "experiment_results.json"


def format_meter_code(token_id: str, hmac_hex: str) -> str:
    """Create a realistic 20-digit prepaid meter display code mapped to a token."""
    seed_int = int(hmac_hex[:18], 16)
    digits = f"{seed_int % (10**20):020d}"
    return "-".join(digits[i : i + 4] for i in range(0, 20, 4))


class IssueRequest(BaseModel):
    credit: int = Field(default=100, ge=1, le=100000)
    device_id: str = Field(default=DEFAULT_DEVICE_ID, min_length=1, max_length=64)
    memo: str = Field(default="", max_length=256)


class RedeemRequest(BaseModel):
    token: dict[str, Any]


class RedeemSingleRequest(BaseModel):
    target: str = Field(pattern="^(basic|protected)$")
    token: dict[str, Any] | None = None
    meter_code: str | None = None


class MeterRollbackRequest(BaseModel):
    target: str = Field(pattern="^(basic|protected)$")


class TamperRequest(BaseModel):
    token: dict[str, Any]
    target: str = Field(default="ciphertext")  # ciphertext | hmac | nonce


class ExperimentRequest(BaseModel):
    scenario_trials: int = Field(default=20, ge=5, le=100)
    perf_tokens: int = Field(default=100, ge=20, le=500)


class LabSession:
    """In-memory managed session backed by a clean temporary directory on disk."""

    def __init__(self, device_id: str = DEFAULT_DEVICE_ID) -> None:
        self.device_id = device_id
        self._tmpdir: tempfile.TemporaryDirectory[str] | None = None
        self.reset()

    def reset(self) -> None:
        if self._tmpdir is not None:
            self._tmpdir.cleanup()
        self._tmpdir = tempfile.TemporaryDirectory(prefix="offline_token_web_")
        self.root = Path(self._tmpdir.name)
        self.keys: KeyBundle = generate_ephemeral_keys()
        self.issuer = TokenIssuer(self.keys)
        self.basic = BasicDeviceValidator(
            device_id=self.device_id,
            keys=self.keys,
            state_dir=self.root / "basic_state",
        )
        self.protected = ProtectedDeviceValidator(
            device_id=self.device_id,
            keys=self.keys,
            state_dir=self.root / "protected_state",
            counter_dir=self.root / "protected_counter",
        )
        self.basic_snapshot_path = self.root / "snapshots" / "basic_snap.json"
        self.prot_snapshot_path = self.root / "snapshots" / "prot_snap.json"
        self.basic_prev_snapshot_path = self.root / "snapshots" / "basic_prev.json"
        self.prot_prev_snapshot_path = self.root / "snapshots" / "prot_prev.json"
        self.basic_prev_version: int | None = None
        self.prot_prev_version: int | None = None
        self.basic_last_accepted_code: str | None = None
        self.prot_last_accepted_code: str | None = None
        self.has_snapshot = False
        self.snapshot_version: int | None = None
        self.basic_dispensed_credit = 0
        self.protected_dispensed_credit = 0
        self.last_basic_result: dict[str, Any] | None = None
        self.last_protected_result: dict[str, Any] | None = None
        self.issued_tokens: list[dict[str, Any]] = []
        self.code_registry: dict[str, dict[str, Any]] = {}
        self.event_log: list[dict[str, Any]] = []
        self._log("SYSTEM", "Kedua meteran prabayar diinisialisasi ulang dengan kunci 256-bit baru.")

    def _log(self, category: str, summary: str, details: dict[str, Any] | None = None) -> None:
        self.event_log.insert(
            0,
            {
                "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
                "category": category,
                "summary": summary,
                "details": details or {},
            },
        )
        self.event_log = self.event_log[:60]

    def issue(self, credit: int, device_id: str, memo: str = "") -> dict[str, Any]:
        tok = self.issuer.issue_token(device_id=device_id, credit=credit, memo=memo)
        tok_dict = tok.to_dict()
        meter_code = format_meter_code(tok.token_id, tok.hmac_hex)
        clean_digits = meter_code.replace("-", "")
        record = {
            "token": tok_dict,
            "meter_code": meter_code,
            "credit": credit,
            "counter": self.issuer.next_counter(device_id) - 1,
            "device_id": device_id,
            "memo": memo,
            "wrong_key": False,
        }
        self.code_registry[clean_digits] = tok_dict
        self.issued_tokens.insert(0, record)
        self.issued_tokens = self.issued_tokens[:30]
        self._log(
            "ISSUER",
            f"Struk token {tok.token_id} ({meter_code}) dicetak untuk {device_id} (+{credit} kWh).",
            {"token_id": tok.token_id, "meter_code": meter_code, "device_id": device_id, "credit": credit},
        )
        return record

    def redeem_one(
        self,
        target: str,
        raw_token: dict[str, Any] | None = None,
        meter_code: str | None = None,
    ) -> dict[str, Any]:
        token_obj = raw_token
        if token_obj is None and meter_code:
            digits = "".join(ch for ch in meter_code if ch.isdigit())
            token_obj = self.code_registry.get(digits)
            if token_obj is None:
                # Feed an invalid envelope so the meter naturally reports format failure
                token_obj = {"invalid_code": meter_code}
        if token_obj is None:
            raise HTTPException(status_code=400, detail="Token or meter_code is required")

        if target == "basic":
            pre_ver = self.basic.get_state().version
            tmp_snap = self.root / "snapshots" / "basic_pre_tmp.json"
            self.basic.take_local_snapshot(tmp_snap)
            res = self.basic.validate(token_obj)
            if res.accepted and res.credit:
                self.basic_dispensed_credit += res.credit
                self.basic_prev_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
                self.basic_prev_snapshot_path.write_bytes(tmp_snap.read_bytes())
                self.basic_prev_version = pre_ver
                self.basic_last_accepted_code = self._lookup_meter_code(token_obj)
            self.last_basic_result = res.to_dict()
            self._log(
                "KEYPAD_BASIC",
                f"Input keypad Basic -> {res.status.value} ({res.latency_ms:.2f} ms)",
                {"basic": self.last_basic_result},
            )
            return {"result": self.last_basic_result, "state": self.snapshot_view()}

        pre_ver = self.protected.get_state().version
        tmp_snap = self.root / "snapshots" / "prot_pre_tmp.json"
        self.protected.take_local_snapshot(tmp_snap)
        res = self.protected.validate(token_obj)
        if res.accepted and res.credit:
            self.protected_dispensed_credit += res.credit
            self.prot_prev_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            self.prot_prev_snapshot_path.write_bytes(tmp_snap.read_bytes())
            self.prot_prev_version = pre_ver
            self.prot_last_accepted_code = self._lookup_meter_code(token_obj)
        self.last_protected_result = res.to_dict()
        self._log(
            "KEYPAD_PROT",
            f"Input keypad Protected -> {res.status.value} ({res.latency_ms:.2f} ms)",
            {"protected": self.last_protected_result},
        )
        return {"result": self.last_protected_result, "state": self.snapshot_view()}

    def _lookup_meter_code(self, token_obj: dict[str, Any]) -> str | None:
        token_id = token_obj.get("token_id")
        if not token_id:
            return None
        for rec in self.issued_tokens:
            if rec.get("token", {}).get("token_id") == token_id:
                return rec.get("meter_code")
        return None

    def rollback_single_meter(self, target: str) -> dict[str, Any]:
        if target == "basic":
            if self.basic_prev_version is None or not self.basic_prev_snapshot_path.exists():
                raise HTTPException(
                    status_code=400,
                    detail="Isi minimal 1 token terlebih dahulu sebelum simulasi rollback.",
                )
            from_ver = self.basic.get_state().version
            self.basic.restore_local_snapshot(self.basic_prev_snapshot_path)
            self._log(
                "ATTACKER",
                f"Simulasi rollback memori lokal Basic dari v{from_ver} ke v{self.basic_prev_version}.",
            )
            return {
                "target": "basic",
                "from_version": from_ver,
                "to_version": self.basic_prev_version,
                "replay_meter_code": self.basic_last_accepted_code,
                "state": self.snapshot_view(),
            }

        if self.prot_prev_version is None or not self.prot_prev_snapshot_path.exists():
            raise HTTPException(
                status_code=400,
                detail="Isi minimal 1 token terlebih dahulu sebelum simulasi rollback.",
            )
        from_ver = self.protected.get_state().version
        self.protected.restore_local_snapshot(self.prot_prev_snapshot_path)
        self._log(
            "ATTACKER",
            (
                f"Simulasi rollback memori lokal Protected dari v{from_ver} ke v{self.prot_prev_version} "
                f"(Trusted Counter tetap di v{self.protected.get_trusted_counter().version})."
            ),
        )
        return {
            "target": "protected",
            "from_version": from_ver,
            "to_version": self.prot_prev_version,
            "replay_meter_code": self.prot_last_accepted_code,
            "state": self.snapshot_view(),
        }

    def redeem_both(self, raw_token: dict[str, Any], label: str = "REDEEM") -> dict[str, Any]:
        res_basic = self.basic.validate(raw_token)
        res_prot = self.protected.validate(raw_token)

        if res_basic.accepted and res_basic.credit:
            self.basic_dispensed_credit += res_basic.credit
        if res_prot.accepted and res_prot.credit:
            self.protected_dispensed_credit += res_prot.credit

        self.last_basic_result = res_basic.to_dict()
        self.last_protected_result = res_prot.to_dict()

        self._log(
            label,
            (
                f"Token {res_basic.token_id or 'UNKNOWN'} -> "
                f"Basic: {res_basic.status.value} ({res_basic.latency_ms:.2f} ms) | "
                f"Protected: {res_prot.status.value} ({res_prot.latency_ms:.2f} ms)"
            ),
            {"basic": self.last_basic_result, "protected": self.last_protected_result},
        )
        return {
            "basic": self.last_basic_result,
            "protected": self.last_protected_result,
            "state": self.snapshot_view(),
        }

    def take_snapshot(self) -> dict[str, Any]:
        self.basic.take_local_snapshot(self.basic_snapshot_path)
        self.protected.take_local_snapshot(self.prot_snapshot_path)
        self.has_snapshot = True
        self.snapshot_version = self.protected.get_state().version
        self._log(
            "ATTACKER",
            f"Backup memori lokal (flash snapshot) diambil pada versi v{self.snapshot_version}.",
        )
        return self.snapshot_view()

    def restore_snapshot(self) -> dict[str, Any]:
        if not self.has_snapshot:
            raise HTTPException(status_code=400, detail="Belum ada backup memori. Klik Backup Memori terlebih dahulu.")
        self.basic.restore_local_snapshot(self.basic_snapshot_path)
        self.protected.restore_local_snapshot(self.prot_snapshot_path)
        self._log(
            "ATTACKER",
            (
                f"Rollback flash lokal ke v{self.snapshot_version}. "
                f"Trusted Counter pada Protected tetap di v{self.protected.get_trusted_counter().version}."
            ),
        )
        return self.snapshot_view()

    def simulate_wrong_key(self) -> dict[str, Any]:
        wrong_keys = generate_ephemeral_keys()
        rogue_issuer = TokenIssuer(wrong_keys)
        tok = rogue_issuer.issue_token(device_id=self.device_id, credit=250)
        return self.redeem_both(tok.to_dict(), label="WRONG_KEY")

    def simulate_wrong_device(self) -> dict[str, Any]:
        tok = self.issuer.issue_token(device_id="METER-OTHER-999", credit=150)
        return self.redeem_both(tok.to_dict(), label="WRONG_DEVICE")

    def simulate_state_tamper(self) -> dict[str, Any]:
        for store in (self.basic.local_store, self.protected.local_store):
            raw = json.loads(store.state_path.read_text(encoding="utf-8"))
            raw["balance"] = raw.get("balance", 0) + 5000
            if raw.get("ledger"):
                raw["ledger"][-1]["balance_after"] = raw["balance"]
            else:
                raw["state_head"] = "0" * 64
            store.state_path.write_text(json.dumps(raw), encoding="utf-8")
        self._log(
            "ATTACKER",
            "Memori flash lokal diubah langsung (+5000 kWh saldo palsu) pada kedua meteran.",
        )
        rec = self.issue(credit=50, device_id=self.device_id, memo="post-tamper-probe")
        return self.redeem_both(rec["token"], label="STATE_TAMPER_PROBE")

    def simulate_mid_commit_crash(self) -> dict[str, Any]:
        rec = self.issue(credit=75, device_id=self.device_id, memo="crash-test")
        tok = rec["token"]
        res_basic = self.basic.validate(tok)
        if res_basic.accepted and res_basic.credit:
            self.basic_dispensed_credit += res_basic.credit
        self.last_basic_result = res_basic.to_dict()

        crashed = False
        try:
            self.protected.validate(tok, inject_mid_commit_crash=True)
        except CommitCrashSimulatedError:
            crashed = True

        self._log(
            "CRASH",
            (
                f"Simulasi mati listrik di tengah commit Protected untuk {tok['token_id']} "
                f"(flash lokal v{self.protected.get_state().version}, "
                f"trusted counter v{self.protected.get_trusted_counter().version})."
            ),
        )

        self.protected = ProtectedDeviceValidator(
            device_id=self.device_id,
            keys=self.keys,
            state_dir=self.root / "protected_state",
            counter_dir=self.root / "protected_counter",
        )
        res_replay = self.protected.validate(tok)
        if res_replay.recovered_from_crash:
            self.protected_dispensed_credit += 75
        self._log(
            "RECOVERY",
            (
                f"Protected menyala kembali -> roll-forward recovery={res_replay.recovered_from_crash}, "
                f"replay token terputus ditolak ({res_replay.status.value})."
            ),
            {"protected_replay": res_replay.to_dict()},
        )
        next_rec = self.issue(credit=25, device_id=self.device_id, memo="post-recovery")
        next_out = self.redeem_both(next_rec["token"], label="POST_RECOVERY")
        next_out["crash_simulated"] = crashed
        next_out["interrupted_token_replay"] = res_replay.to_dict()
        return next_out

    def run_guided_rollback_demo(self) -> dict[str, Any]:
        self.reset()
        t1 = self.issue(credit=100, device_id=self.device_id, memo="Pengisian awal")
        step1 = self.redeem_both(t1["token"], label="STEP_1_NORMAL")
        self.take_snapshot()
        t2 = self.issue(credit=125, device_id=self.device_id, memo="Pengisian kedua")
        step3 = self.redeem_both(t2["token"], label="STEP_3_NORMAL")
        self.restore_snapshot()
        step5 = self.redeem_both(t2["token"], label="STEP_5_ROLLBACK_REPLAY")
        return {
            "summary": {
                "token_1_id": t1["token"]["token_id"],
                "token_2_id": t2["token"]["token_id"],
                "basic_replay_accepted": step5["basic"]["accepted"],
                "basic_total_dispensed": self.basic_dispensed_credit,
                "protected_replay_accepted": step5["protected"]["accepted"],
                "protected_status": step5["protected"]["status"],
                "protected_total_dispensed": self.protected_dispensed_credit,
            },
            "step1": step1["basic"],
            "step3": step3["basic"],
            "step5_basic": step5["basic"],
            "step5_protected": step5["protected"],
            "state": self.snapshot_view(),
        }

    def snapshot_view(self) -> dict[str, Any]:
        basic_state = self.basic.get_state()
        prot_state = self.protected.get_state()
        tc = self.protected.get_trusted_counter()
        integrity_status, integrity_msg, _ = self.protected.inspect_state_integrity(
            allow_roll_forward=False
        )
        return {
            "device_id": self.device_id,
            "has_snapshot": self.has_snapshot,
            "snapshot_version": self.snapshot_version,
            "basic": {
                "state": basic_state.to_dict(),
                "total_dispensed_credit": self.basic_dispensed_credit,
                "storage_bytes": self.basic.total_storage_bytes(),
                "durable_writes": self.basic.total_durable_writes(),
                "last_result": self.last_basic_result,
                "can_rollback": self.basic_prev_version is not None,
                "last_accepted_code": self.basic_last_accepted_code,
            },
            "protected": {
                "state": prot_state.to_dict(),
                "trusted_counter": tc.to_dict(),
                "integrity_status": integrity_status.value,
                "integrity_message": integrity_msg,
                "total_dispensed_credit": self.protected_dispensed_credit,
                "storage_bytes": self.protected.total_storage_bytes(),
                "durable_writes": self.protected.total_durable_writes(),
                "last_result": self.last_protected_result,
                "can_rollback": self.prot_prev_version is not None,
                "last_accepted_code": self.prot_last_accepted_code,
            },
            "issued_tokens": self.issued_tokens,
            "event_log": self.event_log,
        }


def create_app() -> FastAPI:
    app = FastAPI(
        title="Offline Token Authentication Lab",
        description="Interactive Prepaid Electricity Meter demo comparing Basic vs Protected offline token authentication.",
        version="1.1.0",
    )
    session = LabSession()
    app.state.session = session

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        return session.snapshot_view()

    @app.post("/api/reset")
    def reset_lab() -> dict[str, Any]:
        session.reset()
        return session.snapshot_view()

    @app.post("/api/tokens/issue")
    def issue_token(req: IssueRequest) -> dict[str, Any]:
        record = session.issue(credit=req.credit, device_id=req.device_id, memo=req.memo)
        return {"issued": record, "state": session.snapshot_view()}

    @app.post("/api/tokens/redeem")
    def redeem_token(req: RedeemRequest) -> dict[str, Any]:
        return session.redeem_both(req.token, label="REDEEM")

    @app.post("/api/tokens/redeem-one")
    def redeem_one(req: RedeemSingleRequest) -> dict[str, Any]:
        return session.redeem_one(
            target=req.target,
            raw_token=req.token,
            meter_code=req.meter_code,
        )

    @app.post("/api/tokens/tamper-and-redeem")
    def tamper_and_redeem(req: TamperRequest) -> dict[str, Any]:
        tok = dict(req.token)
        if req.target == "ciphertext":
            tok["ciphertext_hex"] = flip_hex_byte(tok["ciphertext_hex"], 0)
        elif req.target == "hmac":
            tok["hmac_hex"] = flip_hex_byte(tok["hmac_hex"], 0)
        elif req.target == "nonce":
            tok["nonce_hex"] = flip_hex_byte(tok["nonce_hex"], 0)
        else:
            raise HTTPException(status_code=400, detail="target must be ciphertext, hmac, or nonce")
        return session.redeem_both(tok, label=f"TAMPER_{req.target.upper()}")

    @app.post("/api/snapshot/take")
    def take_snapshot() -> dict[str, Any]:
        return session.take_snapshot()

    @app.post("/api/snapshot/restore")
    def restore_snapshot() -> dict[str, Any]:
        return session.restore_snapshot()

    @app.post("/api/meter/rollback")
    def rollback_meter(req: MeterRollbackRequest) -> dict[str, Any]:
        return session.rollback_single_meter(req.target)

    @app.post("/api/demo/guided-rollback")
    def guided_rollback() -> dict[str, Any]:
        return session.run_guided_rollback_demo()

    @app.post("/api/demo/wrong-key")
    def demo_wrong_key() -> dict[str, Any]:
        return session.simulate_wrong_key()

    @app.post("/api/demo/wrong-device")
    def demo_wrong_device() -> dict[str, Any]:
        return session.simulate_wrong_device()

    @app.post("/api/demo/state-tamper")
    def demo_state_tamper() -> dict[str, Any]:
        return session.simulate_state_tamper()

    @app.post("/api/demo/mid-commit-crash")
    def demo_mid_commit_crash() -> dict[str, Any]:
        return session.simulate_mid_commit_crash()

    @app.get("/api/experiments/latest")
    def get_latest_experiments() -> dict[str, Any]:
        if SAVED_RESULTS_PATH.exists():
            return {
                "available": True,
                "data": json.loads(SAVED_RESULTS_PATH.read_text(encoding="utf-8")),
            }
        return {"available": False, "data": None}

    @app.post("/api/experiments/run")
    def run_experiments(req: ExperimentRequest) -> dict[str, Any]:
        return run_full_experiment_suite(
            scenario_trials=req.scenario_trials,
            crash_trials=10,
            perf_tokens=req.perf_tokens,
            scaling_reps=25,
            microbench_reps=200,
        )

    return app


app = create_app()
