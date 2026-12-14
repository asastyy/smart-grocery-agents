"""Evaluator regression checks with synthetic labels, never human review evidence."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]


def module():
    spec=importlib.util.spec_from_file_location('matching_evaluation', ROOT/'scripts/evaluate_matching.py')
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)
    return path


def dataset(tmp_path, *, accepted=True):
    labels=[{'ingredient_id':'rice','product_id':str(i),'expected':'accepted' if accepted else 'rejected',
             'basis':'SYNTHETIC TEST ONLY'} for i in range(1,16)]
    label_path=write_csv(tmp_path/'labels.csv',labels)
    products=[{'id':i,'name':'Рис сухой','url':f'https://example.com/product/{i}'} for i in range(1,16)]
    capture=tmp_path/'capture.json'
    capture.write_text(json.dumps({'records':[{'response':{'content':[{'type':'text','text':json.dumps({'data':{'items':products}})}]}}]}))
    reviews=[{'ingredient_id':'rice','product_id':str(i),'reviewer_expected':'rejected',
              'reviewer_basis':'SYNTHETIC COUNTERFACTUAL, NOT A HUMAN LABEL'} for i in range(1,16)]
    return labels,label_path,capture,reviews


def test_completed_review_changes_actual_metrics_and_preserves_originals(tmp_path):
    m=module();labels,source,capture,reviews=dataset(tmp_path)
    original=source.read_bytes()
    before=m.evaluate(source,capture)
    review=write_csv(tmp_path/'review.csv',reviews)
    after=m.evaluate(source,capture,review)
    assert before['metrics']['accepted_precision']==1
    assert after['metrics']['accepted_precision']==0
    assert after['metrics']['false_accepts']==15
    assert after['metrics']['independent_review_applied']==15
    assert after['metrics']['confusion_matrix']['rejected']['accepted']==15
    assert source.read_bytes()==original and labels[0]['expected']=='accepted'
    assert all(r['source_expected']=='accepted' and r['expected']=='rejected' for r in after['rows'])
    assert after['provenance']['review_sha256'] and before['provenance']['review_sha256'] is None
    assert before['status']=='provisional_without_independent_review'
    assert after['status']=='review_file_applied'


@pytest.mark.parametrize('kind', ['duplicate','unknown_pair','missing_label','missing_basis','only_14'])
def test_invalid_review_cannot_claim_15_checked_pairs(tmp_path,kind):
    m=module();_,source,capture,reviews=dataset(tmp_path)
    if kind=='duplicate':reviews[-1]=dict(reviews[0])
    elif kind=='unknown_pair':reviews[-1]['product_id']='999999'
    elif kind=='missing_label':reviews[0]['reviewer_expected']=''
    elif kind=='missing_basis':reviews[0]['reviewer_basis']=''
    else:reviews=reviews[:14]
    with pytest.raises(ValueError):m.evaluate(source,capture,write_csv(tmp_path/'review.csv',reviews))


@pytest.mark.parametrize('kind',['empty','duplicate','invalid_label','no_basis','unknown_ingredient','unknown_product'])
def test_bad_sources_stop_instead_of_producing_metrics(tmp_path,kind):
    m=module();labels,source,capture,_=dataset(tmp_path)
    if kind=='empty':source.write_text('ingredient_id,product_id,expected,basis\n')
    elif kind=='duplicate':labels[-1]=dict(labels[0])
    elif kind=='invalid_label':labels[0]['expected']='maybe'
    elif kind=='no_basis':labels[0]['basis']=''
    elif kind=='unknown_ingredient':labels[0]['ingredient_id']='non_reviewed_food'
    else:labels[0]['product_id']='999999'
    if kind!='empty':write_csv(source,labels)
    with pytest.raises(ValueError):m.evaluate(source,capture)


def test_no_accepted_predictions_has_undefined_precision(tmp_path):
    m=module();_,source,capture,_=dataset(tmp_path,accepted=False)
    obj=json.loads(capture.read_text());payload=json.loads(obj['records'][0]['response']['content'][0]['text'])
    for product in payload['data']['items']:product['name']='Шоколадные конфеты'
    obj['records'][0]['response']['content'][0]['text']=json.dumps(payload);capture.write_text(json.dumps(obj))
    report=m.evaluate(source,capture)
    assert report['metrics']['accepted_precision'] is None
    assert report['metrics']['accepted_recall'] is None


def test_current_snapshot_is_valid_but_not_final_human_evidence():
    report=module().evaluate(ROOT/'data/evaluation/matching_annotations.csv',ROOT/'fixtures/retail/vkusvill_capture_expanded.json')
    assert report['metrics']['sample_size']==70
    assert report['metrics']['expected_counts']['rejected']==22
    assert report['metrics']['independent_review_applied']==0
    # Historical error counts belong to pinned reports, not a changing matcher.
    assert report['status']=='provisional_without_independent_review'


def test_review_evidence_does_not_supply_human_answers(tmp_path):
    import subprocess
    import sys
    path=tmp_path/'review.csv'
    result=subprocess.run([sys.executable,str(ROOT/'scripts/prepare_matching_review.py'),'--output',str(path)],capture_output=True,text=True,check=True)
    report=json.loads(result.stdout)
    assert report['pairs']==15 and report['labels_filled']==0 and not report['predictions_included']
    with path.open() as f:rows=list(csv.DictReader(f))
    assert len({(r['ingredient_id'],r['product_id']) for r in rows})==15
    assert all(r['source_url'].startswith('https://vkusvill.ru/') and r['retrieved_at'] for r in rows)
    assert all(not r['reviewer_expected'] and not r['reviewer_basis'] for r in rows)
    assert not {'expected','initial_expected','predicted'}.intersection(rows[0])


def test_source_evidence_cannot_inject_a_spreadsheet_formula(tmp_path):
    import subprocess
    import sys
    data=json.loads((ROOT/'fixtures/retail/vkusvill_capture_expanded.json').read_text())
    for record in data['records']:
        for part in record.get('response',{}).get('content',[]):
            if part.get('type')!='text':continue
            payload=json.loads(part['text'])
            for item in payload.get('data',{}).get('items',[]):
                if str(item['id'])=='15544':item['name']='=1+1'
            part['text']=json.dumps(payload)
    capture=tmp_path/'capture.json';capture.write_text(json.dumps(data))
    output=tmp_path/'review.csv'
    subprocess.run([sys.executable,str(ROOT/'scripts/prepare_matching_review.py'),'--capture',str(capture),'--output',str(output)],check=True,capture_output=True)
    with output.open() as f:rows=list(csv.DictReader(f))
    assert next(row for row in rows if row['product_id']=='15544')['source_title']=="'=1+1"
