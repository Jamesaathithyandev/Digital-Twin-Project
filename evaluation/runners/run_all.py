"""CLI entry point for reproducible Stage 11 Pilot, Held-Out, and Latency Evaluation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from evaluation.runners.runner import (
    _benchmark_nfr05_latency,
    _load_protocol,
    run_split_evaluation,
    save_results_artifacts,
)


def main() -> None:
    protocol = _load_protocol()
    print(f"Protocol: {protocol['protocol_version']} (model_is_substitute={protocol['model']['model_is_substitute']})")
    dev_summary = run_split_evaluation("dev")
    print(
        f"[DEV PILOT] episodes={dev_summary['fault_episodes']}+{dev_summary['healthy_episodes']} "
        f"ML_F1={dev_summary['anomaly_detection_nfr06']['system_b_ml_two_window']['f1']} "
        f"C_acc={dev_summary['variant_summary']['C']['accuracy']} "
        f"D1_acc={dev_summary['variant_summary']['D1']['accuracy']} "
        f"D2_acc={dev_summary['variant_summary']['D2']['accuracy']}"
    )
    held_summary = run_split_evaluation("held_out")
    print(
        f"[HELD-OUT] episodes={held_summary['fault_episodes']}+{held_summary['healthy_episodes']} "
        f"runs={held_summary['scheduled_primary_diagnostic_runs']} "
        f"ML_F1={held_summary['anomaly_detection_nfr06']['system_b_ml_two_window']['f1']} "
        f"C_acc={held_summary['variant_summary']['C']['accuracy']} "
        f"D1_acc={held_summary['variant_summary']['D1']['accuracy']} "
        f"D2_acc={held_summary['variant_summary']['D2']['accuracy']} "
        f"Traceability={held_summary['traceability_nfr08']['traceability_rate']}"
    )
    lat_summary = _benchmark_nfr05_latency(protocol)
    print(
        f"[NFR-05 LATENCY] samples={lat_summary['sample_count']} "
        f"p50={lat_summary['median_ms']}ms p95={lat_summary['p95_ms']}ms "
        f"within_3s={lat_summary['share_within_3s_target']}"
    )
    paths = save_results_artifacts(dev_summary, held_summary, lat_summary)
    print("Saved evaluation artifacts:")
    for k, v in paths.items():
        print(f"  - {k}: {v}")


if __name__ == "__main__":
    main()
