"""Offline, reproducible acceptance for role 3 data and retail scenarios."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smart_grocery.retail.acceptance import build_acceptance_report
from smart_grocery.retail.preview import PurchasePreview
from smart_grocery.retail.export import preview_csv


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'outputs/role3-acceptance')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    report=build_acceptance_report()
    (args.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    for case in report['primary_scenarios']:
        (args.output/(case['recipe_id']+'.csv')).write_bytes(preview_csv(PurchasePreview.model_validate(case['preview'])))
    print(json.dumps({'software_acceptance_passed':report['software_acceptance_passed'],
       'checks':len(report['checks']),'primary_scenarios':len(report['primary_scenarios']),
       'network_requests':report['network_requests'],'physical_cooking':report['physical_cooking']},ensure_ascii=False))
    return 0 if report['software_acceptance_passed'] else 1


if __name__=='__main__':raise SystemExit(main())
