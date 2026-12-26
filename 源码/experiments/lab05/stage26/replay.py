"""Portable, standard-library replay of saved Stage26 outputs; never calls a model."""
import argparse
import copy
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
import score
from route_policy import choose_response

HERE=Path(__file__).resolve().parent
DATA=HERE/'data'
ARMS=('original','relation','cascade','guarded_cascade','preserve_refusal')

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]

def require(ok,message):
    if not ok: raise ValueError(message)

def same(actual,expected,label):
    if isinstance(expected,dict):
        require(isinstance(actual,dict) and actual.keys()==expected.keys(),label+': keys differ')
        for key in expected: same(actual[key],expected[key],label+'/'+key)
    elif isinstance(expected,list):
        require(isinstance(actual,list) and len(actual)==len(expected),label+': list size differs')
        for i,(a,e) in enumerate(zip(actual,expected)): same(a,e,label+'/'+str(i))
    elif isinstance(expected,float):
        require(math.isclose(actual,expected,rel_tol=1e-11,abs_tol=1e-11),label+': number differs')
    else:
        require(actual==expected,label+': value differs')

def grouped(records,names):
    return {kind:{arm:score.stats([r for r in records if kind=='all' or r['kind']==kind],arm) for arm in names} for kind in score.ZH}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,default=HERE/'replay_output')
    args=parser.parse_args()
    out=args.output_dir.resolve()
    require(out!=HERE and out!=DATA and DATA not in out.parents,'Choose a separate output directory outside frozen data.')
    manifest=read(HERE/'input_manifest.json')
    for entry in manifest['files']:
        path=(HERE/entry['path']).resolve()
        require(HERE in path.parents,'Input path escapes package')
        require(hashlib.sha256(path.read_bytes()).hexdigest()==entry['sha256'],'Input digest mismatch: '+entry['path'])
    cases=rows(DATA/'cases60.jsonl'); rules=rows(DATA/'rubric60.jsonl'); readers=rows(DATA/'reader60.jsonl')
    pairs=rows(DATA/'paired60.jsonl'); cloud={r['key']:r for r in pairs}
    require(len(pairs)==len(cloud)==60,'Expected 60 distinct generation pairs')
    generated=[row[arm] for row in pairs for arm in ('original','relation')]
    require(len(generated)==120 and all(r['execution_state']=='ok' for r in generated),'All 120 saved generations must be complete')
    frozen,frozen_summary=score.evaluate(cases,rules,readers,cloud)
    same(frozen,rows(DATA/'frozen_details60.jsonl'),'frozen details')
    same(frozen_summary,read(DATA/'frozen_summary.json'),'frozen summary')
    inputs={r['key']:r for r in cases}; reader_index={r['key']:r for r in readers}
    candidate=copy.deepcopy(frozen)
    for row in candidate:
        key=row['key']
        # Selection gets inputs and saved generation/reader output only. Labels are used below for scoring.
        selected=choose_response(inputs[key],cloud[key]['relation'],reader_index[key]['raw'])
        st=selected['structural']; require(st is not None,'Execution incomplete')
        row['preserve_refusal']=dict(selected,grade=score.judge(row,st),full_witness=any(e['doc_id']==row['target_doc'] and row['witness'].rstrip('.') in e['quote'] for e in st['evidence']))
        row['baseline_evidence']=inputs[key]['baseline_evidence']
    reviewed=copy.deepcopy(candidate)
    decisions={d['key']:d for d in read(DATA/'accepted/review_decisions.json')['decisions']}
    review_count=0
    for row in reviewed:
        if row['key'] not in decisions: continue
        d=decisions[row['key']]
        require(row['pair']==d['pair'] and row['answerable'] and row['witness']==d['witness'],'Alias review binding differs')
        for arm in ARMS:
            item=row[arm]; st=item['structural']
            require(item['grade']==d['from'] and st['answer_en']==d['answer_en'],'Alias review output differs')
            require(any(e['doc_id']==d['target_doc'] and d['witness'].rstrip('.') in e['quote'] for e in st['evidence']),'Review witness missing')
            item.update(frozen_grade=item['grade'],grade=d['to'],review_status=d['review_status'],review_reason=d['reason'])
            review_count+=1
    same(reviewed,rows(DATA/'accepted/reviewed60.jsonl'),'reviewed outputs')
    expected=read(DATA/'accepted/summary.json')
    require(expected['H_auto'] is None and expected['review_status']=='codex_agent_provisional','Evaluation status changed')
    counts=grouped(reviewed,ARMS)
    same(grouped(frozen,ARMS[:4]),expected['frozen_by_type'],'frozen groups')
    same(grouped(candidate,['preserve_refusal']),expected['candidate_before_alias_review'],'candidate frozen groups')
    same(counts,expected['reviewed_by_type'],'reviewed groups')
    transitions={a+'->'+b:score.delta(reviewed,a,b) for a,b in [('original','relation'),('relation','cascade'),('cascade','guarded_cascade'),('cascade','preserve_refusal')]}
    same(transitions,expected['changes'],'transitions')
    normalized=[r['key'] for r in reviewed if r['preserve_refusal']['normalized']]
    same(normalized,expected['normalized_keys'],'normalized cases')
    fallback=[r for r in reviewed if r['preserve_refusal']['fallback_used']]
    same(dict(n=len(fallback),keys=[r['key'] for r in fallback],outcomes=dict(Counter(r['preserve_refusal']['grade'] for r in fallback))),expected['fallback'],'fallback')
    evidence={r['key']:r for r in rows(DATA/'history/current34.jsonl')}
    historical={r['key']:r for r in rows(DATA/'history/paired34_reviewed.jsonl')}
    previous=rows(DATA/'history/reviewed40.jsonl')[:34]
    require(len(evidence)==len(historical)==len(previous)==34,'Historical denominator changed')
    history=[]
    for row in previous:
        old=historical[row['key']]
        generated_history=dict(execution_state=old['relation_state'],raw=old['relation_raw'],generation=old['relation_generation'])
        new=choose_response(evidence[row['key']],generated_history,row['reader_raw'])
        require(new['raw']==row['cascade_raw'],'Historical output changed: '+row['key'])
        history.append(dict(key=row['key'],question=row['question_mt_en'],unchanged=True,route=new['route'],normalized=new['normalized'],answer=new['structural']['answer_en'],grade=row['cascade'],strict_grade=row['cascade_strict'],old_raw=row['cascade_raw'],new_raw=new['raw']))
    same(history,rows(DATA/'accepted/historical34_replay.jsonl'),'historical replay')
    hist=dict(n=34,unchanged=sum(r['unchanged'] for r in history),normalized=sum(r['normalized'] for r in history),fallback_keys=[r['key'] for r in history if r['route']=='reader'],grades=dict(Counter(r['grade'] for r in history)),strict_grades=dict(Counter(r['strict_grade'] for r in history)),independent_test=False)
    same(hist,expected['historical_replay'],'historical summary')
    execution=read(DATA/'accepted/execution_summary.json')
    calculated=dict(n=len(generated),input_tokens=sum(r['generation']['prompt_tokens'] for r in generated),output_tokens=sum(r['generation']['generated_tokens'] for r in generated),generation_seconds=sum(r['generation']['seconds'] for r in generated),hit_token_limits=sum(r['generation']['hit_token_limit'] for r in generated),evidence_truncations=sum(r['generation']['evidence_truncated'] for r in generated))
    same(calculated,{k:execution[k] for k in calculated},'execution summary')
    require(review_count==expected['review_arm_decisions']==15,'Expected three alias cases across five arms')
    out.mkdir(parents=True,exist_ok=True)
    receipt=dict(passed=True,mode='offline_saved_output_replay',source_files_checked=len(manifest['files']),saved_generations=120,contexts=60,pairs=30,historical_outputs_unchanged=34,alias_review_cases=3,alias_arm_decisions=review_count,normalized_pairs=[r['pair'] for r in reviewed if r['preserve_refusal']['normalized']],fallback_before=5,fallback_after=len(fallback),new_generation_calls=0,new_training=False,H_auto=None,review_status='codex_agent_provisional',independent_test=False,hausa_final_evaluated=False)
    for name,value in [('verification.json',receipt),('reviewed_summary.json',counts),('execution_summary.json',calculated)]:
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False))
    print('Results: '+str(out))

if __name__=='__main__': main()
