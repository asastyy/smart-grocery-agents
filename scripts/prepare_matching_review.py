"""Prepare source evidence without model predictions or proposed human labels."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from evaluate_matching import ROOT, load_labels, load_products


def prepare(template, capture, output):
    products=load_products(capture)
    source=json.loads(capture.read_text(encoding='utf-8'))
    dates={}
    for record in source['records']:
        for content in record.get('response',{}).get('content',[]):
            if content.get('type')!='text':continue
            payload=json.loads(content['text'])
            for item in payload.get('data',{}).get('items',[]):
                dates.setdefault(str(item['id']),record.get('retrieved_at'))
    rows=[]
    seen=set()
    for row in load_labels(template):
        key=(row['ingredient_id'],row['product_id'])
        if key in seen:raise ValueError('Duplicate review pair')
        seen.add(key)
        product=products[row['product_id']]
        composition='\n'.join(str(p.get('value') or '') for p in product.get('properties',[]) if p.get('name')=='Состав')
        rows.append({'ingredient_id':key[0],'product_id':key[1],
            'source_title':product['name'],'source_url':product.get('url'),
            'retrieved_at':dates.get(key[1]),'source_description':product.get('description'),
            'source_composition':composition,'sale_unit':product.get('unit'),
            'weight_value':(product.get('weight') or {}).get('value'),
            'weight_unit':(product.get('weight') or {}).get('unit'),
            'reviewer_expected':'','reviewer_basis':''})
    if len(rows)<15:raise ValueError('At least 15 distinct review pairs are required')
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");writer.writeheader()
        writer.writerows({key: ("'"+str(value) if str(value).lstrip().startswith(('=', '+', '-', '@')) else value)
                          for key,value in row.items()} for row in rows)
    return {'pairs':len(rows),'labels_filled':0,'predictions_included':False,
        'capture_sha256':hashlib.sha256(capture.read_bytes()).hexdigest(),
        'template_sha256':hashlib.sha256(template.read_bytes()).hexdigest()}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--template',type=Path,default=ROOT/'data/evaluation/review_15_template.csv')
    p.add_argument('--capture',type=Path,default=ROOT/'fixtures/retail/vkusvill_capture_expanded.json')
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    print(json.dumps(prepare(args.template,args.capture,args.output),ensure_ascii=False))
