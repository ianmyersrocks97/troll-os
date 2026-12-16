"""Read-only S0-02 admission plus bounded GGUF directory check. No template execution."""
from pathlib import Path
import sys, hashlib, json, math, re, struct, zipfile, os
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import P,R,guard,sha,read,publish,advance
guard()
sys.path.insert(0,str(R/'tools'))
from admit_model import admit,check_no_links
PIN=R/'pins.yaml'
assert sha(PIN)=='5edd01af540d26e6cbff3d8439cc0d18ba57c015385936f8606a6b8d44e5f6ef'
pins=read(PIN)
installed=Path('D:/Plans/hexGenieOS')
def digest(raw):return hashlib.sha256(raw).hexdigest()
def parse(f,total):
    def take(n):
        assert 0<=n<=33554432 and f.tell()+n<=67108864
        raw=f.read(n)
        assert len(raw)==n
        return raw
    def num(fmt):
        fmt='<'+fmt
        return struct.unpack(fmt,take(struct.calcsize(fmt)))[0]
    def string():return take(num('Q'))
    def value(t):
        if t==8:return string()
        if t!=9:return num({0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}[t])
        elem,count=num('I'),num('Q')
        assert elem!=9 and count<=1000000
        return [value(elem) for _ in range(count)]
    assert take(4)==b'GGUF' and num('I')==3
    nt,nk=num('Q'),num('Q')
    assert 0<nt<100000 and 0<nk<4096
    kv={}; token=hashlib.sha256()
    for i in range(nk):
        a=f.tell()
        key=string().decode('utf8')
        assert key not in kv
        kv[key]=value(num('I'))
        if key.startswith('tokenizer.') and not key.startswith('tokenizer.chat_template'):
            b=f.tell();f.seek(a);token.update(take(b-a))
    align=kv.get('general.alignment',32)
    assert align==32
    def pad(x):return (x+align-1)//align*align
    offsets=[];names=set();types=set()
    for i in range(nt):
        name=string(); nd=num('I')
        assert 1<=nd<=4 and name and name not in names
        names.add(name)
        shape=[num('Q') for _ in range(nd)]
        kind,off=num('I'),num('Q')
        types.add(kind)
        block,width={0:(1,4),1:(1,2),2:(32,18),8:(32,34),12:(256,144),13:(256,176),14:(256,210),30:(1,2),39:(32,17)}[kind]
        assert min(shape)>0 and shape[0]%block==0
        offsets.append((off,math.prod(shape)//block*width))
    start=pad(f.tell())
    assert not any(take(start-f.tell()))
    end=0
    for off,size in sorted(offsets):
        assert off==pad(end)
        if end!=off:
            f.seek(start+end)
            assert not any(f.read(off-end))
        end=off+size
    assert total in (start+end,start+pad(end)),(total,start,end)
    f.seek(start+end)
    assert not any(f.read(align))
    return kv,dict(tensors=nt,types=sorted(types),padding=total-start-end,trailing_bytes=0,tokenizer_metadata_sha256=token.hexdigest())
def inventory(model):
    guard()
    pin=pins['models'][model]
    path=Path(pin['path'])
    data=admit(path,PIN,model_id=model)
    hf=installed/pin['evidence'];source=read(hf)
    assert source['id']==pin['repository'] and source['sha']==pin['revision']
    assert source['cardData']['license']==pin['license']=='apache-2.0'
    item,=[x for x in source['siblings'] if x['rfilename']==path.name]
    assert item['lfs']['sha256']==data['sha256'] and item['size']==data['size_bytes']
    with path.open('rb') as stream:kv,layout=parse(stream,data['size_bytes'])
    g=source['gguf']
    template=kv['tokenizer.chat_template']
    tokens=kv['tokenizer.ggml.tokens']
    ids={k:kv['tokenizer.ggml.'+k+'_token_id'] for k in ['bos','eos']}
    arch=kv['general.architecture'].decode()
    layout.update(architecture=arch,token_count=len(tokens),ids=ids,
        publisher_metadata=sha(hf),base_model=source['cardData']['base_model'],
        tokenizer=kv['tokenizer.ggml.model'].decode(),pre=kv.get('tokenizer.ggml.pre',b'').decode(),
        tokens_match={k:tokens[i]==g[k+'_token'].encode() for k,i in ids.items()},
        template_sha256=digest(template),publisher_template_sha256=digest(g['chat_template'].encode()),
        template_equal=template==g['chat_template'].encode(),base_template_diff='BLOCKED independent base revision absent',
        suspicious_strings=[s for s in ('__','import ','include ','extends ','eval(','exec(','open(','http://','https://','\x00') if s.encode() in template],
        context=kv.get(arch+'.context_length'),publisher_context=g.get('context_length'))
    return dict(data,**layout)
def runtime(key):
    guard()
    pin=pins['tools'][key]
    folder=Path(pin['runtime_path'])
    asset=installed/'runtime/downloads'/pin['url'].split('/')[-1]
    check_no_links(asset)
    assert sha(asset)==pin['sha256']
    release=read(installed/pin['evidence'])
    match,=[x for x in release['assets'] if x['name']==asset.name]
    assert match['digest']=='sha256:'+pin['sha256'] and match['size']==asset.stat().st_size
    assert release['tag_name'].lstrip('v')==pin['version'].lstrip('v')
    assert read(installed/pin['license_evidence'])['license']['spdx_id'].lower()==pin['license'].lower()=='mit'
    files={}
    with zipfile.ZipFile(asset) as z:
        for entry in z.infolist():
            n=Path(entry.filename).name
            if not n.lower().endswith(('.dll','.exe')):continue
            f=folder/n
            check_no_links(f)
            assert n not in files and f.stat().st_size==entry.file_size
            with z.open(entry) as stream: files[n]=hashlib.file_digest(stream,'sha256').hexdigest()
            assert files[n]==sha(f)
    assert files
    return dict(version=pin['version'],publisher_digest=match['digest'],license=pin['license'],files=files,execution=False)
if __name__=='__main__':
    out=dict(source=sha(PIN),attempts=[],models={},tools={},active=False,decision='BLOCKED',
       requested=dict(context=4096,input_limit=2048,output_limit=128,offload=0,parallel=1),
       missing=['independent base template comparison and review','credential-isolated CPU endpoint through local gateway','controller permission and real completion','eligible substitute'])
    assert re.fullmatch('[a-z0-9]+',sys.argv[1])
    for name,fn in [('llama.cpp',runtime),('llama-swap',runtime),('nanbeige',inventory),('incumbent',inventory)]:
        try:
            res=fn(name)
            out['tools' if fn is runtime else 'models'][name]=res
            print(name,len(res.get('files',[])),res.get('template_equal'),res.get('tokens_match'),res.get('suspicious_strings'))
        except Exception as exc:
            import traceback
            out['attempts'].append(dict(item=name,type=type(exc).__name__,error=str(exc)[:160],location=traceback.format_exc()))
            print(name,out['attempts'][-1]['location'][-420:])
    publish(P/('admission-'+sys.argv[1]+'.json'),out)
    sys.exit(int(bool(out['attempts'])))
