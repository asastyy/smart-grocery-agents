"""Evaluate a frozen batch only after all independent human labels are supplied."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import runpy
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


def evaluate_batch(batch: Path, capture: Path, review: Path, reviewer: str):
    manifest = json.loads((batch / 'manifest.json').read_text())
    if manifest['matcher_sha256'] != digest(ROOT / 'src/smart_grocery/retail/matching.py'):
        raise ValueError('Matcher changed after batch freeze; do not claim a prospective test')
    for file, field in [('evidence.json', 'evidence_sha256'), ('review_template.csv', 'review_template_sha256')]:
        if digest(batch / file) != manifest[field]:
            raise ValueError('Frozen evidence or template changed')
    if digest(capture) != manifest['capture_sha256']:
        raise ValueError('Frozen source capture changed')
    original = read_csv(batch / 'review_template.csv')
    completed = read_csv(review)
    if not reviewer.strip() or len(completed) != manifest['pairs']:
        raise ValueError('Reviewer and all frozen pairs are required')
    expected = {r['number']: r for r in original}
    seen = set()
    labels = []
    for row in completed:
        number = row.get('number')
        if number not in expected or number in seen:
            raise ValueError('Duplicate or unknown review row')
        seen.add(number)
        frozen = expected[number]
        if set(row) != set(frozen) or any(row[k] != v for k, v in frozen.items() if k not in {'reviewer_expected', 'reviewer_basis'}):
            raise ValueError('Review must preserve the frozen product evidence')
        answer, basis = row['reviewer_expected'].strip(), row['reviewer_basis'].strip()
        if answer not in {'accepted', 'review', 'rejected'} or not basis:
            raise ValueError('All pairs need a human label and a reason; predictions not computed')
        labels.append({'ingredient_id': row['ingredient_id'], 'product_id': row['product_id'],
                       'expected': answer, 'basis': basis})
    # No matcher import or prediction occurs before the entire review is validated.
    evaluator = runpy.run_path(str(ROOT / 'scripts/evaluate_matching.py'))['evaluate']
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'human_labels.csv'
        with path.open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=['ingredient_id', 'product_id', 'expected', 'basis'])
            writer.writeheader(); writer.writerows(labels)
        result = evaluator(path, capture)
    result.update(status='frozen_batch_evaluated_after_human_review',
                  holdout_status='Prospective frozen batch; small stratified convenience sample, not a representative market estimate',
                  human_authorship='Reviewer identity declared by submitter; labels must originate from the human review',
                  reviewer=reviewer.strip())
    result['provenance'].update(review_sha256=digest(review), manifest_sha256=digest(batch / 'manifest.json'),
                                matcher_sha256=manifest['matcher_sha256'], batch_date=manifest['batch_date'])
    result['metrics']['independent_review_applied'] = len(labels)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--review', type=Path, required=True)
    parser.add_argument('--reviewer', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        report = evaluate_batch(args.batch, args.capture, args.review, args.reviewer)
    except ValueError as error:
        parser.exit(2, f'{error}\n')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: report['metrics'][k] for k in ['sample_size', 'accuracy', 'accepted_precision', 'accepted_recall', 'false_accepts']}, ensure_ascii=False))
