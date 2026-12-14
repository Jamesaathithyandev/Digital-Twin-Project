"""Regenerate publication tables (Markdown & LaTeX) and matplotlib figures from saved raw evaluation runs.

Reads frozen live Qwen outputs in `evaluation/results/qwen_live_v1/` alongside the
archived Stage 11 substitute-model outputs in `evaluation/results/archive_pilot_v1/`
(kept in clearly separated tables). Does NOT fabricate missing UI study measurements.

Usage:
  PYTHONPATH=backend/src;. python -m evaluation.runners.generate_paper_assets
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[2]
_QWEN_DIR = _REPO_ROOT / "evaluation" / "results" / "qwen_live_v1"
_ARCHIVE_DIR = _REPO_ROOT / "evaluation" / "results" / "archive_pilot_v1"
_OUT_DIR = _REPO_ROOT / "evaluation" / "results" / "paper_assets"

VARIANT_ORDER = ("Single_Qwen", "C_Coordinated", "D1_Coordinated", "D2_Coordinated")
VARIANT_LABELS = {
    "Single_Qwen": "Single Qwen",
    "C_Coordinated": "Coordinated (C)",
    "D1_Coordinated": "Ordinary Exch (D1)",
    "D2_Coordinated": "CVFKS Exch (D2)",
}
FAULT_NAMES = {
    "FLT-001": "FLT-001\nOverheating",
    "FLT-002": "FLT-002\nOverload",
    "FLT-003": "FLT-003\nImbalance",
    "FLT-004": "FLT-004\nBearing",
    "FLT-005": "FLT-005\nSensor Drop",
    "FLT-006": "FLT-006\nStall",
}


def _pct(val: float) -> str:
    return f"{val * 100.0:.1f}%"


def generate_figures(det: Dict[str, Any], dev: Dict[str, Any], held: Dict[str, Any]) -> List[Path]:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "figure.facecolor": "white",
        "axes.facecolor": "#f8fafc",
        "axes.edgecolor": "#cbd5e1",
        "axes.grid": True,
        "grid.alpha": 0.35,
    })

    paths: List[Path] = []
    vs = held["variant_summary"]

    # Figure 1: Held-out comparison across 4 core quality metrics
    fig, ax = plt.subplots(figsize=(9.5, 4.8), dpi=180)
    x = np.arange(len(VARIANT_ORDER))
    w = 0.20
    metrics = [
        ("Diagnosis Acc.", [vs[v]["accuracy"] * 100 for v in VARIANT_ORDER], "#0f766e"),
        ("Claim-Support Cit.", [vs[v]["citation_claim_support_rate"] * 100 for v in VARIANT_ORDER], "#2563eb"),
        ("Rec. Usefulness", [vs[v]["recommendation_usefulness_rate"] * 100 for v in VARIANT_ORDER], "#d97706"),
        ("Unresolved Rate", [vs[v]["unresolved_rate"] * 100 for v in VARIANT_ORDER], "#64748b"),
    ]
    for idx, (lbl, vals, col) in enumerate(metrics):
        bars = ax.bar(x + (idx - 1.5) * w, vals, w, label=lbl, color=col)
        for b in bars:
            h = b.get_height()
            ax.annotate(f"{h:.0f}%", xy=(b.get_x() + b.get_width() / 2, h),
                        xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(x)
    ax.set_xticklabels([VARIANT_LABELS[v] for v in VARIANT_ORDER])
    ax.set_ylim(0, 112)
    ax.set_ylabel("Percentage (%)")
    ax.set_title(f"Held-Out Qwen2.5-1.5B Quality Metrics (n={vs['Single_Qwen']['episodes']} fault episodes)")
    ax.legend(loc="upper right", ncol=2, frameon=True)
    fig.tight_layout()
    p1 = _OUT_DIR / "fig1_variant_comparison.png"
    fig.savefig(p1)
    plt.close(fig)
    paths.append(p1)

    # Figure 2: Per-fault accuracy heatmap + subgroup comparison
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6), dpi=180)
    faults = sorted(held["per_fault_accuracy"]["Single_Qwen"].keys())
    mat = np.array([
        [held["per_fault_accuracy"][v][f]["accuracy"] * 100 for v in VARIANT_ORDER]
        for f in faults
    ])
    im = ax1.imshow(mat, cmap="YlGnBu", vmin=0, vmax=100, aspect="auto")
    ax1.set_xticks(np.arange(len(VARIANT_ORDER)))
    ax1.set_xticklabels([VARIANT_LABELS[v].replace(" ", "\n") for v in VARIANT_ORDER], fontsize=8.5)
    ax1.set_yticks(np.arange(len(faults)))
    ax1.set_yticklabels([FAULT_NAMES.get(f, f) for f in faults], fontsize=8.5)
    ax1.set_title("Per-Fault Held-Out Accuracy (%)")
    for r_i, f in enumerate(faults):
        for c_i, v in enumerate(VARIANT_ORDER):
            info = held["per_fault_accuracy"][v][f]
            txt_col = "white" if mat[r_i, c_i] >= 55 else "#0f172a"
            ax1.text(c_i, r_i, f"{info['correct']}/{info['total']}\n({mat[r_i, c_i]:.0f}%)",
                     ha="center", va="center", color=txt_col, fontsize=8)
    fig.colorbar(im, ax=ax1, fraction=0.046, pad=0.04)

    # Panel B: Accuracy by subgroup
    subs = [s for s in ("compatible_precedent", "misleading_near_match", "unavailable_insufficient")
            if any(ep["subgroup"] == s for ep in held["episodes"])]
    sx = np.arange(len(subs))
    sw = 0.19
    for idx, v in enumerate(VARIANT_ORDER):
        s_accs = []
        for s in subs:
            sr = [ep for ep in held["episodes"] if ep["subgroup"] == s]
            s_accs.append(sum(1 for ep in sr if ep[v]["correct"]) / max(1, len(sr)) * 100.0)
        ax2.bar(sx + (idx - 1.5) * sw, s_accs, sw, label=VARIANT_LABELS[v])
    ax2.set_xticks(sx)
    ax2.set_xticklabels([s.replace("_", "\n") for s in subs], fontsize=8.5)
    ax2.set_ylim(0, 110)
    ax2.set_ylabel("Accuracy (%)")
    ax2.set_title("Subgroup Stratified Accuracy (Pool Parity Verified)")
    ax2.legend(fontsize=8, loc="upper right")
    fig.tight_layout()
    p2 = _OUT_DIR / "fig2_per_fault_heatmap_and_subgroup.png"
    fig.savefig(p2)
    plt.close(fig)
    paths.append(p2)

    # Figure 3: Calibration + Cost/Latency Tradeoff
    fig, (ax_c, ax_l) = plt.subplots(1, 2, figsize=(11.0, 4.4), dpi=180)
    ubins = ("low", "moderate", "high", "unresolved")
    bx = np.arange(len(ubins))
    dev_acc = []
    held_acc = []
    for u in ubins:
        db = dev["variant_summary"]["D2_Coordinated"]["uncertainty_bins"][u]
        hb = held["variant_summary"]["D2_Coordinated"]["uncertainty_bins"][u]
        dev_acc.append((db["empirical_accuracy"] or 0.0) * 100.0)
        held_acc.append((hb["empirical_accuracy"] or 0.0) * 100.0)
    ax_c.bar(bx - 0.18, dev_acc, 0.35, label="Dev Observed Acc.", color="#0ea5e9")
    ax_c.bar(bx + 0.18, held_acc, 0.35, label="Held-Out Observed Acc.", color="#0f766e")
    for idx, u in enumerate(ubins):
        cnt = held["variant_summary"]["D2_Coordinated"]["uncertainty_bins"][u]["count"]
        ax_c.text(idx + 0.18, held_acc[idx] + 2, f"n={cnt}", ha="center", fontsize=8)
    ax_c.set_xticks(bx)
    ax_c.set_xticklabels(ubins)
    ax_c.set_ylim(0, 115)
    ax_c.set_ylabel("Accuracy (%)")
    brier = vs["D2_Coordinated"].get("out_of_sample_brier")
    ece = vs["D2_Coordinated"].get("out_of_sample_ece")
    ax_c.set_title(f"D2 Uncertainty Calibration (Brier={brier}, ECE={ece})")
    ax_c.legend(fontsize=8.5)

    med_lats = [vs[v]["median_latency_ms"] / 1000.0 for v in VARIANT_ORDER]
    p95_lats = [vs[v]["p95_latency_ms"] / 1000.0 for v in VARIANT_ORDER]
    mean_calls = [vs[v]["mean_llm_calls"] for v in VARIANT_ORDER]
    lx = np.arange(len(VARIANT_ORDER))
    ax_l.bar(lx - 0.16, med_lats, 0.32, label="Median Latency (s)", color="#334155")
    ax_l.bar(lx + 0.16, p95_lats, 0.32, label="p95 Latency (s)", color="#94a3b8")
    for i, c in enumerate(mean_calls):
        ax_l.text(i, max(med_lats[i], p95_lats[i]) + 0.2, f"{c:.2f} calls", ha="center", fontsize=8)
    ax_l.set_xticks(lx)
    ax_l.set_xticklabels([VARIANT_LABELS[v].replace(" ", "\n") for v in VARIANT_ORDER], fontsize=8.5)
    ax_l.set_ylabel("Wall-Clock Latency (seconds)")
    ax_l.set_title("Coordination Cost: LLM Calls & Latency")
    ax_l.legend(fontsize=8.5)
    fig.tight_layout()
    p3 = _OUT_DIR / "fig3_calibration_and_latency.png"
    fig.savefig(p3)
    plt.close(fig)
    paths.append(p3)

    return paths


def generate_tables(
    det: Dict[str, Any],
    dev: Dict[str, Any],
    held: Dict[str, Any],
    archive_held: Dict[str, Any] | None,
) -> Dict[str, Path]:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    vs = held["variant_summary"]

    md_lines: List[str] = [
        "# Reproducible Paper Tables — Industrial Cognitive Digital Twin",
        "",
        "All tables below are generated directly from raw saved outputs by `python -m evaluation.runners.generate_paper_assets`.",
        "",
        "## Table 1: Anomaly Detection Baselines (Dev-Tuned vs Frozen Held-Out)",
        "",
        "| Detector | Split | Z-Thresh | TP | FP | FN | Precision | Recall | F1 | Healthy FP/hr | Median Delay (s) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    det_rows = [
        ("System A (Fixed 80 °C)", "dev", "80.0 °C", det["dev_system_a"]),
        ("System B (Tuned Best Z)", "dev", f"z>={det['selected_z_threshold']}", det["dev_system_b_tuned"]),
        ("System A (Fixed 80 °C)", "held_out", "80.0 °C", det["held_out_system_a"]),
        ("System B (Frozen Z)", "held_out", f"z>={det['selected_z_threshold']}", det["held_out_system_b_frozen"]),
    ]
    for name, sp, th, r in det_rows:
        md_lines.append(
            f"| {name} | {sp} | {th} | {r['tp_thermal']} | {r['fp']} | {r['fn_thermal']} | "
            f"{_pct(r['precision'])} | {_pct(r['recall'])} | {r['f1']:.3f} | {r['healthy_fp_per_hour']} | {r['median_delay_s']} |"
        )

    md_lines += [
        "",
        "## Table 2: Live Local Qwen2.5-1.5B Paired Variant Comparison (Held-Out)",
        "",
        f"Model: `{held['model']['model_family']}` (`seed={held['model']['seed']}`, `temperature={held['model']['temperature']}`, `prompt={held['model']['prompt_version']}`). Pool parity verified: `{held['pool_parity_all_verified']}`.",
        "",
        "| Variant | Episodes | Correct | Accuracy | Unresolved Rate | Acc. on Resolved | Citation Valid | Claim-Support Cit. | Rec. Useful | Mean Calls | Median ms | p95 ms |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for v in VARIANT_ORDER:
        r = vs[v]
        md_lines.append(
            f"| {VARIANT_LABELS[v]} | {r['episodes']} | {r['correct']} | {_pct(r['accuracy'])} | "
            f"{_pct(r['unresolved_rate'])} | {_pct(r['accuracy_on_resolved'])} | {_pct(r['citation_validity_rate'])} | "
            f"{_pct(r['citation_claim_support_rate'])} | {_pct(r['recommendation_usefulness_rate'])} | "
            f"{r['mean_llm_calls']:.2f} | {r['median_latency_ms']:.1f} | {r['p95_latency_ms']:.1f} |"
        )

    md_lines += [
        "",
        "## Table 3: Paired Contrasts & Reversals (Held-Out Exact Matched Episodes)",
        "",
        "| Contrast | Base Acc. | Target Acc. | Net Change (pp) | 95% Cluster CI (pp) | Useful Rev. | Harmful Rev. | McNemar p |",
        "| :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: |",
    ]
    for cname, cr in held["paired_contrasts"].items():
        ci_vals = cr["cluster_bootstrap_95ci_pp"]
        ci = f"[{ci_vals[0]:+.2f}, {ci_vals[1]:+.2f}]"
        md_lines.append(
            f"| {cr['contrast']} | {_pct(cr['base_accuracy'])} | {_pct(cr['target_accuracy'])} | "
            f"{cr['net_change_pp']:+.2f} | {ci} | {cr['improved_useful']} | {cr['worsened_harmful']} | {cr['exact_mcnemar_p']:.4g} |"
        )

    md_lines += [
        "",
        "## Table 4: Per-Fault Held-Out Accuracy Breakdown",
        "",
        "| Fault ID | Single Qwen | Coordinated (C) | Ordinary Exch (D1) | CVFKS Exch (D2) |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for fid in sorted(held["per_fault_accuracy"]["Single_Qwen"].keys()):
        cells = []
        for v in VARIANT_ORDER:
            info = held["per_fault_accuracy"][v][fid]
            cells.append(f"{info['correct']}/{info['total']} ({_pct(info['accuracy'])})")
        md_lines.append(f"| {fid} | " + " | ".join(cells) + " |")

    md_lines += [
        "",
        "## Table 5: Representative Held-Out Error & Abstention Cases",
        "",
        "| Episode | Fault | Subgroup | Expected | Single Qwen | Coord (C) | Ord Exch (D1) | CVFKS (D2) | D2 Claim Support |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for err in held.get("representative_errors", [])[:10]:
        md_lines.append(
            f"| {err['episode_id']} | {err['fault_id']} | {err['subgroup']} | {err['expected']} | "
            f"{err['Single_Qwen']} | {err['C_Coordinated']} | {err['D1_Coordinated']} | {err['D2_Coordinated']} | {err['D2_claim_ok']} |"
        )

    if archive_held is not None:
        avs = archive_held["variant_summary"]
        arch_audit = archive_held.get("traceability_audit") or {}
        trace_txt = (
            f"{arch_audit['traceable_diagnoses']}/{arch_audit['generated_diagnoses']}"
            if "traceable_diagnoses" in arch_audit
            else "N/A"
        )
        md_lines += [
            "",
            "## Table 6 (Separated): Archived Stage 11 Deterministic Substitute Benchmark (`archive_pilot_v1`)",
            "",
            "Kept explicitly separate from live Qwen inference (`DeterministicSystemCReasoner`).",
            "",
            "| Archived Substitute Variant | Correct / 60 | Accuracy | Unresolved | Transfer Coverage | Withholding Episodes | Traceable |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | :--- |",
            f"| C_Local_Only (Archived Substitute) | {avs['C']['correct']}/60 | {_pct(avs['C']['accuracy'])} | {avs['C']['unresolved']} | {_pct(avs['C']['transfer_coverage'])} | {avs['C']['withholding_episodes']} | {trace_txt} |",
            f"| D1_Ordinary_Exchange (Archived Substitute) | {avs['D1']['correct']}/60 | {_pct(avs['D1']['accuracy'])} | {avs['D1']['unresolved']} | {_pct(avs['D1']['transfer_coverage'])} | {avs['D1']['withholding_episodes']} | {trace_txt} |",
            f"| D2_CVFKS (Archived Substitute) | {avs['D2']['correct']}/60 | {_pct(avs['D2']['accuracy'])} | {avs['D2']['unresolved']} | {_pct(avs['D2']['transfer_coverage'])} | {avs['D2']['withholding_episodes']} | {trace_txt} |",
        ]

    md_lines += [
        "",
        "## Table 7: Human UI Decision-Support Usability Study",
        "",
        "**Status:** `PENDING_HUMAN_PARTICIPANTS` — See `documentations/UI_Evaluation_Study_Protocol.md`. Zero participant data fabricated.",
        "",
    ]

    md_path = _OUT_DIR / "paper_tables.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    # Minimal LaTeX table for Table 2
    tex_lines = [
        "% Auto-generated by evaluation/runners/generate_paper_assets.py",
        "\\begin{tabular}{lccccccc}",
        "\\hline",
        "Variant & Acc. & Unres. & Cit. Valid & Claim Supp. & Rec. Useful & Calls & Med. ms \\\\",
        "\\hline",
    ]
    for v in VARIANT_ORDER:
        r = vs[v]
        p_acc = _pct(r["accuracy"]).replace("%", "\\%")
        p_unr = _pct(r["unresolved_rate"]).replace("%", "\\%")
        p_cit = _pct(r["citation_validity_rate"]).replace("%", "\\%")
        p_sup = _pct(r["citation_claim_support_rate"]).replace("%", "\\%")
        p_rec = _pct(r["recommendation_usefulness_rate"]).replace("%", "\\%")
        tex_lines.append(
            f"{VARIANT_LABELS[v]} & {p_acc} & {p_unr} & {p_cit} & {p_sup} & {p_rec} & {r['mean_llm_calls']:.2f} & {r['median_latency_ms']:.1f} \\\\"
        )
    tex_lines += ["\\hline", "\\end{tabular}", ""]
    tex_path = _OUT_DIR / "paper_tables.tex"
    tex_path.write_text("\n".join(tex_lines), encoding="utf-8")
    return {"markdown": md_path, "latex": tex_path}


def main() -> None:
    det = json.loads((_QWEN_DIR / "detector_dev_heldout_results.json").read_text(encoding="utf-8"))
    dev = json.loads((_QWEN_DIR / "qwen_dev_results.json").read_text(encoding="utf-8"))
    held = json.loads((_QWEN_DIR / "qwen_held_out_results.json").read_text(encoding="utf-8"))
    arch_file = _ARCHIVE_DIR / "held_out_results.json"
    archive_held = json.loads(arch_file.read_text(encoding="utf-8")) if arch_file.exists() else None

    figs = generate_figures(det, dev, held)
    tabs = generate_tables(det, dev, held, archive_held)
    print("Generated figures:", [str(p) for p in figs])
    print("Generated tables:", {k: str(v) for k, v in tabs.items()})


if __name__ == "__main__":
    main()
