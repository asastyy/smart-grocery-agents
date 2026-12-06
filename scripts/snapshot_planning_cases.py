"""Print stable comparison inputs; no model calls or credentials required."""
import json
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from smart_grocery.workflow.planning_cases import SCENARIOS, snapshot_planning_case

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write snapshot JSON to this path")
    args = parser.parse_args()
    result = json.dumps([snapshot_planning_case(name) for name in SCENARIOS],
                        ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result, end="")
