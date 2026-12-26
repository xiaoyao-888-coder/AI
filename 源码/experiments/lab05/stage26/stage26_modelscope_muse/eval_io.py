"""Durable I/O reused from audited Stage21; no task-count logic is inherited."""
import contextlib
import csv
import io
import hashlib
import json
import os
import re
import shutil
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from evidence_core import digest_object, parse_response, _unique_object, _reject_constant
from prompt_protocol import messages_for
ROOT = Path(__file__).resolve().parent

def now():return datetime.now(timezone.utc).isoformat()

def require(condition,message):
    if not condition:raise ValueError(message)

def parse_json(text):return json.loads(text,object_pairs_hook=_unique_object,parse_constant=_reject_constant)

def read_json(path):return parse_json(Path(path).read_text(encoding='utf-8-sig'))

def rows(path):return [parse_json(line) for line in Path(path).read_text(encoding='utf-8-sig').splitlines() if line.strip()]

def json_bytes(value):return (json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    return h.hexdigest()

def write_json(path,value,immutable=False):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    payload=json_bytes(value)
    if immutable and path.exists():
        require(path.read_bytes()==payload,'Immutable record differs: '+str(path));return
    tmp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    with tmp.open('xb') as f:f.write(payload);f.flush();os.fsync(f.fileno())
    tmp.replace(path)

def append_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('ab') as f:
        f.write((json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode())
        f.flush();os.fsync(f.fileno())

def write_rows(path,values):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    with tmp.open('xb') as f:
        for v in values:f.write((json.dumps(v,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode())
        f.flush();os.fsync(f.fileno())
    tmp.replace(path)

@contextlib.contextmanager
def output_lock(output):
    output.mkdir(parents=True,exist_ok=True)
    with (output/'.session.lock').open('a+b') as f:
        if f.seek(0,os.SEEK_END)==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)

class TokenStream:
    """Greedy generation streamer: journal prompt and token chunks before parsing."""
    def __init__(self,path,prompt_ids):
        self.path=Path(path);self.prompt_ids=prompt_ids;self.ids=[];self.prompt_seen=False;self.ended=False
        require(not self.path.exists(),'Token stream already exists; never overwrite an attempted task')
    def put(self,value):
        data=value.tolist() if hasattr(value,'tolist') else value
        if data and isinstance(data[0],list):
            require(len(data)==1,'Only batch size one is frozen');data=data[0]
        require(isinstance(data,list) and all(type(x)is int for x in data),'Unexpected streamed token format')
        if not self.prompt_seen:
            require(data==self.prompt_ids,'Streamer prompt differs from frozen tokens')
            append_json(self.path,{'type':'prompt','token_ids':data});self.prompt_seen=True
        else:
            require(not self.ended,'Tokens arrived after stream end')
            append_json(self.path,{'type':'tokens','token_ids':data});self.ids.extend(data)
    def end(self):
        require(self.prompt_seen and not self.ended,'Invalid token-stream end')
        append_json(self.path,{'type':'end','generated_tokens':len(self.ids)});self.ended=True

def read_stream(path,prompt_ids):
    path=Path(path)
    if not path.exists():return {'ids':[],'prompt_seen':False,'ended':False,'incomplete_tail_sha256':None}
    raw=path.read_bytes();lines=raw.splitlines(keepends=True);ids=[];seen=False;ended=False;tail=None
    for i,line in enumerate(lines):
        if not line.endswith(b'\n'):
            require(i==len(lines)-1,'Nonterminal truncated stream line')
            tail=hashlib.sha256(line).hexdigest();break
        event=parse_json(line.decode('utf-8'))
        require(not ended,'Token stream contains data after end')
        if event.get('type')=='prompt':
            require(not seen and event['token_ids']==prompt_ids,'Invalid token stream prompt');seen=True
        elif event.get('type')=='tokens':
            values=event.get('token_ids');require(seen and isinstance(values,list) and all(type(x)is int and x>=0 for x in values),'Invalid streamed IDs')
            ids.extend(values)
        elif event.get('type')=='end':
            require(seen and event['generated_tokens']==len(ids),'Invalid stream end count');ended=True
        else:raise ValueError('Unknown token stream event')
    return {'ids':ids,'prompt_seen':seen,'ended':ended,'incomplete_tail_sha256':tail}

def failure_parse(reason):return {'parse_state':'execution_failure','reason':reason,'answer_en':None,'evidence':[],'factual_support':'unknown','H_auto':None}

def make_result(task,row,token_row,tokenizer,ids,state,identity_hash,config_hash,eos_ids,seconds,started_at,error=None):
    cfg=read_json(ROOT/'protocol.json');decoded=tokenizer.decode(ids,skip_special_tokens=True)
    capped=len(ids)>=cfg['max_new_tokens'] and (not ids or ids[-1] not in eos_ids)
    raw=decoded.strip()
    return {'schema_version':1,**task,'run_identity_sha256':identity_hash,
            'input_sha256':digest_object(row),'prompt_sha256':digest_object(messages_for(row,task['prompt_variant'])),
            'evidence_sha256':digest_object(row['baseline_evidence']),'execution_state':state,
            'started_at':started_at,'finished_at':now(),'raw_decoded':decoded,'raw':raw,
            'generated_token_ids':ids,'generation':{'prompt_tokens':token_row['prompt_tokens'],
                'prompt_token_sha256':token_row['prompt_token_sha256'],'generated_tokens':len(ids),
                'generated_token_sha256':digest_object(ids),'hit_token_limit':capped,'eos_token_ids':eos_ids,
                'seconds':seconds,'max_new_tokens':cfg['max_new_tokens'],'do_sample':False,'num_beams':1,
                'evidence_truncated':False,'effective_generation_config_sha256':config_hash},
            'structural':parse_response(row,raw,capped) if state=='ok' else failure_parse(state),
            'error':error,'labels_in_prompt':False,'H_auto':None}

def validate_result(result,task,row,token_row,tokenizer,identity_hash,config_hash,eos_ids,stream=None):
    cfg=read_json(ROOT/'protocol.json')
    require(all(result.get(k)==v for k,v in task.items()),'Wrong/duplicate task identity')
    require(result.get('run_identity_sha256')==identity_hash,'Result uses a different run identity')
    require(result.get('execution_state') in ('ok','error','interrupted'),'Unknown terminal state')
    require(result.get('input_sha256')==digest_object(row) and result.get('prompt_sha256')==digest_object(messages_for(row,task['prompt_variant'])),'Result input/prompt differs')
    require(result.get('evidence_sha256')==digest_object(row['baseline_evidence']),'Result evidence differs')
    require(result.get('labels_in_prompt') is False and result.get('H_auto') is None,'Unexpected label/factual claim')
    ids=result['generated_token_ids'];g=result['generation']
    require(isinstance(ids,list) and all(type(x)is int and x>=0 for x in ids),'Invalid generated token IDs')
    require(len(ids)<=cfg['max_new_tokens'],'Generation exceeded frozen cap')
    require(g['generated_tokens']==len(ids) and g['generated_token_sha256']==digest_object(ids),'Generated token digest/count mismatch')
    require(g['prompt_tokens']==token_row['prompt_tokens'] and g['prompt_token_sha256']==token_row['prompt_token_sha256'],'Prompt tokens changed')
    require(g['max_new_tokens']==cfg['max_new_tokens'] and g['do_sample'] is False and g['num_beams']==1 and g['evidence_truncated'] is False,'Generation settings changed')
    require(g['eos_token_ids']==eos_ids and g['effective_generation_config_sha256']==config_hash,'Effective generation config changed')
    decoded=tokenizer.decode(ids,skip_special_tokens=True)
    require(result['raw_decoded']==decoded and result['raw']==decoded.strip(),'Decoded output is not reconstructible from IDs')
    capped=len(ids)>=cfg['max_new_tokens'] and (not ids or ids[-1] not in eos_ids)
    require(g['hit_token_limit']==capped,'Token-limit status changed')
    if result['execution_state']=='ok':
        require(g['seconds'] is not None and g['seconds']>=0,'Invalid successful timing')
        parsed=parse_response(row,result['raw'],capped)
        if stream is not None:require(stream['ended'] and stream['incomplete_tail_sha256'] is None,'Successful token stream did not finish')
    else:parsed=failure_parse(result['execution_state'])
    require(result['structural']==parsed,'Parser output changed')
    if stream is not None:require(stream['ids']==ids,'Result tokens differ from durable stream')

def compare_archive(archived,current):
    if current['execution_state']!='ok':
        return {'comparison_state':'unavailable','tokens_identical':None,'raw_identical':None}
    token_equal=archived['generated_token_ids']==current['generated_token_ids']
    raw_equal=archived['raw_decoded']==current['raw_decoded'] and archived['raw']==current['raw']
    return {'comparison_state':'match' if token_equal and raw_equal else 'mismatch',
            'tokens_identical':token_equal,'raw_identical':raw_equal}

def write_csv(path,records):
    keys=list(records[0]) if records else []
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=keys);writer.writeheader()
    for record in records:
        writer.writerow({k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(dict,list)) else v for k,v in record.items()})
    payload=stream.getvalue().encode('utf-8-sig');path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp');tmp.write_bytes(payload);tmp.replace(path)

def verify_bundle():
    manifest=read_json(ROOT/'handoff_manifest.json')
    listed=set(manifest['files'])
    actual={p.relative_to(ROOT).as_posix() for p in ROOT.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
    require(actual==listed|{'handoff_manifest.json'},'Unexpected/missing bundle files: '+str(sorted(actual ^ (listed|{'handoff_manifest.json'}))))
    for name,item in manifest['files'].items():
        p=(ROOT/name).resolve();require(p.is_relative_to(ROOT),'Manifest path escapes bundle')
        require(p.is_file() and p.stat().st_size==item['bytes'] and sha(p)==item['sha256'],'Bundle checksum mismatch: '+name)
    return manifest

def snapshot_bundle(output):
    manifest=read_json(ROOT/'handoff_manifest.json');copied={};omitted={}
    for name,item in manifest['files'].items():
        if name=='tokenizer/tokenizer.json' or name.endswith('.safetensors'):
            omitted[name]=item;continue
        destination=output/'bundle_snapshot'/name;destination.parent.mkdir(parents=True,exist_ok=True)
        if destination.exists():require(sha(destination)==item['sha256'],'Existing snapshot changed: '+name)
        else:shutil.copyfile(ROOT/name,destination)
        copied[name]=item
    path=output/'bundle_snapshot/handoff_manifest.json'
    if path.exists():require(sha(path)==sha(ROOT/'handoff_manifest.json'),'Snapshot manifest changed')
    else:shutil.copyfile(ROOT/'handoff_manifest.json',path)
    write_json(output/'snapshot_receipt.json',{'copied_files':copied,'omitted_large_unchanged_files':omitted,
              'bundle_manifest_sha256':sha(ROOT/'handoff_manifest.json')},immutable=True)

def export_results(output):
    require(output.is_dir(),'Cannot export a missing output')
    entries={}
    for p in sorted(output.rglob('*')):
        if p.is_file() and p.name not in ('.session.lock','return_manifest.json'):
            require(p.resolve().is_relative_to(output.resolve()),'Output symlink escapes run directory')
            entries[p.relative_to(output).as_posix()]={'bytes':p.stat().st_size,'sha256':sha(p)}
    manifest={'created_at':now(),'files':entries,'file_count':len(entries),'H_auto':None}
    write_json(output/'return_manifest.json',manifest)
    dest=output.parent/(output.name+'_return.zip');tmp=dest.with_suffix('.zip.tmp')
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        for name in sorted(entries):z.write(output/name,name)
        z.write(output/'return_manifest.json','return_manifest.json')
    tmp.replace(dest)
    dest.with_suffix('.zip.sha256').write_text(sha(dest)+'  '+dest.name+'\n',encoding='utf-8')
    print('RETURN_PACKAGE='+str(dest),flush=True)
    return dest
