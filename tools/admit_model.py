"""Fail-closed, read-only model admission. No model code or inference is executed.

pins.yaml may use JSON (a YAML subset), allowing clean bootstrap with stdlib only.
Ordinary YAML is parsed with safe_load only when hash-pinned PyYAML is installed.
"""
from __future__ import annotations
import argparse,hashlib,json,os,pathlib,re,shutil,struct,sys

class Rejection(ValueError): pass
def require(ok,reason):
    if not ok: raise Rejection(reason)

def load_document(path):
    content=path.read_text(encoding='utf-8-sig')
    try:return json.loads(content)
    except json.JSONDecodeError:
        try:import yaml
        except ImportError:raise Rejection('non-JSON YAML requires hash-pinned PyYAML')
        try:return yaml.safe_load(content)
        except yaml.YAMLError as exc:raise Rejection('invalid YAML pins: '+str(exc))

def budget_document(path):
    content=path.read_text(encoding='utf-8-sig')
    match=re.search(r'```json\s*(.*?)\s*```',content,re.S)
    require(match is not None,'storage budget has no machine-readable JSON block')
    budget=json.loads(match.group(1))
    for key in ['max_total_bytes','min_free_bytes']:
        require(type(budget.get(key)) is int and budget[key]>0,'invalid storage budget '+key)
    return budget

def is_link(path):
    if path.is_symlink():return True
    if os.name=='nt':return bool(path.stat(follow_symlinks=False).st_file_attributes & 0x400)
    return False

def check_no_links(path):
    for part in [path,*path.parents]:
        require(not is_link(part),'symlinks/reparse points are not admitted')

def total_regular_bytes(root):
    total=0
    if not root.exists():return total
    def deny_unreadable(error):raise Rejection('cannot inventory hot-set: '+str(error))
    for directory,dirs,files in os.walk(root,followlinks=False,onerror=deny_unreadable):
        for name in [*dirs,*files]:
            path=pathlib.Path(directory)/name
            require(not is_link(path),'hot-set contains symlink/reparse point')
        total+=sum((pathlib.Path(directory)/name).stat().st_size for name in files)
    return total

def inspect_format(stream,size,suffix):
    if suffix=='.gguf':
        header=stream.read(24)
        require(len(header)==24 and header[:4]==b'GGUF','invalid GGUF magic/header')
        require(struct.unpack('<I',header[4:8])[0] in (2,3),'unsupported GGUF version')
    else:
        length=stream.read(8)
        require(len(length)==8,'truncated safetensors header')
        n=struct.unpack('<Q',length)[0]
        require(2<=n<=min(size-8,100_000_000),'invalid safetensors header length')
        try:header=json.loads(stream.read(n))
        except RecursionError:raise Rejection('safetensors JSON header exceeds nesting limit') from None
        require(isinstance(header,dict) and bool(header),'invalid safetensors JSON header')
        tensors={k:v for k,v in header.items() if k!='__metadata__'}
        require(bool(tensors),'safetensors contains no tensors')
        spans=[]
        widths={'BOOL':1,'U8':1,'I8':1,'F8_E4M3':1,'F8_E5M2':1,'I16':2,'U16':2,'F16':2,'BF16':2,'I32':4,'U32':4,'F32':4,'I64':8,'U64':8,'F64':8}
        for tensor in tensors.values():
            require(isinstance(tensor,dict),'invalid safetensors tensor')
            shape=tensor.get('shape'); offsets=tensor.get('data_offsets');dtype=tensor.get('dtype')
            require(isinstance(shape,list) and all(type(x) is int and x>=0 for x in shape),'invalid tensor shape')
            require(isinstance(offsets,list) and len(offsets)==2 and all(type(x) is int for x in offsets),'invalid tensor offsets')
            start,end=offsets;require(0<=start<=end<=size-8-n,'tensor offsets out of bounds')
            require(dtype in widths,'unsupported tensor dtype')
            count=1
            for dim in shape:count*=dim
            require(end-start==count*widths[dtype],'tensor byte count differs from shape/dtype')
            spans.append((start,end))
        spans.sort();cursor=0
        for start,end in spans:require(start==cursor,'safetensors gap or overlapping offsets');cursor=end
        require(cursor==size-8-n,'unaccounted safetensors bytes')

def admit(path,pins_path,budget_override=None,model_id=None):
    path=path.absolute();check_no_links(path)
    require(path.is_file(),'model is not a regular file')
    require(path.suffix.lower() in ('.gguf','.safetensors'),'only GGUF/safetensors allowed; pickle/checkpoint formats rejected')
    pins=load_document(pins_path)
    require(isinstance(pins,dict) and isinstance(pins.get('models'),dict),'invalid pins model mapping')
    candidates=[(name,pin) for name,pin in pins['models'].items() if isinstance(pin,dict) and
      (name==model_id if model_id else pin.get('filename',pathlib.Path(pin.get('path','')).name)==path.name)]
    require(len(candidates)==1,'model must match exactly one recorded pin')
    name,pin=candidates[0]
    require(isinstance(pin.get('license'),str) and pin['license'].strip().lower() not in ('','unknown','none','null','hold'),'recorded license required')
    require(not pin.get('trust_remote_code') and not pin.get('custom_code') and pin.get('status')!='HOLD','custom model code is HOLD')
    require(isinstance(pin.get('sha256'),str) and re.fullmatch('[0-9a-fA-F]{64}',pin['sha256']) is not None,'valid SHA-256 pin required')
    source=str(pin.get('source',''))+' '+str(pin.get('url',''))+' '+str(pin.get('repository',''))
    if 'huggingface' in source.lower() or source.lower().startswith('hf ') or re.search(r'\bhf\.co\b',source,re.I):
        require(re.fullmatch('[0-9a-fA-F]{40}',str(pin.get('revision',''))) is not None,'HF source requires exact revision commit')
    budget_path=budget_override or (pins_path.parent/pins.get('storage_budget','docs/STORAGE_BUDGET.md'))
    budget=budget_document(budget_path)
    size=path.stat().st_size
    require(type(pin.get('size_bytes')) is int and pin['size_bytes']==size,'size differs from pinned size')
    require(size>0 and size<=pin.get('max_size_bytes',budget['max_total_bytes']),'file exceeds storage budget')
    root=pathlib.Path(budget['hotset_root']).absolute()
    incumbent=pathlib.Path(budget['incumbent_root']).absolute()
    intended=pathlib.Path(pin.get('path',str(path))).absolute()
    if path.is_relative_to(incumbent) and budget.get('incumbent_excluded_from_hotset'):
        require(intended==path,'incumbent path differs from pinned path')
    else:
        # Fixture paths may differ, but count the complete live hot set plus any proposed copy.
        total=total_regular_bytes(root)
        require(total+(0 if path.is_relative_to(root) else size)<=budget['max_total_bytes'],'hot-set total exceeds storage budget')
        probe=root
        while not probe.exists():probe=probe.parent
        require(shutil.disk_usage(probe).free>=budget['min_free_bytes'],'volume free space below storage minimum')
    with path.open('rb') as stream:
        before=os.fstat(stream.fileno());inspect_format(stream,size,path.suffix.lower());stream.seek(0)
        digest=hashlib.file_digest(stream,'sha256').hexdigest();after=os.fstat(stream.fileno())
    require((before.st_size,before.st_mtime_ns,before.st_ino)==(after.st_size,after.st_mtime_ns,after.st_ino),'file changed during admission')
    require(digest.lower()==pin['sha256'].lower(),'SHA-256 mismatch')
    return {'model':name,'path':str(path),'sha256':digest,'size_bytes':size,'license':pin['license'],'revision':pin.get('revision')}

def main():
    p=argparse.ArgumentParser();p.add_argument('file',type=pathlib.Path);p.add_argument('--pin',required=True,type=pathlib.Path)
    p.add_argument('--budget',type=pathlib.Path);p.add_argument('--model');a=p.parse_args()
    try:
        result=admit(a.file,a.pin.absolute(),a.budget,a.model)
        print('ADMIT '+json.dumps(result,sort_keys=True));return 0
    except (Rejection,OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError) as exc:
        print('REJECT '+str(exc));return 1

if __name__=='__main__':sys.exit(main())
