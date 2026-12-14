"""Smallest Python backend entry point and startup verification.

CDT Checkpoint 01B.
Standard library only; no external dependencies required.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict

# Ensure backend/src is in sys.path when invoked directly as a script file
_SRC_DIR = Path(__file__).resolve().parent.parent.parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))


def get_app_info() -> Dict[str, Any]:
    """Return core application metadata."""
    return {
        "app": "digital_twin",
        "version": "0.1.0",
        "status": "ready",
        "environment": "development",
    }


def startup_check() -> Dict[str, Any]:
    """Execute startup validation and return verified status dictionary.

    Validates that:
    - Application metadata resolves.
    - Python runtime satisfies minimum version (>= 3.10).
    - Storage mode is identified (provisional until PostgreSQL is connected).
    """
    version_info = sys.version_info
    if version_info.major < 3 or (version_info.major == 3 and version_info.minor < 10):
        return {
            "status": "error",
            "error": f"Python >= 3.10 required, current: {sys.version}",
        }

    info = get_app_info()
    return {
        "status": "ok",
        "app": info["app"],
        "version": info["version"],
        "environment": info["environment"],
        "runtime": f"Python {version_info.major}.{version_info.minor}.{version_info.micro}",
        "storage_mode": "provisional_in_memory",
        "features_active": [],
    }


def main() -> int:
    """CLI entry point for backend startup check."""
    result = startup_check()
    output = json.dumps(result, indent=2)
    print(output)
    if result.get("status") == "ok":
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
