#!/usr/bin/env python3
"""Offline Token Lab -- CLI.

Usage (from offline-token-lab/, with the venv active):
    python main.py demo [--device basic|protected]
    python main.py bench [--trials N] [--latency-runs N]
    python main.py attack --device basic|protected --type replay|tamper|rollback|restart

Demo data lives under data/ (git-ignored). Keys are created on first run
in data/keys.json (mode 0600).
"""

import argparse
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from attacks.replay import replay_attack  # noqa: E402
from attacks.rollback import rollback_attack  # noqa: E402
from attacks.tampering import tamper_attack  # noqa: E402
from core.crypto import load_or_create_keys  # noqa: E402
from core.token_generator import TokenGenerator  # noqa: E402
from devices.basic_device import BasicDevice  # noqa: E402
from devices.protected_device import CrashSimulated, ProtectedDevice  # noqa: E402
from evaluation.benchmark import print_summary, run_benchmark  # noqa: E402
from storage.snapshot import take_snapshot  # noqa: E402

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"


def _device(kind: str, keys: dict, data_dir: Path, device_id: str = "DEV-001"):
    if kind == "basic":
        return BasicDevice(device_id, keys, data_dir)
    return ProtectedDevice(device_id, keys, data_dir)


def cmd_demo(args) -> int:
    keys = load_or_create_keys(DATA_DIR / "keys.json")
    gen = TokenGenerator(keys)
    kind = args.device
    print(f"== Demo: {kind} device ==")
    with tempfile.TemporaryDirectory(prefix=f"demo_{kind}_") as tmp:
        dev = _device(kind, keys, Path(tmp))
        tok = gen.generate("DEV-001", "DEMO-001", 100, 1)
        print("1. valid token ............", dev.validate(tok))
        tok_r = gen.generate("DEV-001", "DEMO-001R", 100, 2)
        print("2. replay same token ......", replay_attack(dev, tok_r))
        tok2 = gen.generate("DEV-001", "DEMO-002", 50, 2)
        print("3. tampered token .........", tamper_attack(dev, tok2, "ciphertext"))
        tok3 = gen.generate("DEV-002", "DEMO-003", 50, 1)
        print("4. wrong-device token .....", dev.validate(tok3))
        snap = take_snapshot(dev.state.path, Path(tmp) / "snap.json")
        tok4 = gen.generate("DEV-001", "DEMO-004", 25, 3)
        print("5. rollback attack ........", rollback_attack(dev, tok4, snap))
        print(f"   boot status: {getattr(dev, 'boot_status', 'n/a')}, "
              f"rollback detected: {getattr(dev, 'rollback_detected', False)}")
        print(f"   balance now: {dev.state.balance}, "
              f"last counter: {dev.state.last_counter}")
    return 0


def cmd_bench(args) -> int:
    results = run_benchmark(trials=args.trials, latency_runs=args.latency_runs)
    print_summary(results)
    return 0


def cmd_attack(args) -> int:
    keys = load_or_create_keys(DATA_DIR / "keys.json")
    gen = TokenGenerator(keys)
    kind = args.device
    trials = args.trials
    accepted = 0
    detected = 0
    with tempfile.TemporaryDirectory(prefix=f"attack_{kind}_") as tmp:
        workdir = Path(tmp)
        for i in range(trials):
            dev = _device(kind, keys, workdir / f"t{i}")
            if args.type == "replay":
                tok = gen.generate("DEV-001", f"A-{i:03d}", 100, 1)
                out = replay_attack(dev, tok)
                accepted += int(out["replay_accepted"])
            elif args.type == "tamper":
                tok = gen.generate("DEV-001", f"A-{i:03d}", 100, 1)
                out = tamper_attack(dev, tok, mode=["ciphertext", "mac", "token_id"][i % 3])
                accepted += int(out["accepted"])
            elif args.type == "rollback":
                snap = workdir / f"snap_{i}.json"
                take_snapshot(dev.state.path, snap)
                tok = gen.generate("DEV-001", f"A-{i:03d}", 100, 1)
                out = rollback_attack(dev, tok, snap)
                accepted += int(out["replay_after_rollback_accepted"])
                detected += int(out["rollback_detected"])
            elif args.type == "restart":
                tok = gen.generate("DEV-001", f"A-{i:03d}", 100, 1)
                first = dev.validate(tok)
                cls = ProtectedDevice if kind == "protected" else BasicDevice
                dev2 = cls("DEV-001", keys, dev.data_dir)
                tok2 = gen.generate("DEV-001", f"B-{i:03d}", 100, 2)
                second = dev2.validate(tok2)
                accepted += int(bool(first.accepted and second.accepted))
            else:
                raise ValueError(f"unknown attack type: {args.type}")
    print(f"{args.type} on {kind}: {trials} trials, "
          f"attack succeeded {accepted} times"
          + (f", rollback detected {detected} times" if args.type == "rollback" else ""))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline Token Lab")
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="run a short guided demo")
    p_demo.add_argument("--device", choices=["basic", "protected"],
                        default="basic")
    p_demo.set_defaults(func=cmd_demo)

    p_bench = sub.add_parser("bench", help="run T01-T07 benchmark")
    p_bench.add_argument("--trials", type=int, default=20)
    p_bench.add_argument("--latency-runs", type=int, default=100)
    p_bench.set_defaults(func=cmd_bench)

    p_attack = sub.add_parser("attack", help="run one attack scenario")
    p_attack.add_argument("--device", choices=["basic", "protected"],
                          required=True)
    p_attack.add_argument("--type",
                          choices=["replay", "tamper", "rollback", "restart"],
                          required=True)
    p_attack.add_argument("--trials", type=int, default=20)
    p_attack.set_defaults(func=cmd_attack)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
