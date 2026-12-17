"""Synthetic controller proofs. No guest launch, mount, profile, or live ledger."""
from base64 import b64encode
from contextlib import ExitStack, contextmanager, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import control as c

DIGEST="a"*64
TOKEN="39"*16
BOOT="e369f386-afd9-41c8-b930-cac2aa770eeb"
OTHER="a6f02ae7-0d6a-476d-b60c-bb1d2d08f9b6"
PIN=dict(trial="f"*32,builder_review="c"*64,evidence_sha256="d"*64,media_sha256="e"*64)
BIND=dict(readonly_sha256="5"*64,inventory=dict(index_sha256="6"*64,files=781))
PLAN=dict(kernel="test",target_sha256=c.verify.f.TARGET,
          payload={"/boot/vmlinuz-test":dict(sha256="3"*64,size=10000)})


def example():
    size=80000
    image=dict(kernel_bytes=10000,kernel_sha256="3"*64,initrd_bytes=4600,initrd_sha256="4"*64,
               newc_bytes=size,newc_sha256="5"*64,entries=425)
    installed=dict(ok=True,status="target-installed-verified",kernel="test",installed_sha256=PLAN["target_sha256"],
                   counts=dict(base=78,install=40,upgraded=7,target=111))
    target=dict(stage="complete",ok=True,cleaned=True,challenge=PIN["trial"],boot_id=OTHER,
                source=BIND["readonly_sha256"],payload=deepcopy(BIND["inventory"]),image=image)
    return dict(result="PASS",execution="BUILT",review=PIN["builder_review"],challenge=PIN["trial"],cleaned=True,
                preserved=True,exit=0,image_id=c.verify.f.IMAGE,inputs=deepcopy(BIND),policy_verified=True,
                signed=dict(files=391,expected=391,errors=[],signature="verified"),bootstrap=dict(ok=True,boot_id=OTHER),
                target=target,installed=installed,transfer=dict(disk_sha256="1"*64,media_sha256=PIN["media_sha256"],
                                                               verified_bytes=size))


class Origin(TestCase):
    def test_exact_builder(self):
        data=example()
        self.assertEqual(c.compare(PIN,data,PLAN,BIND),dict(data["target"]["image"],**data["transfer"]))

    def test_drift(self):
        for field,replacement in (("result","FAIL"),("execution","STARTED"),("review",DIGEST),
               ("challenge",TOKEN),("preserved",1),("cleaned",False),("exit",False),("image_id","stock"),
               ("policy_verified",False),("inputs.readonly_sha256",DIGEST),("signed.signature","not_run"),
               ("signed.files",390),("bootstrap.ok",False),("installed.kernel","other"),
               ("installed.ok",False),("installed.status","partial"),("installed.installed_sha256",DIGEST),
               ("installed.counts.upgraded",0),("target.stage","archive"),("target.ok",False),
               ("target.cleaned",False),("target.challenge",TOKEN),("target.boot_id",BOOT),
               ("target.source",DIGEST),("target.payload.index_sha256",DIGEST),("transfer.media_sha256",DIGEST),
               ("transfer.verified_bytes",1),("target.image.kernel_sha256",DIGEST),("target.image.entries",1)):
            with self.subTest(field=field):
                data=example()
                owner=data
                *rest,last=field.split(".")
                for key in rest:
                    owner=owner[key]
                owner[last]=replacement
                with self.assertRaises(ValueError):
                    c.compare(PIN,data,PLAN,BIND)

    def test_canonical_record(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp).resolve()/"receipt"
            c.ticket.append(path,PIN)
            sha=c.base.sha(path.read_bytes())
            self.assertEqual(c.record(path,sha),PIN)
            with self.assertRaises(ValueError):
                c.record(path,DIGEST)
            for blob in (b'{"k":0,"k":0}\n',b'{"k": 0}\n',b'[]\n',b'{"k":1}',b'{}\r\n'):
                path.write_bytes(blob)
                with self.assertRaises(ValueError):
                    c.record(path)

    def test_payload_paths_and_content(self):
        name="usr/lib/hexgenie/sample"
        digest=c.base.sha(b"real")
        for good,path,blob in ((True,name,b"real"),(False,"/"+name,b"real"),(False,"../"+name,b"real"),
                               (False,name,b"other"),(False,name+"/",b"real")):
            with self.subTest(path=path,good=good),patch.object(c,"product_seed",return_value={path:digest}):
                files={path:(0o444,memoryview(blob),digest)}
                if good:
                    c.verify_payload(files)
                else:
                    with self.assertRaisesRegex(ValueError,"measured payload"):
                        c.verify_payload(files)

    def test_real_environment_contract(self):
        path=Path("/tmp/guest-copy")
        self.assertEqual(c.transport._environment(path),c.environment(path))

    def test_approval_fails_before_media(self):
        with patch.object(c.base,"launch_context"),patch.object(c,"guard"), \
             patch.object(c,"anchor",return_value=(PIN,HERE)),patch.object(c,"review",return_value=(DIGEST,{})), \
             patch.object(c.build,"preflight",side_effect=AssertionError("unexpected read")):
            with self.assertRaisesRegex(ValueError,"boot review"):
                c.preflight("0"*64)


class Trial(TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.temp=Path(stack.enter_context(TemporaryDirectory())).resolve()
        self.dir=self.temp/("boot13-run-"+DIGEST)
        self.record=self.dir/"evidence.json"
        self.seen=self.temp/"boot13-spent"
        self.witness=dict(source_build=PIN,boot_review=DIGEST,components={},expected=dict(media_sha256=PIN["media_sha256"]),
                          transfer={},product="NOT_RUN",system_boot="NOT_RUN",activation=False,release_gate="NOT_RUN")
        self.reply=dict(boot=dict(boot_id=BOOT,challenge=TOKEN,other="ok"),product=dict(boot_id=BOOT,challenge=TOKEN),
                        notes=dict(verified=True))
        self.console=b"test sentinel\n"+b"".join(prefix+b64encode(c.canonical(self.reply["product"]))+b"\n"
                                                for prefix in c.ticket.FRAMES)
        self.exit=0
        self.completed=True
        self.end=dict(guest=True,reason="guest-shutdown")
        self.old=OTHER

        @contextmanager
        def fresh(base,trial,guard,witness,vm):
            self.assertEqual(vm,6)
            try:
                yield self.temp,lambda _:None
            finally:
                witness["cleaned"]=self.completed

        @contextmanager
        def copies(*args):
            yield self.temp/"kernel",self.temp/"ram"

        def run(base,scratch,env,witness,*args):
            witness.update(exit=self.exit,qmp=dict(shutdown=[self.end]),console_sha256=base.sha(self.console))
            return self.console

        def repl(obj,name,**kwargs):
            return stack.enter_context(patch.object(obj,name,**kwargs))

        stack.enter_context(redirect_stdout(io.StringIO()))
        stack.enter_context(patch.object(c.base,"CHECKS",self.temp))
        repl(c.base,"resources")
        repl(c,"guard")
        repl(c,"record",side_effect=lambda *args:dict(bootstrap=dict(boot_id=self.old)))
        self.recheck=repl(c,"unchanged")
        repl(c,"review",return_value=(DIGEST,{}))
        repl(c.volatile,"fresh",side_effect=fresh)
        repl(c.ticket,"copies",side_effect=copies)
        self.launch=repl(c.transport,"launch",side_effect=run)
        repl(c.verify.probe,"issue",return_value=dict(challenge=TOKEN,issued_utc="time",expires_utc="expiry"))
        self.confirm=repl(c.verify,"verify",return_value=self.reply)

    def execute(self,pin=DIGEST):
        c.boot_once(pin,deepcopy(self.witness),{},None,self.temp,PLAN)

    def check_receipt(self,result):
        data=self.record.read_text("ascii")
        for sensitive in (TOKEN,BOOT,"test sentinel"):
            self.assertNotIn(sensitive,data)
        report=json.loads(data)
        self.assertEqual((report["result"],report["activation"],report["release_gate"]),(result,False,"NOT_RUN"))
        self.assertTrue((self.seen/c.ticket.key(TOKEN)).is_dir())
        return report

    def test_full_success_no_reuse(self):
        self.execute()
        report=self.check_receipt("PASS")
        self.assertEqual(report["proof"],{"other":"ok"})
        self.assertTrue(report["cleaned"] and report["preserved"])
        self.assertEqual(report["product"],"PASS")
        self.assertEqual(self.recheck.call_count,2)
        self.assertTrue((self.seen/c.ticket.key(BOOT)).is_dir())
        with self.assertRaises(FileExistsError):
            self.execute()
        self.launch.assert_called_once()

    def test_refuse_wrong_commit(self):
        with self.assertRaisesRegex(ValueError,"review mismatch"):
            self.execute("2"*64)
        self.assertFalse(self.dir.exists())
        self.launch.assert_not_called()

    def reject(self,msg):
        with self.assertRaisesRegex(ValueError,msg):
            self.execute()
        report=self.check_receipt("FAIL")
        self.assertEqual(report["product"],"NOT_RUN")
        self.assertEqual(self.recheck.call_count,2)
        return report

    def test_missing_shutdown(self):
        self.end["guest"]=False
        self.reject("diskless guest exit")
        self.confirm.assert_not_called()

    def test_old_boot(self):
        self.old=BOOT
        self.reject("old guest")

    def test_bad_challenge(self):
        self.reply["product"]["challenge"]="b"*32
        self.reject("guest record identity")

    def test_guest_refused(self):
        self.console=b"no result"
        self.reject("guest boot identifier missing")
        self.confirm.assert_not_called()

    def test_media_changed(self):
        self.recheck.side_effect=[None,ValueError("changed boot bytes")]
        report=self.reject("changed boot bytes")
        self.assertFalse(report["preserved"])

    def test_cleanup_required(self):
        self.completed=False
        self.assertFalse(self.reject("trial residue")["cleaned"])

    def test_untrusted_exception_not_serialized(self):
        self.launch.side_effect=ValueError("test sentinel,"+TOKEN)
        report=self.reject("test sentinel")
        self.assertNotIn("reason",report)
        self.assertTrue(report["preserved"])

    def test_guest_stage_reason_recorded(self):
        self.console=b"x\n"+c.ticket.STAGE+b"identity:cap-prm-missing\n"+c.ticket.STAGE+b"notes:EPERM\n"
        why="guest stage identity:cap-prm-missing,notes:EPERM"
        self.assertEqual(self.reject(why)["reason"],why)
        self.confirm.assert_not_called()

    def test_stage_reason_outside_vocabulary_dropped(self):
        pair="identity:cap-prm-missing"
        for text in ("guest stage identity:"+TOKEN,"guest stage identity:EPERM:x","guest stage "+",".join([pair]*5),
                     "guest stage :EPERM","guest stage identity:EPERM,"):
            with self.subTest(text=text):
                self.assertFalse(c.safe_reason(text))
        self.assertTrue(c.safe_reason("guest stage "+",".join([pair]*4)))


if __name__=="__main__":
    main()
