"""CLI runner for live demo, automated experiments, and chart generation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.simulator import run_full_experiment_suite, run_live_rollback_demo


def print_live_demo() -> None:
    """Print a clean, readable side-by-side live rollback attack demo to stdout."""
    demo = run_live_rollback_demo()
    print("=" * 78)
    print("OFFLINE TOKEN AUTHENTICATION LAB - LIVE STATE ROLLBACK DEMO")
    print("=" * 78)
    for item in demo["steps"]:
        print(f"\n[ {item['step']} ]")
        if "basic" in item and "protected" in item:
            b = item["basic"]
            p = item["protected"]
            print(
                f"  Basic Device     : status={b['status']:<18} accepted={str(b['accepted']):<5} "
                f"hmac_ok={str(b['hmac_verified']):<5} balance={b['balance_after']}"
            )
            print(
                f"  Protected Device : status={p['status']:<18} accepted={str(p['accepted']):<5} "
                f"hmac_ok={str(p['hmac_verified']):<5} balance={p['balance_after']}"
            )
        else:
            for key, val in item.items():
                if key != "step":
                    print(f"  {key}: {val}")

    summary = demo["summary"]
    print("\n" + "-" * 78)
    print("SUMMARY")
    print(
        f"  Basic Device     : replay accepted = {summary['basic_replayed_accepted']}, "
        f"total credit dispensed = {summary['basic_total_credit_dispensed']} (DOUBLE-SPEND!)"
    )
    print(
        f"  Protected Device : replay accepted = {summary['protected_replayed_accepted']}, "
        f"status = {summary['protected_status']}, "
        f"total credit dispensed = {summary['protected_total_credit_dispensed']} (PROTECTED)"
    )
    print("=" * 78)


def _generate_charts(results: dict[str, Any], out_dir: Path) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    created: list[str] = []

    # Chart 1: Security outcomes under state rollback and local tampering
    scen = results["security_scenarios"]
    labels = [
        "T06 Replay\nAfter Rollback\n(RAR %)",
        "T07 Rollback\nDetection\n(RDR %)",
        "T08 Local State\nTamper Det.\n(%)",
    ]
    basic_vals = [
        scen["T06_replay_after_rollback"]["basic_rar_pct"],
        scen["T07_rollback_detection"]["basic_rdr_pct"],
        round(
            (scen["T08_local_state_tampering"]["basic_detected"]
             / scen["T08_local_state_tampering"]["trials"]) * 100.0,
            1,
        ),
    ]
    prot_vals = [
        scen["T06_replay_after_rollback"]["protected_rar_pct"],
        scen["T07_rollback_detection"]["protected_rdr_pct"],
        round(
            (scen["T08_local_state_tampering"]["protected_detected"]
             / scen["T08_local_state_tampering"]["trials"]) * 100.0,
            1,
        ),
    ]

    x = range(len(labels))
    width = 0.35
    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=180)
    b1 = ax.bar([i - width / 2 for i in x], basic_vals, width, label="Basic", color="#d97706")
    b2 = ax.bar([i + width / 2 for i in x], prot_vals, width, label="Protected", color="#15803d")
    ax.set_ylabel("Rate (%)")
    ax.set_title("Security Outcomes Under Rollback and State Tampering (20 trials)")
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylim(0, 128)
    ax.legend(frameon=False, loc="upper center", ncol=2)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(
                f"{h:.0f}%",
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8.5,
                fontweight="bold",
            )
    fig.tight_layout()
    p1 = out_dir / "security_comparison.png"
    fig.savefig(p1)
    plt.close(fig)
    created.append(str(p1))

    # Chart 2: End-to-end validation latency across payload sizes
    scaling = results["payload_scaling"]
    sizes_lbl = [f"{r['memo_size_bytes']} B" for r in scaling]
    basic_ms = [r["basic_mean_ms"] for r in scaling]
    prot_ms = [r["protected_mean_ms"] for r in scaling]

    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=180)
    ax.plot(sizes_lbl, basic_ms, marker="o", linewidth=2, color="#d97706", label="Basic (1 durable write)")
    ax.plot(sizes_lbl, prot_ms, marker="s", linewidth=2, color="#1d4ed8", label="Protected (2 durable writes + hash chain)")
    ax.set_xlabel("Token Payload Memo Size")
    ax.set_ylabel("Mean Validation Latency (ms)")
    ax.set_title("End-to-End Offline Validation Latency Across Payload Sizes")
    ax.legend(frameon=False)
    ax.grid(True, linestyle="--", alpha=0.35)
    fig.tight_layout()
    p2 = out_dir / "latency_scaling.png"
    fig.savefig(p2)
    plt.close(fig)
    created.append(str(p2))

    return created


def _write_markdown_report(results: dict[str, Any], out_path: Path) -> None:
    env = results["environment"]
    scen = results["security_scenarios"]
    perf = results["performance_100tx"]
    b = perf["basic"]
    p = perf["protected"]
    ov = perf["overhead"]

    lines = [
        "# Experimental Results Report",
        "",
        "## Test Environment",
        "",
        f"- Timestamp (UTC): `{env['timestamp_utc']}`",
        f"- OS / Platform: `{env['platform']}`",
        f"- CPU: `{env['processor']}` ({env['cpu_count_logical']} logical cores)",
        f"- Python: `{env['python_version']}`",
        f"- cryptography: `{env['cryptography_version']}`",
        f"- Process RSS (start / end): `{env['process_rss_mb_start']} MB` / `{env['process_rss_mb_end']} MB`",
        "",
        "## Security & Resilience Scenarios (T01-T10)",
        "",
        "| ID | Scenario | Trials | Basic | Protected | Status |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for key, sc in scen.items():
        b_val = sc.get("basic_accepted", sc.get("basic_detected", sc.get("basic_ok", "-")))
        p_val = sc.get("protected_accepted", sc.get("protected_detected", sc.get("protected_ok", "-")))
        status = "PASS" if sc["passed"] else "FAIL"
        lines.append(
            f"| `{key.split('_')[0]}` | {sc['name']} | {sc['trials']} | {b_val}/{sc['trials']} | {p_val}/{sc['trials']} | {status} |"
        )

    lines.extend([
        "",
        "## Performance and Overhead Metrics (100 Fresh Valid Tokens per Device)",
        "",
        "| Metric | Basic | Protected | Difference |",
        "| :--- | :---: | :---: | :---: |",
        f"| Mean latency (ms) | {b['mean_latency_ms']:.3f} | {p['mean_latency_ms']:.3f} | {ov['mean_latency_ms']:+.3f} ms |",
        f"| Median / p95 latency (ms) | {b['median_latency_ms']:.3f} / {b['p95_latency_ms']:.3f} | {p['median_latency_ms']:.3f} / {p['p95_latency_ms']:.3f} | - |",
        f"| Throughput (tx/s) | {b['throughput_tx_per_s']:.1f} | {p['throughput_tx_per_s']:.1f} | - |",
        f"| False positive rate | {b['false_positive_rate_pct']:.1f}% ({b['false_positive_count']}/{b['num_tokens']}) | {p['false_positive_rate_pct']:.1f}% ({p['false_positive_count']}/{p['num_tokens']}) | 0.0% |",
        f"| tracemalloc peak (MB) | {b['tracemalloc_peak_mb']:.4f} | {p['tracemalloc_peak_mb']:.4f} | - |",
        f"| Storage after 100 tx (B) | {b['storage_total_bytes']:,} | {p['storage_total_bytes']:,} | {ov['storage_total_bytes']:+,} B |",
        f"| Storage per tx (B) | {b['storage_per_tx_bytes']:.2f} | {p['storage_per_tx_bytes']:.2f} | {ov['storage_per_tx_bytes']:+.2f} B |",
        f"| Durable writes per tx | {b['durable_writes_per_tx']:.1f} | {p['durable_writes_per_tx']:.1f} | {ov['durable_writes_per_tx']:+.1f} |",
        "",
        "## Payload Size Scaling Benchmark (50 Repetitions per Size)",
        "",
        "| Payload Memo Size | Basic Mean (ms) | Protected Mean (ms) | Overhead (ms) | Basic Throughput (tx/s) | Protected Throughput (tx/s) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for row in results["payload_scaling"]:
        lines.append(
            f"| {row['memo_size_bytes']} B | {row['basic_mean_ms']:.3f} | {row['protected_mean_ms']:.3f} | "
            f"{row['latency_overhead_ms']:+.3f} | {row['basic_throughput_tx_s']:.1f} | {row['protected_throughput_tx_s']:.1f} |"
        )

    lines.extend([
        "",
        "## Pure In-Memory Cryptographic Microbenchmark (500 Repetitions per Size)",
        "",
        "| Payload Memo Size | Envelope Size (B) | Issue Mean (ms) | Verify+Decrypt Mean (ms) | Verify Throughput (ops/s) |",
        "| :---: | :---: | :---: | :---: | :---: |",
    ])
    for row in results["crypto_microbenchmark"]:
        lines.append(
            f"| {row['memo_size_bytes']} B | {row['crypto_envelope_bytes']} | "
            f"{row['issue_mean_ms']:.4f} | {row['verify_decrypt_mean_ms']:.4f} | {row['verify_throughput_ops_s']:,.1f} |"
        )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_and_save_experiments(output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    results = run_full_experiment_suite()
    json_path = output_dir / "experiment_results.json"
    md_path = output_dir / "experiment_report.md"
    json_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    _write_markdown_report(results, md_path)
    charts = _generate_charts(results, output_dir)
    print(f"Saved JSON results : {json_path}")
    print(f"Saved Markdown     : {md_path}")
    for chart in charts:
        print(f"Saved chart        : {chart}")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline Token Authentication Lab CLI")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("demo", help="Run the live side-by-side rollback attack demonstration")
    bench = sub.add_parser("benchmark", help="Run full security tests and performance benchmarks")
    bench.add_argument("--out", default="results", help="Output directory for results and charts")

    args = parser.parse_args()
    if args.command == "benchmark":
        run_and_save_experiments(Path(args.out))
    else:
        print_live_demo()


if __name__ == "__main__":
    main()
