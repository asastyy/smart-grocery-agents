"""Repeat the household workflow offline. Run from the repository root."""
import argparse
import json
import platform
import sys
from math import ceil
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from smart_grocery.catalog.reviewed import reviewed_planning_recipes
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.timing import CalculationTimer
from smart_grocery.workflow.golden import load_golden_case
from smart_grocery.workflow.integration import run_integration_workflow


def benchmark(days, repeats, golden=False):
    case, mock = load_golden_case()
    if golden:
        days = case.days
        recipes, inventory = case.recipes, case.inventory
    else:
        case.profile.allergies = []
        case.profile.max_cooking_time = 2000
        recipes, inventory = reviewed_planning_recipes(), []
    rows = []
    for i in range(repeats + 1):
        provider = mock if golden else expanded_snapshot_provider()
        try:
            with CalculationTimer("offline") as timer:
                result = run_integration_workflow(
                    case.profile, inventory, recipes, provider, days=days, mock_planner=True,
                )
        finally:
            if not golden:
                provider.close()
        if i:
            rows.append(dict(ms=round(timer.ms, 4), valid=result.valid,
                             meals=len(result.plan.meals) if result.plan else 0,
                             attempts=result.attempts,
                             issues=sorted({v.code for v in result.violations})))
    times = sorted(row["ms"] for row in rows)
    return dict(source="golden" if golden else "snapshot", days=days, recipes=len(recipes), p50_ms=median(times),
                p95_ms=times[ceil(.95 * repeats) - 1], max_ms=max(times),
                complete=sum(r["meals"] == days * 2 for r in rows),
                valid=sum(r["valid"] for r in rows), responses=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    report = dict(python=platform.python_version(), system=platform.system(),
                  mode="offline", runs=args.runs, warmup=1, scenarios=[])
    for days in (1, 3, 7, None):
        scenario = benchmark(days, args.runs, golden=days is None)
        report["scenarios"].append(scenario)
        print({k: v for k, v in scenario.items() if k != "responses"}, flush=True)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
