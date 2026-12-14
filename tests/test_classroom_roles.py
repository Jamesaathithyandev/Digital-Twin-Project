import unittest
from unittest.mock import patch

from digital_twin.features.simulation.role_demo import run_roles


class TestClassroomRoles(unittest.TestCase):
    def test_recommendation_receives_the_diagnosis_and_verified_evidence(self):
        def select_first(task, evidence, options, references):
            choice = options[0]
            citation = references[choice][0]
            self.assertIn(citation, evidence)
            return {"choice": choice, "evidence": citation}

        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=select_first) as model:
            report = run_roles("heat")

        self.assertIsNone(report["error"])
        self.assertEqual(report["samples"], 96)
        self.assertEqual(report["coverage"], 1)
        self.assertTrue(report["sources"])
        self.assertEqual(model.call_count, 2)
        self.assertNotIn("hypothesis", model.call_args_list[0].args[1])
        self.assertEqual(model.call_args_list[1].args[1]["hypothesis"], report["diagnosis"]["choice"])
        self.assertIn(report["recommendation"]["evidence"], report["ledger"])

    def test_missing_model_preserves_measurements_and_missing_sample_evidence(self):
        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=OSError("offline")):
            report = run_roles("dropout")

        self.assertEqual(report["samples"], 87)
        self.assertEqual(report["coverage"], 0.5)
        self.assertIn("5/10 samples", report["ledger"]["temperature"])
        self.assertTrue(report["sources"])
        self.assertTrue(report["error"])
        self.assertIsNone(report["diagnosis"])
        self.assertIsNone(report["recommendation"])

