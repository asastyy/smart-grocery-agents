"""Export original synthetic experiment records with secret screening and hashes."""
import gzip
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures/evaluation/planner"
FILES = ("planner_comparison_final.json", "planner_comparison_repeats.json",
         "planner_comparison_critic.json", "planner_comparison_reviewed.json",
         "planner_quality_context.json")


def export():
    DEST.mkdir(parents=True, exist_ok=True)
    manifest = {"experiment_date": "2026-12-06", "data_kind": "synthetic_profiles_and_stock",
                "model": "gemini-3.5-flash-lite", "files": []}
    prepared = []
    for name in FILES:
        raw = (ROOT / "outputs" / name).read_bytes()
        rows = json.loads(raw)
        text = json.dumps(rows, ensure_ascii=False, sort_keys=True)
        if re.search(r"AIza[\w-]{25,}|gsk_[\w-]{20,}|sk-[\w-]{20,}", text):
            raise ValueError("Possible secret in experiment record")
        clean = json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8")
        target = DEST / (name + ".gz")
        compressed = gzip.compress(clean, mtime=0)
        prepared.append((target, compressed))
        manifest["files"].append({"file": target.name, "rows": len(rows),
            "experiment_date": "2026-12-09" if name == "planner_quality_context.json" else "2026-12-06",
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "sha256": hashlib.sha256(compressed).hexdigest(),
            "api_calls": sum(row["api_calls"] for row in rows),
            "errors": sum(row["error"] is not None for row in rows)})
    for target, content in prepared:
        target.write_bytes(content)
    final_rows = json.loads((ROOT / "outputs/planner_comparison_final.json").read_bytes())
    ordinary = next(row for row in final_rows if row["scenario"] == "ordinary" and row["mode"] == "gemini")
    example = {"provenance": "Extracted parsed result; full HTTP request and response were not captured",
               "experiment_date": "2026-12-06", "model": manifest["model"],
               "input": ordinary["input"], "output": ordinary["result"]["plan"],
               "api_calls": ordinary["api_calls"], "fallback": ordinary["fallback"],
               "error": ordinary["error"]}
    (DEST / "example.json").write_text(json.dumps(example, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (DEST / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    export()
