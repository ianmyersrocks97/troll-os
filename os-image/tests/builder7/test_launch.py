"""Contract and corruption tests. Never starts a VM or executes the seed."""
from base64 import b64encode
from copy import deepcopy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import launch as h
from proof import canonical, decode, fingerprint, STAGES, verify
from virtual import inspect


class Monitor(unittest.TestCase):
    def setUp(self):
        self.folder = Path("/new")
        self.expected = h.drives(self.folder)
        self.replies = {
            "qmp_capabilities":{}, "query-status":{"running":False,"status":"prelaunch"},
            "query-kvm":{"enabled":True,"present":True},
            "query-block":[dict(inserted=dict(file=f,ro=ro,drv=drv),locked=False) for f,ro,drv in self.expected],
            "query-pci":[{"bus":0,"devices":[dict(class_info={"class":0x100})]}]}

    def test_paused(self):
        args = h.args(self.folder)
        self.assertTrue(inspect(self.replies,self.expected)["was_paused"])
        self.assertEqual(args[-1],"-S")
        self.assertEqual(args[args.index("-m")+1],"4096")
        self.assertEqual(args[args.index("-nic")+1],"none")
        self.assertEqual(sum("readonly=on" in tok for tok in args),3)
        self.assertFalse(any("virtfs" in tok or "virtiofs" in tok or "netdev" in tok for tok in args))

    def test_changing_hardware_fails(self):
        for field, value in (
            ("query-status",dict(running=True,status="running")),
            ("query-kvm",dict(enabled=False,present=True)),
            ("query-pci",[dict(bus=0,devices=[dict(class_info={"class":0x0200})])]),
            ("query-pci",[dict(bus=0,devices=[dict(class_info={"class":0x0604},pci_bridge={})])]),
            ("query-pci",[]),
            ("query-block",self.replies["query-block"][:-1]),
            ("query-block",self.replies["query-block"]*2)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                inspect(self.replies|{field:value},self.expected)

    def test_unexpected_device(self):
        for i in range(4):
            for field, value in (("file","/other"),("drv","host_device"),("ro",i==0),("encrypted",True)):
                bad = deepcopy(self.replies)
                bad["query-block"][i]["inserted"][field] = value
                with self.assertRaises(ValueError):
                    inspect(bad,self.expected)

    def test_unreviewed_launch(self):
        with self.assertRaisesRegex(ValueError,"review mismatch"):
            h.run_reviewed("0"*64)


class Markers(unittest.TestCase):
    def setUp(self):
        self.token = "9"*32
        self.boot = "e1b3d20f-4c74-4806-acd5-ca813fc66606"
        self.versions = {f"test{i}":"1.0" for i in range(78)}
        self.archives = "1"*64
        self.header = b"".join(b"HX_B7_STAGE:"+s.encode()+b"\n" for s in STAGES)
        self.record = dict(ok=True,status="base-installed-verified",count=78,cleaned=True,target_removed=True,
                           challenge=self.token,boot_id=self.boot,archive_count=78,log_bytes=500,
                           installed_sha256=fingerprint(self.versions),expected_sha256=fingerprint(self.versions),
                           archives_sha256=self.archives,usr_tree_sha256="5"*64,keyring_sha256="6"*64,log_sha256="7"*64,
                           md5=dict(pkgs=78,nomd5=0,files=300,bytes=110000),
                           limits=dict(namespaces=["mnt","pid","ipc","uts","net"],free_before=1800000000,
                                       mem_kb=3900000,caps_dropped=26),
                           debootstrap=dict(rc=0,wall=120,stdout_sha256="9"*64,stdout_bytes=44000))

    def raw(self, row):
        return self.header+b"HX_B7:"+b64encode(canonical(row))+b"\r\n"

    def check(self, data):
        return verify(data,self.token,self.boot,self.versions,self.archives)

    def test_approved(self):
        self.assertEqual(self.record,self.check(self.raw(self.record)))

    def test_no_serial_replay_or_truncation(self):
        buf = self.raw(self.record)
        for raw in (b"",buf+buf,buf[:-14],buf.replace(b":install",b":skip"),
                    buf+b"HX_B7_DIAG:abc",buf.replace(b":done",b":clean")):
            with self.assertRaises(ValueError):
                self.check(raw)

    def test_invalid_receipt(self):
        for k,v in (("ok",False),("ok",1),("challenge","3"*32),("boot_id","0"*36),("count",77),
                    ("installed_sha256","0"*64),("expected_sha256","0"*64),("archives_sha256","8"*64),
                    ("keyring_sha256","0"*64),("usr_tree_sha256","a"),("cleaned",False),
                    ("target_removed",0),("status","failed")):
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.check(self.raw(self.record|{k:v}))

    def test_nested_violations(self):
        for outer,k,v in (("md5","pkgs",76),("md5","files",0),("debootstrap","rc",True),
                          ("debootstrap","rc",1),("debootstrap","wall",999),("limits","namespaces",["mnt"]),
                          ("limits","mem_kb",0),("limits","caps_dropped",0)):
            bad = deepcopy(self.record)
            bad[outer][k] = v
            with self.assertRaises(ValueError):
                self.check(self.raw(bad))

    def test_no_ambiguous_json(self):
        for row in (b'{"ok":true,"ok":false}',b'{ "ok": true}',b'[]'):
            with self.assertRaises(ValueError):
                decode(b'HX_B7:'+b64encode(row)+b'\n')

    def test_no_unanchored_seed(self):
        with self.assertRaises(ValueError):
            h.proof.seed({"user-data":"invalid"},"",{})


if __name__ == "__main__":
    unittest.main()
