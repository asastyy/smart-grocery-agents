"""Evaluate retail matching against independently authored manual labels."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from smart_grocery.retail.matching import SPECS, match_product


def load_products(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    products: dict[str, dict] = {}
    for record in data["records"]:
        content = record.get("response", {}).get("content", [])
        if not content or content[0].get("type") != "text":
            continue
        payload = json.loads(content[0]["text"])
        for item in payload.get("data", {}).get("items", []):
            products.setdefault(str(item["id"]), item)
    return products


def load_labels(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def validate_labels(labels: list[dict[str, str]]) -> list[dict[str, str]]:
    if not labels:
        raise ValueError("Source labels cannot be empty")
    seen = set()
    result = []
    for raw in labels:
        row = {key: str(value or '').strip() for key, value in raw.items() if key is not None}
        key = (row.get('ingredient_id'), row.get('product_id'))
        if key in seen:
            raise ValueError("Duplicate source pair")
        if key[0] not in SPECS or not key[1] or not key[1].isdigit():
            raise ValueError("Unknown ingredient or invalid product identity")
        if row.get('expected') not in {'accepted', 'review', 'rejected'} or not row.get('basis'):
            raise ValueError("Every source pair needs a valid expected label and basis")
        seen.add(key)
        result.append(row)
    return result


def apply_review(labels: list[dict[str, str]], review_path: Path) -> tuple[list[dict[str, str]], int]:
    review_rows = load_labels(review_path)
    if len(review_rows) < 15:
        raise ValueError("Independent review must contain at least 15 distinct pairs")
    allowed = {"accepted", "review", "rejected"}
    # Copy rows: applying a review must never mutate the source annotation set.
    by_key = {(row["ingredient_id"], row["product_id"]): dict(row) for row in labels}
    seen = set()
    for row in review_rows:
        expected = (row.get("reviewer_expected") or "").strip()
        basis = (row.get("reviewer_basis") or "").strip()
        if expected not in allowed or not basis:
            raise ValueError("Every reviewed pair needs reviewer_expected and reviewer_basis")
        key = ((row.get("ingredient_id") or "").strip(), (row.get("product_id") or "").strip())
        if key in seen:
            raise ValueError("Duplicate reviewed pair; review needs distinct pairs")
        if key not in by_key:
            raise ValueError(f"Reviewed pair {key!r} is absent from the source labels")
        seen.add(key)
        before = by_key[key]
        before.update(source_expected=before['expected'], source_basis=before['basis'],
                      expected=expected, basis=f"independent_review: {basis}")
    return list(by_key.values()), len(seen)


def evaluate(labels_path: Path, capture_path: Path, review_path: Path | None = None) -> dict:
    products = load_products(capture_path)
    labels = validate_labels(load_labels(labels_path))
    review_applied = 0
    if review_path is not None:
        labels, review_applied = apply_review(labels, review_path)
    rows = []
    confusion: Counter[tuple[str, str]] = Counter()
    by_ingredient: defaultdict[str, list[dict]] = defaultdict(list)
    for label in labels:
        product = products.get(str(label["product_id"]))
        if not product:
            raise ValueError(f"Product {label['product_id']} is missing from capture")
        prediction = match_product(label["ingredient_id"], product["name"])
        row = {**label, "title": product["name"], "predicted": prediction.status,
               "method": prediction.method, "prediction_reason": prediction.reason,
               "source_url": product.get("url")}
        rows.append(row)
        by_ingredient[label["ingredient_id"]].append(row)
        confusion[(label["expected"], prediction.status)] += 1

    expected_accepted = sum(row["expected"] == "accepted" for row in rows)
    predicted_accepted = sum(row["predicted"] == "accepted" for row in rows)
    true_accepted = sum(row["expected"] == row["predicted"] == "accepted" for row in rows)
    metrics = {
        "sample_size": len(rows),
        "independent_review_applied": review_applied,
        "expected_counts": dict(Counter(row["expected"] for row in rows)),
        "predicted_counts": dict(Counter(row["predicted"] for row in rows)),
        "accuracy": round(sum(row["expected"] == row["predicted"] for row in rows) / len(rows), 4),
        "accepted_precision": round(true_accepted / predicted_accepted, 4) if predicted_accepted else None,
        "accepted_recall": round(true_accepted / expected_accepted, 4) if expected_accepted else None,
        "false_accepts": sum(row["expected"] != "accepted" and row["predicted"] == "accepted" for row in rows),
        "manual_review_share": round(sum(row["predicted"] == "review" for row in rows) / len(rows), 4),
        "confusion_matrix": {expected: {actual: confusion[(expected, actual)] for actual in ("accepted", "review", "rejected")}
                             for expected in ("accepted", "review", "rejected")},
        "by_ingredient": {
            ingredient: {
                "sample_size": len(items),
                "accuracy": round(sum(x["expected"] == x["predicted"] for x in items) / len(items), 4),
                "false_accepts": sum(x["expected"] != "accepted" and x["predicted"] == "accepted" for x in items),
            }
            for ingredient, items in sorted(by_ingredient.items())
        },
        "errors": [row for row in rows if row["expected"] != row["predicted"]],
    }
    return {
        "status": "review_file_applied" if review_applied else "provisional_without_independent_review",
        "scope": "Ingredient identity by title; packaging, units, stock and allergy safety are separate checks",
        "holdout_status": "not_established; do not claim an unseen test set",
        "human_authorship": "must be confirmed by the team; cannot be inferred from a CSV",
        "provenance": {
            "labels_sha256": hashlib.sha256(labels_path.read_bytes()).hexdigest(),
            "capture_sha256": hashlib.sha256(capture_path.read_bytes()).hexdigest(),
            "review_sha256": hashlib.sha256(review_path.read_bytes()).hexdigest() if review_path else None,
        },
        "metrics": metrics, "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", type=Path, default=ROOT / "data/evaluation/matching_annotations.csv")
    parser.add_argument("--capture", type=Path, default=ROOT / "fixtures/retail/vkusvill_capture_expanded.json")
    parser.add_argument("--review", type=Path, help="Completed independent review CSV")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.labels, args.capture, args.review)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["metrics"], ensure_ascii=False, indent=2))
