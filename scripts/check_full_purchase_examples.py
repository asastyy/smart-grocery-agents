"""Replay two empty-stock cases; exit 2 means honest missing data, not a ready purchase."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smart_grocery.retail.full_examples import CASE_IDS, build_full_example, measurement_template
from smart_grocery.retail.export import preview_csv
from smart_grocery.retail.measurements import load_measurements
from smart_grocery.retail.control_variants import full_example_recipe


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=ROOT/'outputs/full-purchase-examples')
    p.add_argument('--measurements-dir',type=Path)
    p.add_argument('--approved-variants', action='store_true', help='Replay separately approved recipe variants')
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    cases=[]
    for rid in CASE_IDS:
        measured=[]
        if args.measurements_dir and (args.measurements_dir/(rid+'.json')).exists():
            recipe=full_example_recipe(rid, approved_variant=args.approved_variants)
            measured=load_measurements((args.measurements_dir/(rid+'.json')).read_bytes(),recipe)
        case=build_full_example(rid,measurements=measured,approved_variant=args.approved_variants)
        preview=case.pop('preview')
        (args.output/(rid+'.csv')).write_bytes(preview_csv(preview))
        (args.output/(rid+'.json')).write_text(preview.model_dump_json(indent=2)+'\n')
        (args.output/(rid+'-measurement-template.json')).write_text(json.dumps(measurement_template(rid, approved_variant=args.approved_variants),ensure_ascii=False,indent=2)+'\n')
        cases.append(case)
    report={'approved_variants':args.approved_variants,'network_requests':0,'inventory':'empty_in_every_line','cases':cases,
            'all_examples_priced':all(c['all_ingredients_priced'] for c in cases)}
    (args.output/'readiness.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['all_examples_priced'] else 2

if __name__=='__main__':raise SystemExit(main())
