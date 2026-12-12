"""Synthetic-only validation of the prospective evaluation gate, not human labels."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def module():
    spec = importlib.util.spec_from_file_location('blind_evaluation', ROOT / 'scripts/evaluate_blind_matching_batch.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def write_csv(path, rows):
    with path.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)


def synthetic_batch(tmp_path, m):
    batch = tmp_path / 'batch'; batch.mkdir()
    rows = [{'number': str(i), 'ingredient_id': 'rice', 'product_id': str(i),
             'source_title': 'Рис сухой', 'reviewer_expected': '', 'reviewer_basis': ''} for i in range(1, 22)]
    write_csv(batch / 'review_template.csv', rows)
    (batch / 'evidence.json').write_text('[]')
    capture = tmp_path / 'capture.json'
    items = [{'id': i, 'name': 'Рис сухой', 'url': f'https://example.com/{i}'} for i in range(1, 22)]
    capture.write_text(json.dumps({'records': [{'response': {'content': [{'type': 'text', 'text': json.dumps({'data': {'items': items}})}]}}]}))
    manifest = {'pairs': 21, 'batch_date': 'synthetic-test',
                'matcher_sha256': m.digest(ROOT / 'src/smart_grocery/retail/matching.py'),
                'capture_sha256': m.digest(capture), 'evidence_sha256': m.digest(batch / 'evidence.json'),
                'review_template_sha256': m.digest(batch / 'review_template.csv')}
    (batch / 'manifest.json').write_text(json.dumps(manifest))
    completed = [dict(r, reviewer_expected='accepted', reviewer_basis='SYNTHETIC TEST ONLY; NOT A HUMAN LABEL') for r in rows]
    review = tmp_path / 'review.csv'; write_csv(review, completed)
    return batch, capture, review, completed, manifest


@pytest.mark.parametrize('kind', ['empty_label', 'empty_basis', 'duplicate', 'missing_row',
                                 'changed_evidence_field', 'changed_capture', 'changed_evidence',
                                 'changed_template', 'changed_matcher', 'missing_reviewer'])
def test_invalid_or_incomplete_review_never_runs_predictions(tmp_path, monkeypatch, kind):
    m = module(); batch, capture, review, rows, manifest = synthetic_batch(tmp_path, m)
    reviewer = 'SYNTHETIC_TEST_NOT_A_HUMAN'
    if kind == 'empty_label': rows[0]['reviewer_expected'] = ''
    elif kind == 'empty_basis': rows[0]['reviewer_basis'] = ''
    elif kind == 'duplicate': rows[-1] = dict(rows[0])
    elif kind == 'missing_row': rows.pop()
    elif kind == 'changed_evidence_field': rows[0]['source_title'] = 'Другое название'
    elif kind == 'changed_capture': capture.write_text('{}')
    elif kind == 'changed_evidence': (batch / 'evidence.json').write_text('[1]')
    elif kind == 'changed_template': (batch / 'review_template.csv').write_text('')
    elif kind == 'changed_matcher':
        manifest['matcher_sha256'] = 'changed'
        (batch / 'manifest.json').write_text(json.dumps(manifest))
    else: reviewer = ''
    write_csv(review, rows)
    monkeypatch.setattr(m.runpy, 'run_path', lambda *a, **k: pytest.fail('Predictions ran before validation'))
    with pytest.raises(ValueError): m.evaluate_batch(batch, capture, review, reviewer)


def test_valid_synthetic_review_computes_metrics_with_provenance(tmp_path):
    m = module(); batch, capture, review, _, manifest = synthetic_batch(tmp_path, m)
    result = m.evaluate_batch(batch, capture, review, 'SYNTHETIC_TEST_NOT_A_HUMAN')
    assert result['metrics']['sample_size'] == 21
    assert result['metrics']['accepted_precision'] == 1
    assert result['metrics']['independent_review_applied'] == 21
    assert result['provenance']['matcher_sha256'] == manifest['matcher_sha256']
    assert result['provenance']['review_sha256'] == m.digest(review)
    assert 'declared' in result['human_authorship']
