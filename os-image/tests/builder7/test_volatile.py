"""Synthetic tmpfs qualification checks. No guest and no mounts."""
from pathlib import Path
from unittest.mock import patch
import sys
import unittest
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import volatile as v
from launch import base

ROW = "11 22 0:2 / /dev/shm rw,nosuid,nodev shared:1 - tmpfs none rw"


class Volatile(unittest.TestCase):
    def test_mount(self):
        self.assertEqual(v.qualify([ROW],8*v.GIB,19*v.GIB,6)["filesystem"],"tmpfs")
        for rows in ([],[ROW,ROW],[ROW.replace("tmpfs","ext4")],[ROW.replace("nodev","dev")],
                     [ROW.replace("/dev/shm","/dev/shm2")], [ROW.replace("nosuid","suid")]):
            with self.assertRaises(ValueError):
                v.qualify(rows,8*v.GIB,19*v.GIB,6)

    def test_floors(self):
        for free,mem,guest in ((6,24,4),(8,15,4),(8,17,6),(12,27,7)):
            with self.assertRaises(ValueError):
                v.qualify([ROW], free*v.GIB,mem*v.GIB,guest)

    def test_identity(self):
        for token in ("../unsafe","a"*31, "A"*32, "b"*33, True):
            with self.assertRaises(ValueError):
                v.directory(token)

    @unittest.skipUnless(sys.platform=="linux","POSIX permissions needed")
    def test_cleanup_after_failed_guest_and_stop(self):
        with tempfile.TemporaryDirectory() as d, patch.object(v,"SHM",Path(d)), \
                patch.object(v,"resources",return_value={}), patch.object(v,"available",return_value=8*v.GIB):
            witness = dict(challenge="d"*32)
            work = v.directory(witness["challenge"])
            with self.assertRaisesRegex(ValueError,"STOP"):
                with v.fresh(base,None,lambda _:None,witness) as (scratch,check):
                    (scratch/"console").write_bytes(b"dummy")
                    with self.assertRaises(ValueError):
                        check(scratch)
                    stop = work/"STOP"
                    stop.touch()
                    try:
                        check(work)
                    finally:
                        stop.unlink()
            self.assertTrue(witness["cleaned"])
            self.assertFalse(work.exists())
            work.mkdir()
            with self.assertRaisesRegex(ValueError,"occupied"):
                with v.fresh(base,None,lambda _:None,witness):
                    self.fail("reused name")
            self.assertTrue(work.is_dir())


if __name__=="__main__":
    unittest.main()
