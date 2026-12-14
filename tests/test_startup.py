"""Startup smoke test for backend entry point.

CDT Checkpoint 01B.
Verifies in-process startup check and subprocess execution from a fresh process.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

# Add backend/src to sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _PROJECT_ROOT / "backend" / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from digital_twin.app.main import get_app_info, startup_check


class TestBackendStartup(unittest.TestCase):
    """Smoke test verifying backend entry point and startup check."""

    def test_get_app_info(self) -> None:
        info = get_app_info()
        self.assertEqual(info["app"], "digital_twin")
        self.assertEqual(info["status"], "ready")
        self.assertEqual(info["version"], "0.1.0")

    def test_startup_check_in_process(self) -> None:
        result = startup_check()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["app"], "digital_twin")
        self.assertEqual(result["version"], "0.1.0")
        self.assertEqual(result["storage_mode"], "provisional_in_memory")

    def test_startup_check_fresh_process(self) -> None:
        """Run the entry point from a fresh Python subprocess."""
        env = dict(subprocess.os.environ)
        # Ensure PYTHONPATH includes backend/src
        existing_pythonpath = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            str(_SRC_DIR)
            + (subprocess.os.pathsep + existing_pythonpath if existing_pythonpath else "")
        )

        proc = subprocess.run(
            [sys.executable, "-m", "digital_twin.app.main"],
            capture_output=True,
            text=True,
            cwd=str(_PROJECT_ROOT),
            env=env,
        )

        self.assertEqual(
            proc.returncode,
            0,
            f"Process failed with code {proc.returncode}.\nStderr: {proc.stderr}",
        )

        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["app"], "digital_twin")
        self.assertEqual(data["storage_mode"], "provisional_in_memory")


if __name__ == "__main__":
    unittest.main()
