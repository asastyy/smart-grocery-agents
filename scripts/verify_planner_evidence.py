"""Verify published experiment integrity without credentials or network."""
import gzip
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "fixtures/evaluation/planner"


def verify(directory=DIRECTORY):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    summary = []
    final = None
    for entry in manifest["files"]:
        if Path(entry["file"]).name != entry["file"]:
            raise ValueError("Invalid evidence path")
        raw = (directory / entry["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("Evidence checksum mismatch")
        text = gzip.decompress(raw).decode("utf-8")
        if re.search(r"AIza[\w-]{25,}|gsk_[\w-]{20,}|sk-[\w-]{20,}|[\w.+-]+@[\w.-]+\.[a-z]{2,}", text):
            raise ValueError("Possible credential or personal contact in evidence")
        rows = json.loads(text)
        if len(rows) != entry["rows"]:
            raise ValueError("Row count mismatch")
        for row in rows:
            if row["input"]["input"]["profile"]["user_id"] != "golden-demo":
                raise ValueError("Unexpected profile provenance")
            if row["mode"] == "gemini" and row["result"] and row["result"]["plan"]:
                allowed = {r["recipe_id"] for r in row["input"]["candidates"]}
                if not all(m["recipe_id"] in allowed for m in row["result"]["plan"]["meals"]):
                    raise ValueError("Result contains unknown recipe")
        if sum(r["api_calls"] for r in rows) != entry["api_calls"]:
            raise ValueError("Call count mismatch")
        if sum(r["error"] is not None for r in rows) != entry["errors"]:
            raise ValueError("Error count mismatch")
        summary.append({"file": entry["file"], "rows": len(rows), "api_calls": entry["api_calls"]})
        if entry["file"] == "planner_comparison_final.json.gz":
            final = rows
    if final is None:
        raise ValueError("Final experiment missing")
    for name in {r["scenario"] for r in final}:
        pair = [r for r in final if r["scenario"] == name]
        if len(pair) != 2 or pair[0]["input"] != pair[1]["input"]:
            raise ValueError("Comparison inputs differ")
    example = json.loads((directory / "example.json").read_text(encoding="utf-8"))
    ordinary = next(row for row in final if row["scenario"] == "ordinary" and row["mode"] == "gemini")
    if example["input"] != ordinary["input"] or example["output"] != ordinary["result"]["plan"]:
        raise ValueError("Example differs from recorded result")
    return summary


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
