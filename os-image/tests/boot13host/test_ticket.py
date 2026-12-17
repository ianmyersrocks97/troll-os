"""Offline tests. No command, service or VM starts."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import ticket as t

TOKEN = "0123456789abcdef"*2
BOOT = "55bc6486-fc04-456c-94b2-3a4428bc070b"
def frame(prefix,boot=BOOT,extra=None):
    row={"challenge":TOKEN,"boot_id":boot,**(extra or {})}
    return prefix+b64encode(t.wire(row).rstrip())+b"\r\n"


class Receipt(TestCase):
    def setUp(self):
        tree=TemporaryDirectory()
        self.addCleanup(tree.cleanup)
        self.root=Path(tree.name).resolve()
        self.ledger=self.root/"spent"
        self.seen=t.Spent(self.ledger)
        self.seen.burn(TOKEN)
        self.console=b"\n"+b"".join(frame(s) for s in t.FRAMES)
        self.witness={}
        self.verifier=Mock()
        self.verifier.verify.return_value=dict(boot=dict(challenge=TOKEN,boot_id=BOOT),
                                              product=dict(boot_id=BOOT,challenge=TOKEN))
    def consume(self,console=None):
        return t.consume(self.console if console is None else console,
                         {"challenge":TOKEN},{},None,self.seen,self.verifier,self.witness)

    def test_clean_synthetic_turn(self):
        self.assertNotIn(TOKEN,self.seen)
        self.assertEqual(self.consume(),self.verifier.verify.return_value)
        self.assertEqual(self.verifier.verify.call_count,1)
        self.assertEqual(self.witness["serial_check"]["counts"]["notes"],1)
        self.assertEqual(self.witness["boot_id_sha256"],t.key(BOOT))
        self.assertNotIn(BOOT,str(self.witness))
        self.assertNotIn(TOKEN,str(self.witness))
        self.assertIn(BOOT,t.Spent(self.ledger))
        self.assertIn(TOKEN,t.Spent(self.ledger))
        with self.assertRaises(ValueError):
            self.consume()
        self.assertEqual(self.verifier.verify.call_count,1)

    def test_malformed_output_burns_reported_boot_id(self):
        self.verifier.verify.side_effect=ValueError("bad")
        with self.assertRaises(ValueError):
            self.consume()
        self.assertIn(BOOT,t.Spent(self.ledger))
        self.assertFalse(self.verifier.verify_notes_only.called)

    def test_ambiguous_console_consumes_both_ids(self):
        other=str(uuid.uuid4())
        with self.assertRaises(ValueError):
            self.consume(self.console+frame(t.FRAMES[0],other))
        self.assertFalse(self.verifier.verify.called)
        bound=t.Spent(self.ledger)
        self.assertIn(BOOT,bound)
        self.assertIn(other,bound)

    def test_product_refusal_is_never_a_combined_pass(self):
        self.verifier.verify_notes_only.return_value=dict(
            product=None,boot=dict(boot_id=BOOT,challenge=TOKEN),notes={"ok":True})
        with self.assertRaisesRegex(ValueError,"product refused"):
            self.consume(b"HIVE_BOOT13_REFUSED:product\n"+frame(t.FRAMES[1]))
        self.assertFalse(self.verifier.verify.called)
        self.assertEqual(self.witness["diagnostic_notes"],{"ok":True})
        self.assertIn(BOOT,t.Spent(self.ledger))

    def test_other_trial(self):
        self.verifier.verify.return_value["boot"]["challenge"]="ab"*16
        with self.assertRaisesRegex(ValueError,"record identity"):
            self.consume()

    def test_logs_redacted(self):
        raw=b"Systemd -- fake customer text\nKernel panic\n"+self.console
        with self.assertRaisesRegex(ValueError,"failure marker"):
            self.consume(raw)
        self.assertNotIn("customer",str(self.witness))
        self.assertFalse(self.verifier.verify.called)
        self.assertEqual(self.witness["serial_check"]["counts"]["panic"],1)
        with self.assertRaises(ValueError):
            t.diagnostics(bytes(t.LIMIT+1))

    def test_stop_marker_is_recorded_as_fixed_enums(self):
        # The boot13 serial shape: PID 1 console reset, then only the kernel power-down line.
        tail=b"\x1b[!p\x1b]104\x07\x1b[?7h[    8.901234] reboot: Power down\r\n"
        self.verifier.f=SimpleNamespace(PHASES=("identity",),CODES=frozenset({"network"}),EXEC=frozenset())
        for line,want in ((b"\nHX_BOOT13_STAGE:identity:network\n",["identity","network"]),
                          (b"\nHX_BOOT13_STAGE:secret:customer-text\r\n",["other","other"])):
            with self.assertRaisesRegex(ValueError,"^guest stage "+":".join(want)+"$"):
                self.consume(line+tail)
            self.assertEqual(self.witness["serial_check"]["stages"],[want])
            self.assertEqual(self.witness["serial_check"]["counts"]["stage"],1)
        self.assertNotIn("customer",str(self.witness))
        with self.assertRaisesRegex(ValueError,"^guest stage identity:network$"):
            self.consume(self.console+b"HX_BOOT13_STAGE:identity:network\n")
        self.assertFalse(self.verifier.verify.called)

    def test_exec_and_import_markers_are_fixed_pairs(self):
        """The unit hook and the import guard add phases with their own codes; nothing else crosses over."""
        tail=b"[    8.901234] reboot: Power down\r\n"
        sys.path.insert(0,str(HERE.parent/"boot13"))
        try:
            import frames
        finally:
            sys.path.pop(0)
        self.verifier.f=frames
        for line,want in ((b"\nHX_BOOT13_STAGE:exec:stdout\n",["exec","stdout"]),
                          (b"\nHX_BOOT13_STAGE:exec:lib\r\n",["exec","lib"]),
                          (b"\nHX_BOOT13_STAGE:import:other\n",["import","other"]),
                          (b"\nHX_BOOT13_STAGE:exec:network\n",["exec","other"]),
                          (b"\nHX_BOOT13_STAGE:import:EACCES\n",["import","other"]),
                          (b"\nHX_BOOT13_STAGE:identity:caps\n",["identity","other"]),
                          (b"\nHX_BOOT13_STAGE:nowhere:exec\n",["other","other"])):
            with self.assertRaisesRegex(ValueError,"^guest stage "+":".join(want)+"$"):
                self.consume(line+tail)
            self.assertEqual(self.witness["serial_check"]["stages"],[want])
        with self.assertRaisesRegex(ValueError,"^guest stage exec:timeout$"):
            self.consume(self.console+b"HX_BOOT13_STAGE:exec:timeout\n")
        self.assertFalse(self.verifier.verify.called)
        self.assertFalse(self.verifier.verify_notes_only.called)

    def test_boot13_attempt2_console_names_the_stage(self):
        """Attempt 2 printed one stage line then powered down (91 bytes, no boot record). The verdict fell
        through to 'guest boot identifier missing or ambiguous'; it must name the stage pair instead."""
        sys.path.insert(0,str(HERE.parent/"boot13"))
        try:
            import frames
        finally:
            sys.path.pop(0)
        self.verifier.f=frames
        tail=b"\x1b[!p\x1b]104\x07\x1b[?7h[    7.012345] reboot: Power down\r\n"
        for line,reason in ((frames.stage("identity",ValueError("cap-prm-missing")),
                             "guest stage identity:cap-prm-missing"),
                            (b"\nHX_BOOT13_STAGE:identity:capabilities\n","guest stage identity:other"),
                            (b"\nHX_BOOT13_STAGE:Identity:cap-prm-missing\n","guest stage unparsed"),
                            (b"\nhx_boot13_stage:identity:cap-prm-missing\n","guest stage unparsed")):
            with self.subTest(reason=reason):
                self.witness.clear()
                with self.assertRaises(ValueError) as caught:
                    self.consume(line+tail)
                self.assertEqual(str(caught.exception),reason)
                self.assertEqual(self.witness["serial_check"]["counts"]["stage"],1)
                self.assertEqual(self.witness["serial_check"]["counts"]["poweroff"],1)
                self.assertIn("stages",self.witness["serial_check"])
                self.assertNotIn("Power",str(self.witness))
        self.assertFalse(self.verifier.verify.called)
        self.assertFalse(self.verifier.verify_notes_only.called)

    def test_busy_and_changed_ledger(self):
        for value in ["../../escape","x"*64,None,"A"*32,"","0"*33,1]:
            with self.assertRaises(ValueError):
                self.seen.burn(value)
        with self.assertRaises(ValueError):
            t.Spent(self.ledger).burn(TOKEN)
        with t.exclusive(self.root):
            with self.assertRaises(FileExistsError):
                with t.exclusive(self.root):
                    self.fail()
        self.assertFalse((self.root/"builder6-running").exists())
        (self.ledger/"bad").touch()
        with self.assertRaises(ValueError):
            t.Spent(self.ledger)

    def test_closed_on_stop_or_corrupt_frame(self):
        (self.root/"STOP").touch()
        with self.assertRaises(ValueError):
            with t.exclusive(self.root):
                self.fail()
        for console in (b"", t.FRAMES[1]+b"////\n",self.console*13,frame(t.FRAMES[0],boot="junk")):
            with self.assertRaises(ValueError):
                self.consume(console)
        self.assertFalse(self.verifier.verify.called)

    def test_append_exclusive(self):
        dest=self.root/"result.json"
        t.append(dest,{"x":1})
        with self.assertRaises(FileExistsError):
            t.append(dest,{"x":9})
        self.assertEqual(dest.read_bytes(),b'{"x":1}\n')

    def sample(self):
        src=self.root/"files"
        scratch=self.root/"tmp"
        src.mkdir()
        scratch.mkdir()
        files=(b"k"*1234,b"gzip"*1024)
        transfer=dict(media_sha256=sha256(b"".join(files)).hexdigest())
        for k,name,data in zip(("kernel","initrd"),("vmlinuz","root.cpio.gz"),files):
            (src/name).write_bytes(data)
            transfer[k+"_bytes"]=len(data)
            transfer[k+"_sha256"]=sha256(data).hexdigest()
        return src,transfer,scratch,lambda p:self.assertEqual(p,self.root)

    def test_unknown_targets(self):
        src,row,scratch,check=self.sample()
        occupied=scratch/"vmlinuz"
        occupied.write_bytes(b"prior")
        with self.assertRaises(FileExistsError):
            with t.copies(src,row,scratch,check):
                self.fail()
        self.assertEqual(occupied.read_bytes(),b"prior")

    @skipUnless(hasattr(os,"fchmod"),"POSIX descriptor permissions")
    def test_ram_file_modes_cleanup_and_mismatch(self):
        src,row,scratch,check=self.sample()
        for key in ("kernel_sha256","initrd_sha256","media_sha256"):
            with self.assertRaises(ValueError):
                with t.copies(src,{**row,key:"a"*64},scratch,check):
                    self.fail()
            self.assertEqual(list(scratch.iterdir()),[])
        with self.assertRaises(InterruptedError):
            with t.copies(src,row,scratch,check) as paths:
                for p in paths:
                    self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o400)
                    self.assertEqual(p.read_bytes(),(src/p.name).read_bytes())
                raise InterruptedError("stop")
        self.assertEqual(list(scratch.iterdir()),[])


if __name__=="__main__":
    main()
