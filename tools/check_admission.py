"""Builder-visible synthetic negatives, separate from verifier holdouts."""
import copy,hashlib,json,pathlib,struct,subprocess,sys,tempfile,unittest
from admit_model import admit,Rejection
from prepare_pins import ROOT

class AdmissionCases(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='admission-',dir=ROOT/'evidence/s0-02-fix')
        self.root=pathlib.Path(self.tmp.name);self.file=self.root/'fixture.gguf'
        self.data=b'GGUF'+struct.pack('<IQQ',3,0,0)+b'fixture-only'
        self.file.write_bytes(self.data)
        self.pin={'schema_version':1,'storage_budget':'budget.md','models':{'fixture':{
          'filename':self.file.name,'path':str(self.file),'sha256':hashlib.sha256(self.data).hexdigest(),
          'size_bytes':len(self.data),'license':'Apache-2.0','source':'huggingface','revision':'a'*40}}}
        self.pins=self.root/'pins.yaml';self.save()
        budget={'hotset_root':str(self.root/'hotset'),'incumbent_root':str(self.root/'incumbent'),
          'incumbent_excluded_from_hotset':True,'max_total_bytes':100000,'min_free_bytes':1}
        (self.root/'budget.md').write_text('```json\n'+json.dumps(budget)+'\n```',encoding='utf-8')
    def tearDown(self): self.tmp.cleanup()
    def save(self):self.pins.write_text(json.dumps(self.pin),encoding='utf-8')
    def reject(self,reason):
        with self.assertRaisesRegex(Rejection,reason):admit(self.file,self.pins)
    def test_untouched_gguf(self):self.assertEqual(admit(self.file,self.pins)['model'],'fixture')
    def test_byte_flip(self):self.file.write_bytes(self.data[:-1]+b'X');self.reject('SHA-256 mismatch')
    def test_pickle_suffix(self):self.file=self.file.with_suffix('.pt');self.file.write_bytes(self.data);self.reject('only GGUF')
    def test_missing_license(self):del self.pin['models']['fixture']['license'];self.save();self.reject('license required')
    def test_over_budget(self):self.pin['models']['fixture']['max_size_bytes']=1;self.save();self.reject('exceeds storage budget')
    def test_fake_magic(self):self.file.write_bytes(b'NOPE'+self.data[4:]);self.reject('invalid GGUF')
    def test_unknown_revision(self):self.pin['models']['fixture']['revision']='main';self.save();self.reject('revision commit')
    def test_custom_code(self):self.pin['models']['fixture']['trust_remote_code']=True;self.save();self.reject('HOLD')
    def test_hf_co_requires_revision(self):
        p=self.pin['models']['fixture'];p.update(source='download',url='https://hf.co/owner/model/resolve/main/fixture.gguf');p.pop('revision');self.save();self.reject('revision commit')
    def test_hf_co_source_requires_revision(self):
        p=self.pin['models']['fixture'];p.update(source='hf.co',revision='main');self.save();self.reject('revision commit')
    def test_deep_safetensors_cli_clean_reject(self):
        self.file=self.file.with_suffix('.safetensors');header=b'{"x":'+b'['*2000+b'0'+b']'*2000+b'}'
        data=struct.pack('<Q',len(header))+header;self.file.write_bytes(data)
        p=self.pin['models']['fixture'];p.update(filename=self.file.name,size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest());self.save()
        r=subprocess.run([sys.executable,str(ROOT/'tools/admit_model.py'),str(self.file),'--pin',str(self.pins)],capture_output=True,text=True)
        self.assertEqual(r.returncode,1);self.assertEqual(len(r.stdout.splitlines()),1);self.assertTrue(r.stdout.startswith('REJECT '));self.assertNotIn('Traceback',r.stdout+r.stderr);self.assertEqual(r.stderr,'')
    def test_size_mismatch(self):self.pin['models']['fixture']['size_bytes']+=1;self.save();self.reject('pinned size')
    def test_missing_budget(self):(self.root/'budget.md').unlink();self.assertRaises(OSError,admit,self.file,self.pins)
    def test_ambiguous_pin(self):self.pin['models']['other']=copy.deepcopy(self.pin['models']['fixture']);self.save();self.reject('exactly one')
    def test_invalid_safetensors_offsets(self):
        self.file=self.file.with_suffix('.safetensors');header=json.dumps({'x':{'dtype':'F32','shape':[1],'data_offsets':[0,999]}}).encode()
        data=struct.pack('<Q',len(header))+header+b'\0'*4;self.file.write_bytes(data)
        p=self.pin['models']['fixture'];p.update(filename=self.file.name,size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest());self.save();self.reject('out of bounds')
    def test_valid_safetensors(self):
        self.file=self.file.with_suffix('.safetensors');header=json.dumps({'x':{'dtype':'F32','shape':[1],'data_offsets':[0,4]}}).encode()
        data=struct.pack('<Q',len(header))+header+b'\0'*4;self.file.write_bytes(data)
        p=self.pin['models']['fixture'];p.update(filename=self.file.name,size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest());self.save();self.assertEqual(admit(self.file,self.pins)['model'],'fixture')
    def test_cli_reject_exit(self):
        self.file.write_bytes(self.data[:-1]+b'X')
        r=subprocess.run([sys.executable,str(ROOT/'tools/admit_model.py'),str(self.file),'--pin',str(self.pins)],capture_output=True,text=True)
        self.assertEqual(r.returncode,1);self.assertTrue(r.stdout.startswith('REJECT '))

if __name__=='__main__':unittest.main(verbosity=2)
