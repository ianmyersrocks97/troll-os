"""No VM or device access. The actual installer is never executed by this suite."""
from base64 import b64encode
from hashlib import sha256
import gzip
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import build
import media as m
import payload as p
import validate as v

NAME = "usr/lib/hexgenie/something"
SAMPLE = b"verified sample"
HEXD = sha256(SAMPLE).hexdigest()


class EmitterPolicy(unittest.TestCase):
    def test_checked_directories(self):
        rules = {line.strip() for line in (HERE/"hexgenie-emitter.profile").read_text().splitlines()}
        leaves = ("proc/sys/kernel/random", "sys/module/apparmor/parameters",
                  "sys/class/net", "usr/lib/hexgenie", "usr/libexec/hexgenie-product-probe",
                  "usr/share/applications", "usr/lib/systemd/user", "run")
        for path in leaves:
            p = Path(path)
            while p.parts:
                self.assertIn("/"+p.as_posix()+"/ r,", rules)
                p = p.parent
        for suffix in ("", "attr/", "attr/apparmor/"):
            self.assertIn("owner /proc/[0-9]*/"+suffix+" r,", rules)
        self.assertIn("/ r,", rules)  # comparison_fixture inspects every parent, including /
        self.assertIn("/STOP r,", rules)
        self.assertIn("/run/hexgenie-product-probe/STOP r,", rules)
        locks = [s for s in rules if s.endswith("k,") and s.startswith("/usr/")]
        self.assertEqual(locks, ["/usr/libexec/hexgenie-product-probe/fixture/shop.sqlite rk,"])
        self.assertIn("/ledger/overseer/STOP r,", rules)

    def test_emitter_is_not_a_general_reader(self):
        lines = (HERE/"hexgenie-emitter.profile").read_text().splitlines()
        rules = [s.strip() for s in lines if s.strip() and not s.strip().startswith("#")]
        self.assertEqual([s for s in rules if "network" in s], ["deny network,"])
        for rule in rules:
            if rule.startswith(("/proc/", "/sys/", "/usr/", "/run/")) and rule.endswith("/ r,"):
                self.assertNotIn("*", rule)
            self.assertNotIn(rule.split()[0], ("/**", "/proc/**", "/sys/**", "/usr/**", "/run/**"))
        self.assertEqual([s for s in rules if s.endswith(" rix,")],
                         ["/usr/bin/python3 rix,", "/usr/bin/python3.13 rix,"])


def line(label,doc):
    return b"HX_BUILD_"+label.encode()+b":"+b64encode(p.hx_json(doc))+b"\n"


def fake_images():
    return {name:(0o555 if name=="usr/sbin/apparmor_parser" else 0o444,SAMPLE)
            for name in (*p.HX_FIXED,*(name+"something" for name in p.HX_ROOTS))}


class Orchestration(unittest.TestCase):
    """Exercise guest control flow with no OS or mount calls and a memory-only block device."""
    def trial(self,ok=True):
        emitted=[]
        space={"__name__":"test_guest_contract","b7_serial":emitted.append}
        exec(compile((HERE/"payload.py").read_bytes(),"payload.py","exec"),space)
        stages=[]
        space.update(B6_ROOT=Path("/test"),B7_DIR="b7",B7_STATE={"target":str(Path("/test/b7/target"))},
                     b7_layout=lambda final=False:stages.append("layout"),
                     b7_run=lambda c,b,keep:dict(ok=ok and keep,target_removed=not keep),
                     b7_finish=lambda r,keep:stages.append("cleanup") or not keep,
                     hx_project=lambda root,data:{"projected":data==b"fake"},
                     hx_output=lambda plan,root,write:write(root,plan,None))
        source=m.pack_blobs([b"placeholder",b"{}",
                    b"def b8_install(plan):return dict(ok=True,test='trial')",
                    b"def b8_archive(r,p,s):return dict(archive=True)",b"fake"])
        space["hx_run"]("abc","boot",source)
        raw=b"".join(emitted)
        self.assertIn("cleanup",stages)
        self.assertEqual(stages[-1],"layout")
        doc=v.stage(raw,"RESULT")
        self.assertEqual(doc["source"],sha256(source).hexdigest())
        self.assertTrue(doc["cleaned"])
        return doc, raw

    def test_entry_and_both_records(self):
        doc,raw=self.trial()
        self.assertEqual(v.stage(raw,"PACKAGES"),{"ok":True,"test":"trial"})
        self.assertEqual(doc["stage"],"complete")
        self.assertTrue(doc["ok"] and doc["payload"]["projected"] and doc["image"]["archive"])

    def test_bootstrap_failure_produces_no_archive(self):
        doc,raw=self.trial(False)
        self.assertNotIn(b"HX_BUILD_PACKAGES",raw)
        self.assertNotIn("image",doc)
        self.assertEqual(doc["stage"],"base")
        self.assertFalse(doc["ok"])

    def test_transfer_checks_zero_fill_and_both_readbacks(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        class Disk(io.BytesIO):
            def fileno(self):
                return 34
        for mode in ("ok","occupied","corrupt"):
            buf=Disk(bytes(1<<20))
            if mode=="occupied":
                buf.write(b"x")
            fake=Mock(O_RDWR=1,O_NOFOLLOW=2,O_CLOEXEC=4,SEEK_END=2)
            fake.path.samestat.return_value=True
            fake.fdopen.return_value=buf
            def writer(root,plan,sink):
                sink.seek(0)  # b8_archive rewinds the previously checked transfer device.
                sink.write(b"123456")
                return dict(kernel_bytes=3,kernel_sha256=sha256(b"123").hexdigest(),
                            initrd_bytes=3,initrd_sha256=sha256(b"456" if mode=="ok" else b"789").hexdigest())
            scope=dict(b6_layout=lambda:None,Path=lambda _:Mock(),os=fake,
                       stat=SimpleNamespace(S_ISBLK=lambda _:True),HX_ARCHIVE=1<<20)
            with patch.dict(p.hx_output.__globals__,scope):
                if mode=="ok":
                    self.assertEqual(p.hx_output({},None,writer)["initrd_bytes"],3)
                else:
                    with self.assertRaisesRegex(ValueError,"output occupied|output readback"):
                        p.hx_output({},None,writer)
            self.assertTrue(buf.closed)


@unittest.skipUnless(os.name=="posix","requires POSIX descriptor semantics")
class Provision(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.owner=self.root/"root"
        self.owner.mkdir(mode=0o700)
        self.slot=self.owner/".ssh"

    def test_disposable_empty_slot_only(self):
        p.hx_provision(self.root)
        self.slot.mkdir(mode=0o700)
        p.hx_provision(self.root)
        self.assertTrue(self.owner.is_dir())
        self.assertFalse(self.slot.exists())
        self.slot.mkdir(mode=0o700)
        (self.slot/".unexpected").write_bytes(SAMPLE)
        with self.assertRaisesRegex(ValueError,"not empty"):
            p.hx_provision(self.root)
        self.assertEqual((self.slot/".unexpected").read_bytes(),SAMPLE)

    def test_never_follows_or_removes_other_types(self):
        self.slot.mkdir(mode=0o755)
        self.slot.chmod(0o755)
        with self.assertRaisesRegex(ValueError,"provisioning type"):
            p.hx_provision(self.root)
        self.slot.rmdir()
        for kind in ("file","link"):
            if kind=="file":
                self.slot.write_bytes(SAMPLE)
            else:
                self.slot.symlink_to(self.root)
            with self.assertRaisesRegex(ValueError,"provisioning type"):
                p.hx_provision(self.root)
            self.assertTrue(self.slot.exists())
            self.slot.unlink()

    def test_refuse_wrong_parent(self):
        self.owner.rmdir()
        other=self.root/"other"
        (other/".ssh").mkdir(mode=0o700,parents=True)
        self.owner.symlink_to(other)
        with self.assertRaises(ValueError):
            p.hx_provision(self.root)
        self.assertTrue((other/".ssh").is_dir())

    def test_refuse_wrong_owner_or_device(self):
        self.slot.mkdir(mode=0o700)
        for label in ("st_uid","st_gid","st_dev"):
            with self.subTest(label=label):
                actual=os.stat
                def fake(path,*args,**kw):
                    s=actual(path,*args,**kw)
                    if path!=".ssh":
                        return s
                    from types import SimpleNamespace
                    values=dict(st_mode=s.st_mode,st_uid=s.st_uid,st_gid=s.st_gid,st_dev=s.st_dev)
                    values[label]+=1
                    return SimpleNamespace(**values)
                with patch.object(p.os,"stat",fake),self.assertRaisesRegex(ValueError,"provisioning type"):
                    p.hx_provision(self.root)
                self.assertTrue(self.slot.is_dir())


class Projection(unittest.TestCase):
    def test_contract(self):
        imgs = fake_images()
        raw, inventory = m.overlay(imgs)
        self.assertEqual(inventory["files"],len(imgs))
        self.assertEqual(p.hx_payload(raw)[0][NAME],(0o444,SAMPLE,HEXD))

    def test_drift(self):
        raw,_=m.overlay(fake_images())
        for bad in [b"",raw[1:],raw[:-1],raw+b" ",raw[:-1]+b"\0",raw.replace(b"something",b"somethinh",1).replace(SAMPLE,b"tampered sample",1)]:
            with self.assertRaises((UnicodeError,ValueError)):
                p.hx_payload(bad)
        for name in ("/"+NAME,NAME+"/..",NAME+"/./file",NAME+"\\evil",NAME+"//file",NAME+":ads",
                     "etc/passwd","etc/systemd/system/extra.service","usr/lib/systemd/user/start.service"):
            with self.assertRaises(ValueError):
                p.hx_path(name,0o444)
        for mode in (0o777,True,0o555,0o666):
            with self.assertRaises(ValueError):
                p.hx_path(NAME,mode)

    def test_duplicate_and_wrong_modes(self):
        row = [NAME,0o444,len(SAMPLE),HEXD]
        with self.assertRaises(ValueError):
            p.hx_payload(m.pack_blobs([p.hx_json([row,row])])+SAMPLE*2)
        with self.assertRaises(ValueError):
            m.take(NAME,0o444,SAMPLE,fake_images())
        with self.assertRaises(ValueError):
            p.hx_path("usr/sbin/apparmor_parser",0o444)

    @unittest.skipUnless(sys.platform=="linux","real POSIX ownership")
    def test_immutable_projection(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root/"etc").mkdir()
            (root/"etc/machine-id").write_text("7"*32+"\n")
            data,meta=m.overlay(fake_images())
            try:
                self.assertEqual(p.hx_project(root,data),dict(meta,assigned_on_boot=True))
                self.assertEqual((root/"etc/machine-id").read_bytes(),b"")
                self.assertEqual((root/NAME).stat().st_mode & 0o777,0o444)
                self.assertEqual((root/NAME).parent.stat().st_mode & 0o777,0o555)
                with self.assertRaises(ValueError):
                    p.hx_project(root,data)
            finally:
                for sub in root.rglob("*"):
                    if sub.is_dir():
                        sub.chmod(0o700)

    @unittest.skipUnless(sys.platform=="linux","real POSIX links")
    def test_outside_writes_blocked(self):
        with TemporaryDirectory() as d:
            root = Path(d)/"parent"
            root.mkdir()
            (root/"etc").symlink_to(d)
            with self.assertRaises(ValueError):
                p.hx_project(root,m.overlay(fake_images())[0])
            self.assertFalse((Path(d)/"systemd").exists())

    def test_layout(self):
        args=build.command(Path("t"))
        self.assertEqual(args[-1],"-S")
        self.assertEqual(args.count("-drive"),6)
        self.assertEqual(args[args.index("-nic")+1],"none")
        self.assertEqual(args[args.index("-m")+1],"6144")
        self.assertEqual(sum("readonly=on" in arg for arg in args),4)
        self.assertFalse(any("virtfs" in arg or "netdev" in arg for arg in args))
        self.assertEqual([d[1] for d in build.drives(Path("t"))],[False,True,True,True,True,False])
        self.assertEqual([d[2] for d in build.drives(Path("t"))],["qcow2"]+["raw"]*5)

    @unittest.skipUnless(hasattr(os, "fchmod"), "requires descriptor-based POSIX permissions")
    def test_attach_and_reject_occupied_name(self):
        with TemporaryDirectory() as d,patch.object(build,"HX_ARCHIVE",8192):
            root=Path(d).resolve()
            extra,out=build.paths(root)
            with build.attach(root,SAMPLE,lambda _:None) as dest:
                self.assertEqual(dest.read_bytes(),bytes(8192))
                self.assertEqual(extra.read_bytes(),SAMPLE)
            self.assertFalse(extra.exists() or out.exists())
            out.write_bytes(SAMPLE)
            with self.assertRaises(FileExistsError):
                with build.attach(root,SAMPLE,lambda _:None):
                    self.fail("reused file")
            self.assertFalse(extra.exists())
            self.assertEqual(out.read_bytes(),SAMPLE)

    def test_disk_identity(self):
        original = m.pack_blobs([b"loader",b"{}",b"installer",b"packer",SAMPLE])
        medium = original+b"\0"*(-len(original)%512)
        self.assertEqual(p.hx_segments(medium),({},b"installer",b"packer",SAMPLE))
        for bad in (original+b"\x01",medium+b"\0"*512,original[:-2],b"wrong"):
            with self.assertRaises(ValueError):
                p.hx_segments(bad)
        with self.assertRaises(ValueError):
            m.attach({"user-data":"different"},medium)

    @unittest.skipUnless(sys.platform=="linux","requires the signed W14 source packets in dedicated WSL")
    def test_real_seed_compile_only(self):
        h = build.prior
        before = h.base.make_seed(h.base.BUILDER,"3"*32)
        versions = {r["name"]:r["version"] for r in json.loads(m.source(m.HERE/"package-plan.json"))["base"]}
        seed=h.proof.seed(before,(h.HERE/"guest.py").read_text(),versions)
        medium=bytes(1024)
        text=m.attach(seed,medium)["user-data"]
        self.assertLess(len(text),128000)
        self.assertEqual(text.count(m.sha(medium)),1)
        for expected in ('"vde": (1, 1024)', '"vdf": (0, 536870912)',"hx_load(msg['challenge'],msg['boot_id'])"):
            self.assertIn(expected,text)


class Compare(unittest.TestCase):
    def setUp(self):
        self.kernel = os.urandom(4096)
        self.newc = os.urandom(4200)+bytes(3<<20)
        self.data = gzip.compress(self.newc,mtime=0)
        self.row = dict(entries=1234)
        for key,value in (("kernel",self.kernel),("initrd",self.data),("newc",self.newc)):
            self.row[key+"_bytes"]=len(value)
            self.row[key+"_sha256"]=m.sha(value)
        self.plan = dict(size=len(self.kernel),sha256=m.sha(self.kernel))

    def check(self,content,edits=None):
        with patch.object(v,"HX_ARCHIVE",18000):
            return v.compare_stream(io.BytesIO(content.ljust(18000,b"\0")),self.row|dict(edits or {}),self.plan)

    def test_verified_kernel_and_gzip(self):
        content = self.kernel+self.data
        self.assertEqual(self.check(content)["media_sha256"],m.sha(content))
        with TemporaryDirectory() as d:
            folder=Path(d).resolve()/"result"
            v.export(io.BytesIO(content),folder,self.row)
            self.assertEqual((folder/"vmlinuz").read_bytes(),self.kernel)
            self.assertEqual((folder/"root.cpio.gz").read_bytes(),self.data)
            with self.assertRaises(FileExistsError):
                v.export(io.BytesIO(content),folder,self.row)

    def test_invalid_size_or_extra_bytes(self):
        content = self.kernel+self.data
        for edit in (dict(entries=True), dict(kernel_bytes=512), dict(initrd_bytes=len(self.data)+1),
                     dict(newc_bytes=len(self.newc)-1),dict(untrusted=True),dict(kernel_sha256="a"*64),
                     dict(newc_sha256="0"*64),dict(initrd_sha256="b"*64)):
            with self.assertRaises(ValueError):
                self.check(content,edit)
        for bad in (content+b"!",bytes(len(self.kernel))+self.data, content+bytes(18000)):
            with self.assertRaises(ValueError):
                self.check(bad)
        second=self.data+gzip.compress(b"extra",mtime=0)
        with self.assertRaises(ValueError):
            self.check(self.kernel+second,dict(initrd_sha256=m.sha(second),initrd_bytes=len(second)))

    def test_single_result(self):
        data=dict(challenge="a"*32,boot_id="b"*36,source=HEXD,ok=True,cleaned=True,stage="complete",
                  payload=dict(files=2,index_sha256=HEXD,bytes=73,assigned_on_boot=False))
        witness=dict(challenge="a"*32,inputs=dict(readonly_sha256=HEXD,inventory=dict(files=2,index_sha256=HEXD,bytes=73)))
        raw=line("RESULT",data)
        self.assertEqual(v.check_result(raw,witness,"b"*36),data)
        for bad in (raw+raw,raw[:-3],b" ",raw.replace(b"RESULT",b"WITNESS")):
            with self.assertRaises(ValueError):
                v.check_result(bad,witness,"b"*36)
        for edit in (dict(ok=1),dict(stage="base"),dict(cleaned=False),dict(payload={}),dict(error="failure"),
                     dict(boot_id="1"*36),dict(source="0"*64),dict(challenge="2"*32)):
            with self.assertRaises((ValueError,KeyError)):
                v.check_result(line("RESULT",data|edit),witness,"b"*36)


if __name__=="__main__":
    unittest.main(verbosity=2)
