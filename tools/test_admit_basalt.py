"""The narrow `.basalt` exception in admit_model, and proof the GGUF/safetensors and C: rules did not move."""
import hashlib,json,os,pathlib,struct,tempfile,unittest
from unittest import mock
import admit_model
from admit_model import admit,Rejection

ID='qwen4-35b-a3b-nvfp4-basalt'
NAMES=('meta','tokenizer/vocab.json','gguf')

def pack(names=NAMES,version=2,part=0,extra=0,declared=None,offsets=None):
    size=(len(names)+1)*(2<<20)
    head=struct.pack('<8sIIQBB6s32s',b'BASALTMF',version,len(names),declared or size,part,extra,b'',b'')
    for i,name in enumerate(names):
        offset=offsets[i] if offsets else (i+1)*(2<<20)
        head+=struct.pack('<64sQQ32sB15s',name.encode(),offset,4,b'',0,b'')
    return head.ljust(size,b'\0')

class BasaltAdmission(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='admit-basalt-')
        self.root=pathlib.Path(self.tmp.name)
        budget={'hotset_root':str(self.root/'hotset'),'incumbent_root':str(self.root/'incumbent'),
          'incumbent_excluded_from_hotset':True,'max_total_bytes':100000,'min_free_bytes':1}
        (self.root/'budget.md').write_text('```json\n'+json.dumps(budget)+'\n```',encoding='utf-8')
        self.on_d=mock.patch.object(admit_model,'on_d',return_value=True);self.on_d.start()
    def tearDown(self):
        mock.patch.stopall();self.tmp.cleanup()
    def write(self,data,name='model.basalt',model_id=ID,**pin):
        file=self.root/name;file.write_bytes(data)
        record={'filename':file.name,'path':str(file),'sha256':hashlib.sha256(data).hexdigest(),'size_bytes':len(data),
          'license':'apache-2.0','source':'huggingface','revision':'a'*40,**pin}
        pins=self.root/'pins.yaml'
        pins.write_text(json.dumps({'storage_budget':'budget.md','models':{model_id:record}}),encoding='utf-8')
        return file,pins
    def reject(self,reason,data=None,**pin):
        file,pins=self.write(pack() if data is None else data,**pin)
        with self.assertRaisesRegex(Rejection,reason):admit(file,pins)

    def test_pinned_pack_on_d_is_admitted_over_the_c_cap(self):
        file,pins=self.write(pack())
        self.assertGreater(file.stat().st_size,100000)
        self.assertEqual(admit(file,pins)['model'],ID)
    def test_hard_link_is_admitted(self):
        file,pins=self.write(pack())
        os.link(file,self.root/'other-name')
        self.assertEqual(admit(file,pins)['model'],ID)
    def test_not_on_d_is_charged(self):
        admit_model.on_d.return_value=False
        self.reject('exceeds storage budget')
    def test_any_other_model_id(self):self.reject('exactly pinned model id',model_id='other-basalt')
    def test_byte_flip(self):
        file,pins=self.write(pack());data=bytearray(file.read_bytes());data[-1]^=1;file.write_bytes(data)
        with self.assertRaisesRegex(Rejection,'SHA-256 mismatch'):admit(file,pins)
    def test_size(self):self.reject('size differs',size_bytes=1)
    def test_other_path(self):self.reject('differs from pinned path',path=str(self.root/'elsewhere.basalt'))
    def test_magic(self):self.reject('basalt magic',b'NOPE'+pack()[4:])
    def test_parts_and_versions(self):
        for kw in ({'version':3},{'part':1},{'extra':1}):
            with self.subTest(kw):self.reject('one-file version 2',pack(**kw))
    def test_declared_length(self):self.reject('header length',pack(declared=1))
    def test_template_section_rejected(self):self.reject('not allowed',pack(NAMES+('tokenizer/chat_template.jinja',)))
    def test_unknown_section(self):self.reject('not allowed',pack(NAMES+('vision/run.py',)))
    def test_duplicate(self):self.reject('duplicate',pack(NAMES+('meta',)))
    def test_out_of_bounds(self):self.reject('out of bounds',pack(offsets=[2<<20,4<<20,1<<40]))
    def test_overlap(self):self.reject('overlapping',pack(offsets=[2<<20,2<<20,6<<20]))
    def test_missing_required(self):self.reject('required sections',pack(('gguf',)))

    def test_gguf_on_d_is_still_charged(self):
        data=b'GGUF'+struct.pack('<IQQ',3,0,0)+bytes(200000)
        self.reject('file exceeds storage budget',data,name='model.gguf',model_id=ID)
    def test_small_gguf_still_counts_the_hot_set(self):
        (self.root/'hotset').mkdir();(self.root/'hotset/resident').write_bytes(bytes(99999))
        self.reject('hot-set total',b'GGUF'+struct.pack('<IQQ',3,0,0),name='model.gguf',model_id='small')
    def test_pickle_still_rejected(self):self.reject('only GGUF',b'x',name='model.pt')

if __name__=='__main__':unittest.main()
