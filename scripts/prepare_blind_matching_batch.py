"""Freeze new public product evidence without importing or running the matcher."""
from __future__ import annotations

import argparse
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import random
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
INGREDIENTS = ('rice', 'egg', 'chicken_breast', 'milk', 'tomato', 'olive_oil', 'ground_beef')
NAMES = {'rice': 'Сухой рис', 'egg': 'Сырые куриные яйца',
         'chicken_breast': 'Сырая куриная грудка без кости', 'milk': 'Обычное коровье молоко',
         'tomato': 'Свежие помидоры, конкретный рецепт не задан',
         'olive_oil': 'Оливковое масло как самостоятельный продукт',
         'ground_beef': 'Сырой говяжий фарш без добавок другого мяса'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text(value):
    return ' '.join(unescape(re.sub(r'<[^>]*>', ' ', str(value or ''))).split())


def payload(record):
    response = record['response']
    result = response.get('structuredContent')
    if result is None:
        result = json.loads('\n'.join(b.get('text', '') for b in response.get('content', []) if b.get('type') == 'text'))
    return result.get('data', result)


def products(data):
    values = list(data.get('items', []))
    for key in ('product', 'item'):
        if isinstance(data.get(key), dict) and 'id' in data[key]:
            values.append(data[key])
    if 'id' in data and 'name' in data:
        values.append(data)
    return values


def prepare(capture: Path, output: Path, *, seed: int = 20261212, per_group: int = 3):
    if output.exists():
        raise ValueError('Refusing to overwrite a frozen batch')
    known = set()
    previous = {}
    for path in sorted((ROOT / 'fixtures/retail').glob('*capture*.json')):
        if path.resolve() == capture.resolve():
            continue
        previous[str(path.relative_to(ROOT))] = sha(path)
        for record in json.loads(path.read_text())['records']:
            known.update(str(p['id']) for p in products(payload(record)))
    source = json.loads(capture.read_text())
    grouped = {key: {} for key in INGREDIENTS}
    for record in source['records']:
        key = record['ingredient_id']
        if key not in grouped:
            raise ValueError('Unexpected ingredient group')
        for product in products(payload(record)):
            pid = str(product['id'])
            if pid not in known:
                grouped[key].setdefault(pid, (product, record))
    selected = []
    used = set()
    for key in INGREDIENTS:
        eligible = sorted((pid for pid in grouped[key] if pid not in used), key=int)
        if len(eligible) < per_group:
            raise ValueError(f'Not enough new unique products for {key}')
        ids = random.Random(f'{seed}:{key}').sample(eligible, per_group)
        for pid in ids:
            used.add(pid)
            product, record = grouped[key][pid]
            composition = '\n'.join(text(p.get('value')) for p in product.get('properties', [])
                                    if text(p.get('name')).casefold().startswith('состав'))
            selected.append({'ingredient_id': key, 'ingredient': NAMES[key], 'product_id': pid,
                             'source_title': text(product['name']), 'source_url': product.get('url'),
                             'source_description': text(product.get('description')),
                             'source_composition': composition, 'retrieved_at': record['retrieved_at'],
                             'sale_unit': text(product.get('unit')),
                             'weight_value': (product.get('weight') or {}).get('value'),
                             'weight_unit': (product.get('weight') or {}).get('unit'),
                             'query': record['arguments'], 'reviewer_expected': '', 'reviewer_basis': ''})
    random.Random(f'{seed}:presentation').shuffle(selected)
    for n, item in enumerate(selected, 1):
        item['number'] = n
    output.mkdir(parents=True)
    evidence = output / 'evidence.json'
    evidence.write_text(json.dumps(selected, ensure_ascii=False, indent=2) + '\n')
    fields = ['number', 'ingredient_id', 'product_id', 'source_title', 'source_url',
              'source_composition', 'source_description', 'retrieved_at', 'reviewer_expected', 'reviewer_basis']
    with (output / 'review_template.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        for item in selected:
            writer.writerow({k: ("'" + str(item[k]) if str(item[k]).lstrip().startswith(('=', '+', '-', '@')) else item[k]) for k in fields})
    manifest = {'status': 'frozen_awaiting_independent_human_labels', 'batch_date': '2026-12-12',
                'matcher_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                'matcher_sha256': sha(ROOT / 'src/smart_grocery/retail/matching.py'),
                'capture_sha256': sha(capture), 'evidence_sha256': sha(evidence),
                'review_template_sha256': sha(output / 'review_template.csv'),
                'preparation_script_sha256': sha(Path(__file__)), 'previous_captures': previous,
                'excluded_previous_product_ids': sorted(known, key=int),
                'seed': seed, 'per_group': per_group, 'pairs': len(selected),
                'new_candidates_by_group': {k: len(v) for k, v in grouped.items()},
                'selection': 'Fixed ingredient queries; popularity page 2; exclude every previously captured SKU; seeded random sample within group',
                'selection_uses_predictions': False, 'predictions_computed': False, 'labels_filled': 0,
                'scope': 'Title/description/composition identity; packaging, availability and allergy safety assessed separately',
                'limits': ['Small stratified convenience sample, not a representative market estimate',
                           'Public search page 2 only; returned search order may change',
                           'No label or quality metric exists until human review is completed',
                           'Changing rules after labels turns this batch into development data']}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=20261212)
    parser.add_argument('--per-group', type=int, default=3)
    args = parser.parse_args()
    m = prepare(args.capture, args.output, seed=args.seed, per_group=args.per_group)
    print(json.dumps({k: m[k] for k in ('status', 'pairs', 'labels_filled', 'predictions_computed')}, ensure_ascii=False))
