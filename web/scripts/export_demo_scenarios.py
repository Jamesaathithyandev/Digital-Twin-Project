"""Export a reproducible, read-only classroom replay from the project simulator."""

from datetime import datetime
import json
from pathlib import Path

from digital_twin.features.simulation.classroom import START, DURATION, CHANNELS, scenario_generators


def main() -> None:
    cases = scenario_generators()
    start = datetime.fromisoformat(START)
    series = {}
    for name, generator in cases.items():
        frames = [[None] * len(CHANNELS) for _ in range(DURATION)]
        for reading in generator.generate():
            elapsed = datetime.fromisoformat(reading.observed_at) - start
            frames[int(elapsed.total_seconds())][CHANNELS.index(reading.channel)] = reading.value
        series[name] = frames

    output = Path(__file__).resolve().parents[1] / "src/features/simulation_demo/scenarioReadings.json"
    lines = [
        f"  {json.dumps(name)}: {json.dumps(frames, separators=(', ', ': '))}"
        for name, frames in series.items()
    ]
    output.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


def export_comparison() -> None:
    root = Path(__file__).resolve().parents[2]
    report = root / "evaluation/results/held_out_results.json"
    data = json.loads(report.read_text(encoding="utf-8-sig"))
    comparison = {
        "identicalPools": data["pool_parity_verified_pairs"],
        "modelIsSubstitute": data["model"]["model_is_substitute"],
        "variants": {
            name: {key: stats[key] for key in ("episodes", "correct")}
            for name, stats in data["variant_summary"].items()
        },
        "pValueAgainstLocal": data["paired_contrasts"]["C_vs_D2"]["exact_mcnemar_p"],
    }
    target = root / "web/src/features/simulation_demo/pilotComparison.json"
    target.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
    export_comparison()
