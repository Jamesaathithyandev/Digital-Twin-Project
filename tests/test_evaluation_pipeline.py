"""Focused verification tests for Stage 11 reproducible research evaluation pipeline."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from evaluation.runners.cohort_builder import build_split_cohort
from evaluation.runners.runner import run_split_evaluation, verify_label_isolation
from evaluation.runners.stats import exact_mcnemar_two_sided


class TestStage11EvaluationPipeline(unittest.TestCase):
    """Verify label isolation, split disjointness, exact McNemar math, and held-out pipeline."""

    def test_splits_disjoint_and_labels_isolated(self) -> None:
        dev_specs, dev_labels = build_split_cohort("dev")
        held_specs, held_labels = build_split_cohort("held_out")

        # Expected CDT-DOC-016 cohort allocations
        self.assertEqual(sum(1 for e in dev_specs if e.subgroup != "healthy"), 18)
        self.assertEqual(sum(1 for e in dev_specs if e.subgroup == "healthy"), 6)
        self.assertEqual(sum(1 for e in held_specs if e.subgroup != "healthy"), 60)
        self.assertEqual(sum(1 for e in held_specs if e.subgroup == "healthy"), 18)

        # Disjoint parent replay families across dev and held-out
        dev_fams = {e.replay_family_id for e in dev_specs}
        held_fams = {e.replay_family_id for e in held_specs}
        self.assertEqual(len(dev_fams & held_fams), 0)

        # Zero label leakage into blind inputs
        self.assertEqual(verify_label_isolation(dev_specs)["violations"], 0)
        self.assertEqual(verify_label_isolation(held_specs)["violations"], 0)
        self.assertEqual(len(held_labels), 78)
        self.assertEqual(len(dev_labels), 24)

    def test_exact_mcnemar_math_matches_known_values(self) -> None:
        # Equal discordant pairs -> p = 1.0
        self.assertEqual(exact_mcnemar_two_sided(3, 3), 1.0)
        # 8 improved vs 0 worsened -> 2 * (0.5^8) = 0.0078125
        self.assertAlmostEqual(exact_mcnemar_two_sided(8, 0), 0.007812, places=6)

    def test_dev_pilot_evaluation_runs_with_pool_parity_and_traceability(self) -> None:
        dev_res = run_split_evaluation("dev")
        self.assertEqual(dev_res["fault_episodes"], 18)
        self.assertEqual(dev_res["scheduled_primary_diagnostic_runs"], 54)
        self.assertEqual(dev_res["technical_failures"], 0)
        self.assertEqual(dev_res["pool_parity_verified_pairs"], 18)
        self.assertEqual(dev_res["traceability_nfr08"]["traceability_rate"], 1.0)
        self.assertTrue(dev_res["model"]["model_is_substitute"])

    def test_held_out_d1_is_identical_across_independent_processes_and_hash_seeds(self) -> None:
        """Verify D1, C, and D2 produce identical per-episode decisions across independent processes."""
        script = (
            "import json\n"
            "from evaluation.runners.runner import run_split_evaluation\n"
            "res = run_split_evaluation('held_out')\n"
            "print(json.dumps({\n"
            "    'C': res['variant_summary']['C']['correct'],\n"
            "    'D1': res['variant_summary']['D1']['correct'],\n"
            "    'D2': res['variant_summary']['D2']['correct'],\n"
            "    'episodes': [(e['episode_id'], e['D1']['predicted_cause'], e['D1']['pool_hash']) for e in res['episodes']],\n"
            "}))\n"
        )
        outputs = []
        for seed in ("101", "202"):
            env = os.environ.copy()
            env["PYTHONHASHSEED"] = seed
            env["PYTHONPATH"] = f"{_REPO_ROOT / 'backend' / 'src'};{_REPO_ROOT}"
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                check=True,
                env=env,
            )
            outputs.append(json.loads(proc.stdout))

        self.assertEqual(outputs[0]["C"], outputs[1]["C"])
        self.assertEqual(outputs[0]["D1"], outputs[1]["D1"])
        self.assertEqual(outputs[0]["D2"], outputs[1]["D2"])
        self.assertEqual(outputs[0]["episodes"], outputs[1]["episodes"])
        self.assertEqual(outputs[0]["D1"], 43)
        self.assertEqual(outputs[0]["C"], 47)
        self.assertEqual(outputs[0]["D2"], 51)


if __name__ == "__main__":
    unittest.main()
