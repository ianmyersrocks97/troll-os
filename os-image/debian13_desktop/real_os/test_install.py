"""The installer, the first start and the second slot: what can be proved without the virtual PC. No drive is ever opened.

  python -B -m unittest test_install -v          (Windows: the installer script, with made-up drives and small files)
  python3 -B -m unittest test_install -v         (Linux: first start and slots; test_install_tools.sh unpacks what they need
                                                  and names the folder for HX_INSTALL_TOOLS)
"""
import copy
import hashlib
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "overlay"
LIB = OVERLAY / "usr/libexec/hexgenie"
SCRIPT = HERE / "install/Install-TrollOS.ps1"
STATE = OVERLAY / "etc/initramfs-tools/scripts/local-bottom/hexgenie-state"
sys.path[:0] = [str(HERE), str(HERE.parent)]
WINDOWS, LINUX = sys.platform == "win32", sys.platform == "linux"
TOOLS = os.environ.get("HX_INSTALL_TOOLS")
MIB = 1 << 20


def module(path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- a small image, and a second opinion on the partition list, both written without the installer's code -------------
PARTS = (("HEXGENIE_BIOS", 1, 1), ("HEXGENIE_BOOT", 2, 1), ("HEXGENIE_ROOT_A", 3, 1), ("HEXGENIE_ROOT_B", 4, 1),
         ("HEXGENIE_ESP", 5, 1), ("HEXGENIE_STATE", 6, 2))


def image(mib=9, parts=PARTS):
    d = bytearray(os.urandom(mib * MIB))
    d[:MIB] = bytes(MIB)
    total = len(d) // 512
    rows = b"".join(struct.pack("<16s16sQQQ72s", os.urandom(16), os.urandom(16), at * 2048, (at + n) * 2048 - 1, 0,
                                name.encode("utf-16le")) for name, at, n in parts).ljust(128 * 128, b"\0")

    def header(me, other, table):
        h = struct.pack("<8sIIIIQQQQ16sQIII", b"EFI PART", 0x10000, 92, 0, 0, me, other, 34, total - 34, b"G" * 16, table,
                        128, 128, zlib.crc32(rows))
        return h[:16] + struct.pack("<I", zlib.crc32(h)) + h[20:]
    d[446:512] = struct.pack("<B3sB3sII", 0, b"\0\2\0", 0xEE, b"\xff" * 3, 1, total - 1) + bytes(48) + b"\x55\xaa"
    d[512:604] = header(1, total - 1, 2)
    d[1024:1024 + len(rows)] = rows
    d[-33 * 512:] = rows + header(total - 1, 1, total - 33).ljust(512, b"\0")
    return bytes(d)


def table(d):
    """Reads both partition lists, checks every checksum and place, and returns {name: (first, last)}."""
    total, out = len(d) // 512, []
    for me, other, at in ((1, total - 1, 2), (total - 1, 1, total - 33)):
        h = d[me * 512:me * 512 + 92]
        sig, _, _, crc, _, mine, alt, _, last, _, rows_at, n, width, rows_crc = struct.unpack("<8sIIIIQQQQ16sQIII", h)
        rows = d[rows_at * 512:rows_at * 512 + n * width]
        assert (sig, mine, alt, rows_at, last) == (b"EFI PART", me, other, at, total - 34), (sig, mine, alt, rows_at, last)
        assert zlib.crc32(h[:16] + bytes(4) + h[20:]) == crc and zlib.crc32(rows) == rows_crc
        out.append({r[56:].decode("utf-16le").rstrip("\0"): struct.unpack("<QQ", r[32:48]) for r in
                    (rows[i:i + 128] for i in range(0, len(rows), 128)) if any(r[:16])})
    assert out[0] == out[1] and struct.unpack("<I", d[458:462])[0] == total - 1
    return out[0]


# ---- made-up drives, in the shape Get-DriveFacts records ---------------------------------------------------------------
EFI, RESERVED = "{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}", "{e3c9e316-0b5c-4db8-817d-f92df00215ae}"
RECOVERY, BASIC = "{de94bba4-06d1-4d40-a16a-bfd50179d6ac}", "{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}"
LINUX_PART, BIOS = "{0fc63daf-8483-4772-8e79-3d69d8477de4}", "{21686148-6449-6e6f-744e-656564454649}"


def part(kind=BASIC, **more):
    return {**dict(Type=kind, Size=10**9, Letter="", FileSystem="", Windows=False, BitLocker=False, Files=None), **more}


def drive(*parts, **more):
    d = dict(Number=2, Name="Pretend Portable SSD", Serial="S5XXNJ0R123456", Size=10**12, Bus="USB", Sector=512, UniqueId="u-1",
             Path="p-1", IsBoot=False, IsSystem=False, IsOffline=False, IsReadOnly=False, Readable=True, Partitions=list(parts),
             PartitionCount=len(parts))
    return {**d, **more}


NVME = drive(part(EFI), part(RESERVED), part(Letter="C", FileSystem="NTFS", Windows=True, Files=83), part(RECOVERY), Number=1,
             Name="PM9A1 NVMe Samsung 512GB", Serial="3648_3330.", Size=512 * 10**9, Bus="NVMe", UniqueId="u-n", Path="p-n",
             IsBoot=True, IsSystem=True)

HARNESS = r"""
$ErrorActionPreference = 'Stop'
. $env:HX_SCRIPT
Add-Type -TypeDefinition @'
using System; using System.IO;
public class BadStream : FileStream {   // a drive that reads one byte wrong, or stops taking data
    public long Lie = -1, Stop = -1;
    public BadStream(string p) : base(p, FileMode.Open, FileAccess.ReadWrite) {}
    public override int Read(byte[] b, int o, int n) {
        long at = Position; int got = base.Read(b, o, n);
        if (Lie >= at && Lie < at + got) b[o + (int)(Lie - at)] ^= 1; return got; }
    public override void Write(byte[] b, int o, int n) {
        if (Stop >= 0 && Position + n > Stop) throw new IOException("unplugged"); base.Write(b, o, n); }
}
'@
function Get-DriveFacts { $i = [Math]::Min($script:look, $script:looks.Count - 1); $script:look++; $script:looks[$i].drives }
function Open-Drive([int]$Number) { $script:opened += $Number; $s = New-Object BadStream $script:case.target
    $s.Lie = $script:case.lie; $s.Stop = $script:case.stop; $s }
$cases = Get-Content -Raw -Encoding UTF8 $env:HX_CASES | ConvertFrom-Json
$out = foreach ($c in $cases) {
    $script:looks = @($c.looks); $script:look = 0; $script:opened = @(); $script:case = $c
    if ($c.kind -eq 'judge') {
        $all = @(Get-DriveFacts); $no = @(Get-Refusals $all[0] $all ([long]$c.need))
        [pscustomobject]@{ name = $c.name; codes = @($no | ForEach-Object { $_.Split('|')[0] }); advice = (@(Get-Advice $all[0] $no) -join "`n") }
    } else {
        $err = $null; try { [void](Invoke-TrollWrite $c.image $c.sha $c.serial) } catch { $err = $_.Exception.Message }
        [pscustomobject]@{ name = $c.name; error = $err; opened = @($script:opened); looks = $script:look }
    }
}
[IO.File]::WriteAllText($env:HX_OUT, (ConvertTo-Json -Depth 5 -InputObject @($out)))
"""


def powershell(cases, script=None):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "h.ps1").write_text(HARNESS, "utf8")
        (tmp / "s.ps1").write_text(script or SCRIPT.read_text("utf8"), "utf8")
        (tmp / "cases.json").write_text(json.dumps(cases), "utf8")
        env = {**os.environ, "HX_SCRIPT": str(tmp / "s.ps1"), "HX_CASES": str(tmp / "cases.json"), "HX_OUT": str(tmp / "out.json")}
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp / "h.ps1")],
                           capture_output=True, text=True, timeout=180, env=env)
        if not (tmp / "out.json").exists():
            raise AssertionError(r.stdout[-1500:] + r.stderr[-1500:])
        return {row["name"]: row for row in json.loads((tmp / "out.json").read_text("utf8"))}


def judge(name, d, *others, need=80 * 10**9):
    return dict(kind="judge", name=name, need=need, looks=[{"drives": [d, *others]}])


REFUSED = {  # rule: (a drive that breaks it, the other drives)
    "BOOT": (drive(IsBoot=True), []), "NOT_USB": (drive(Bus="NVMe"), []),
    "NO_SERIAL": (drive(Serial=""), [NVME]), "SAME_SERIAL": (drive(), [drive(Number=3, UniqueId="u-2")]),
    "SECTOR": (drive(Sector=4096), []), "SMALL": (drive(Size=64 * 10**9), []), "OFF": (drive(IsOffline=True), []),
    "UNREADABLE": (drive(Readable=False), []), "WINDOWS": (drive(part(Letter="E", Windows=True, Files=9)), []),
    "BITLOCKER": (drive(part(Letter="E", BitLocker=True, Files=0)), []), "EFI": (drive(part(EFI)), []),
    "RESERVED": (drive(part(RESERVED)), []), "RECOVERY": (drive(part(RECOVERY)), []),
    "FILES": (drive(part(Letter="E", FileSystem="exFAT", Files=3)), []), "LOCKED": (drive(part(Letter="E")), []),
    "PARTITIONS": (drive(part(LINUX_PART)), [])}


@unittest.skipUnless(WINDOWS, "Windows PowerShell")
class Judge(unittest.TestCase):
    def test_empty_usb_drive_is_the_only_one_allowed(self):
        self.assertEqual(powershell([judge("empty", drive(), NVME)])["empty"]["codes"], [])

    def test_each_rule_refuses(self):
        got = powershell([judge(code, d, *others) for code, (d, others) in REFUSED.items()])
        for code in REFUSED:
            self.assertIn(code, got[code]["codes"])
        # These stand alone, so losing one would let the drive through.
        for code in ("BOOT", "NOT_USB", "NO_SERIAL", "SAME_SERIAL", "SECTOR", "SMALL", "OFF", "UNREADABLE", "PARTITIONS"):
            self.assertEqual(got[code]["codes"], [code])
        codes = set(re.findall(r"['\"]([A-Z_]+)\|", SCRIPT.read_text("utf8"))) | {"EFI", "RESERVED", "RECOVERY"}
        self.assertEqual(codes, set(REFUSED), "every rule has a drive that breaks it")

    def test_more_drives(self):
        cased = {**NVME, "Bus": "USB", "IsBoot": False, "IsSystem": False, "Number": 2}
        got = powershell([
            judge("windows in a USB case", cased), judge("zeros", drive(Serial="0000000000")),
            judge("both without serial", drive(Serial=""), drive(Serial="", Number=3)), judge("system", drive(IsSystem=True)),
            judge("write-protected", drive(IsReadOnly=True)), judge("hidden partitions", drive(PartitionCount=2)),
            judge("old style", drive(part("239"), part("39"))),
            judge("new", drive(part(Letter="E", FileSystem="exFAT", Files=0))), judge("only reserved", drive(part(RESERVED))),
            judge("troll", drive(part(BIOS), *[part(LINUX_PART)] * 4, part(EFI)))])
        for code in ("WINDOWS", "EFI", "RESERVED", "RECOVERY", "FILES", "PARTITIONS"):
            self.assertIn(code, got["windows in a USB case"]["codes"])
        self.assertEqual(got["windows in a USB case"]["advice"], "Leave this drive alone.")
        self.assertEqual(got["zeros"]["codes"], ["NO_SERIAL"])
        self.assertEqual(got["both without serial"]["codes"], ["NO_SERIAL"])
        self.assertEqual((got["system"]["codes"], got["write-protected"]["codes"]), (["BOOT"], ["OFF"]))
        self.assertEqual(got["hidden partitions"]["codes"], ["PARTITIONS"])
        self.assertEqual(got["old style"]["codes"], ["EFI", "RECOVERY", "PARTITIONS"])
        self.assertEqual(got["new"]["codes"], ["PARTITIONS"], "a factory volume is refused too")
        self.assertIn("Delete Volume", got["new"]["advice"])
        self.assertIn("Clear-Disk", got["only reserved"]["advice"])
        self.assertIn("ERASES every file", got["troll"]["advice"])
        self.assertTrue(got["troll"]["codes"], "advice is not permission")

    def test_no_way_around(self):
        text = SCRIPT.read_text("utf8")
        self.assertIn("[string]$Image, [string]$Sha256, [string]$Serial\n)", text)
        self.assertNotRegex(text, r"(?i)\$(force|override|skip|yes)\b|-Verb\s+RunAs")
        self.assertNotIn("\u2014", text)
        self.assertEqual((text.count("[TrollDisk]::Open("), text.count("Open-Drive $")), (1, 1))


@unittest.skipUnless(WINDOWS, "Windows PowerShell")
class Write(unittest.TestCase):
    SIZE = 40 * MIB + 7 * 512

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.raw, self.start = Path(tmp.name), image(), {}
        (self.tmp / "os.raw").write_bytes(self.raw)
        self.good = drive(Size=self.SIZE)

    def case(self, name, looks=None, before=None, lie=-1, stop=-1, serial=None, raw=None, sha=None):
        target = self.tmp / (name + ".drive")
        blank = bytes(MIB) + os.urandom(self.SIZE - MIB)
        target.write_bytes(before(blank) if before else blank)
        self.start[name] = target.read_bytes()
        img = self.tmp / "os.raw"
        if raw is not None:
            img = self.tmp / (name + ".raw")
            img.write_bytes(raw)
        return dict(kind="write", name=name, looks=[{"drives": x} for x in looks or [[NVME, self.good]]], target=str(target),
                    lie=lie, stop=stop, image=str(img), sha=sha or hashlib.sha256(img.read_bytes()).hexdigest(),
                    serial=serial or self.good["Serial"])

    def now(self, name):
        return (self.tmp / (name + ".drive")).read_bytes()

    def test_written_checked_and_stretched(self):
        got = powershell([self.case("good")])["good"]
        self.assertEqual((got["error"], got["opened"], got["looks"]), (None, [2], 3))
        d = self.now("good")
        self.assertEqual(d[MIB:len(self.raw)], self.raw[MIB:])
        was, new = table(self.raw), table(d)
        self.assertEqual(new.pop("HEXGENIE_STATE"), (6 * 2048, 39 * 2048 - 1), "to the last whole MiB before the second list")
        self.assertEqual(new, {k: v for k, v in was.items() if k != "HEXGENIE_STATE"})

    def test_every_drive_gets_ids_of_its_own(self):
        got = powershell([self.case("one"), self.case("two")])
        self.assertEqual([got[n]["error"] for n in ("one", "two")], [None, None])
        rows = [i for i in range(128) if self.raw[1024 + 128 * i:1024 + 128 * i + 16] != bytes(16)]
        ids = [d[at:at + 16] for d in (self.raw, self.now("one"), self.now("two")) for at in (512 + 56, *(1024 + 128 * i + 16 for i in rows))]
        self.assertEqual(len(set(ids[len(rows) + 1:])), 2 * (len(rows) + 1), "no ID twice, on one drive or on two")
        self.assertFalse(set(ids[:len(rows) + 1]) & set(ids[len(rows) + 1:]), "and none from the image")

    def test_the_owners_private_image_is_accepted(self):
        """Only the release tool refuses it (test_release.Private)."""
        c = self.case("troll-os-private", raw=self.raw[:3 * MIB] + b"PRIVATE-IMAGE" + self.raw[3 * MIB + 13:])
        self.assertTrue(c["image"].endswith("troll-os-private.raw"))
        self.assertIsNone(powershell([c])["troll-os-private"]["error"])
        self.assertEqual(self.now("troll-os-private")[3 * MIB:3 * MIB + 13], b"PRIVATE-IMAGE")

    def test_exactly_big_enough(self):
        c = self.case("exact", looks=[[drive(Size=len(self.raw))]], before=lambda d: d[:len(self.raw)])
        self.assertIsNone(powershell([c])["exact"]["error"])
        self.assertEqual(table(self.now("exact")), table(self.raw))

    def test_stopped_before_anything_is_written(self):
        g = self.good
        other = {**g, "UniqueId": "u-9", "Path": "p-9", "Name": "Another Drive"}
        now_windows = {**NVME, "Number": 2, "Serial": g["Serial"], "Bus": "USB", "IsBoot": False, "IsSystem": False}
        test_image = image(parts=(("TROLL_TEST_ONLY", 1, 1), *PARTS[1:]))
        broken = bytearray(self.raw)
        broken[1024 + 40] ^= 1
        never_opened = {
            "swap after check": (dict(looks=[[g], [other]]), "changed"),
            "gone after check": (dict(looks=[[g], [NVME]]), "No connected drive"),
            "number moved": (dict(looks=[[g], [{**g, "Number": 3}]]), "changed"),
            "twin arrives": (dict(looks=[[g], [g, {**g, "Number": 3}]]), "same serial"),
            "twins": (dict(looks=[[g, {**g, "Number": 3}]]), "same serial"),
            "wrong serial": (dict(serial="s5xxnj0r123456"), "No connected drive"),
            "windows drive": (dict(serial=NVME["Serial"]), "refused"),
            "wrong hash": (dict(sha="0" * 64), "does not match that SHA-256"),
            "short hash": (dict(sha="abc"), "64 letters"),
            "test image": (dict(raw=test_image), "test account"),
            "damaged list": (dict(raw=bytes(broken)), "damaged"),
            "not an image": (dict(raw=bytes(9 * MIB)), "not a Troll OS image")}
        put = lambda at, what: (lambda d: d[:at] + what + d[at + len(what):])
        opened = {
            "swap while opening": (dict(looks=[[g], [g], [other]]), "changed"),
            "windows while opening": (dict(looks=[[g], [g], [now_windows]]), "refused"),
            "hidden ntfs": (dict(before=put(3, b"NTFS    ")), "not empty"),
            "hidden bitlocker": (dict(before=put(3, b"-FVE-FS-")), "not empty"),
            "hidden luks": (dict(before=put(0, b"LUKS\xba\xbe")), "not empty"),
            "hidden ext4": (dict(before=put(1080, b"\x53\xef")), "not empty"),
            "hidden mbr": (dict(before=lambda d: put(510, b"\x55\xaa")(put(450, b"\x07")(d))), "not empty"),
            "hidden gpt": (dict(before=put(0, self.raw[:MIB])), "not empty"),
            "cannot read": (dict(before=lambda d: d[:MIB // 2]), "Reading stopped")}
        got = powershell([self.case(k, **kw) for k, (kw, _) in {**never_opened, **opened}.items()])
        for name, (_, words) in {**never_opened, **opened}.items():
            with self.subTest(name):
                self.assertIn(words, got[name]["error"] or "WRITTEN")
                self.assertEqual(self.now(name), self.start[name])
                self.assertEqual(got[name]["opened"], [] if name in never_opened else [2])

    def test_a_bad_or_cut_write_leaves_an_empty_drive_that_can_be_written_again(self):
        got = powershell([self.case("lie", lie=5 * MIB + 9), self.case("lie at end", lie=self.SIZE - 5), self.case("cut", stop=6 * MIB)])
        for name in ("lie", "lie at end", "cut"):
            self.assertIsNotNone(got[name]["error"], name)
            self.assertEqual(self.now(name)[:MIB], bytes(MIB), name + ": nothing starts from a half-written drive")
        again = self.case("again", before=lambda _: self.now("cut"))
        self.assertIsNone(powershell([again])["again"]["error"])
        table(self.now("again"))

    def test_removing_a_protection_is_noticed(self):
        """Each guard is taken out of a copy of the script. The case it guards must then go wrong."""
        text, g = SCRIPT.read_text("utf8"), self.good
        other = {**g, "UniqueId": "u-9"}
        again = "$chosen = Select-Drive $Serial $source.Length $chosen\n"
        rows = [
            (again + "        $drive", "$drive", dict(looks=[[g], [NVME], [g]]), "opened"),
            (again + "            [void]", "[void]", dict(looks=[[g], [g], [other]]), "written"),
            ("(Get-Identity $hit[0]) -cne (Get-Identity $Expected)", "$false", dict(looks=[[g], [other]]), "written"),
            ("if ($no.Count) { throw", "if ($false) { throw",
             dict(serial=NVME["Serial"], looks=[[{**NVME, "Size": self.SIZE}]]), "written"),
            ("if ($left) {", "if ($false) {", dict(before=lambda d: d[:3] + b"NTFS    " + d[11:]), "written"),
            ("if ((Complete-Hash $hash) -cne $Sha256)", "if ($false)", dict(sha="0" * 64), "opened"),
            ("if ((Complete-Hash $check) -cne $Sha256)", "if ($false)", dict(lie=5 * MIB + 9), "written"),
            ("-ceq 'TROLL_TEST_ONLY'", "-ceq 'x'", dict(raw=image(parts=(("TROLL_TEST_ONLY", 1, 1), *PARTS[1:]))), "written")]
        for i, (old, new, kw, wrong) in enumerate(rows):
            with self.subTest(old):
                self.assertEqual(text.count(old), 1)
                case = self.case(f"m{i}", **kw)
                self.assertIsNotNone(powershell([case])[f"m{i}"]["error"])
                (self.tmp / f"m{i}.drive").write_bytes(self.start[f"m{i}"])
                got = powershell([case], text.replace(old, new))[f"m{i}"]
                self.assertTrue(got["opened"] if wrong == "opened" else got["error"] is None, got)


# ---- Linux: first start ------------------------------------------------------------------------------------------------
@unittest.skipUnless(LINUX and TOOLS, "needs HX_INSTALL_TOOLS")
class FirstStart(unittest.TestCase):
    """The shipped script, run by Debian's busybox shell with Debian's own cryptsetup and mke2fs on ordinary files.
    Mounting and unlocking for real need administrator rights: those are stand-ins that write down what was asked."""
    WORDS = "four unrelated words"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        r = self.r = Path(tmp.name)
        for d in ("bin", "boot-disk/grub", "root/state", "run", "sys/class/block", "dev/mapper", "scripts", "proc", "tools"):
            (r / d).mkdir(parents=True)
        for disk in ("sda", "sdb"):
            for n, name in ((2, "HEXGENIE_BOOT"), (3, "HEXGENIE_ROOT_A"), (5, "HEXGENIE_STATE")):
                p = r / f"sys/pci/{disk}/{disk}{n}"
                p.mkdir(parents=True)
                (p / "partition").write_text(str(n))
                (p / "uevent").write_text(f"DEVNAME={disk}{n}\nPARTNAME={name}\n")
                (r / f"sys/class/block/{disk}{n}").symlink_to(p)
        for name in ("sda5", "sdb5"):
            with (r / "dev" / name).open("wb") as f:
                f.truncate(64 * MIB)
        (r / "proc/mounts").write_text(f"proc /proc proc rw 0 0\n/dev/sda3 {r}/root ext4 ro 0 0\n")
        (r / "proc/cmdline").write_text("ro quiet root=PARTUUID=0a-1 rauc.slot=A panic=30\n")
        (r / "scripts/functions").write_text('panic() { echo "PANIC: $*"; exit 9; }\n')
        env = r / "boot-disk/grub/grubenv"
        self.tool("grub-editenv", env, "create")
        self.tool("grub-editenv", env, "set", "A_OK=1", "A_TRY=1", "B_OK=0", "B_TRY=0")
        (r / "boot-disk/first-start").touch()
        log = f'echo "$(basename $0) $*" >> {r}/calls\n'
        fakes = {
            "mount": log + f'''case "$*" in *troll-boot*) rmdir {r}/run/troll-boot && ln -s {r}/boot-disk {r}/run/troll-boot;;
              *" {r}/root/state") [ "$(dd if="$5" bs=1 skip=1080 count=2 2>/dev/null | od -An -tx1 | tr -d " ")" = 53ef ];; esac''',
            "umount": log + f'rm {r}/run/troll-boot; mkdir {r}/run/troll-boot; grep -a A_TRY {r}/boot-disk/grub/grubenv >> {r}/calls',
            "blkid": f'[ "$*" = "-o device -t PARTUUID=0a-1" ] && cat {r}/twins', "udevadm": "exit 0",
            "modprobe": "exit 0", "sync": "exit 0", "poweroff": log + "kill -9 $PPID", "reboot": log + "kill -9 $PPID",
            "cryptsetup": log + f'''case "$1" in
              luksFormat) exec {TOOLS}/run-debian cryptsetup --pbkdf pbkdf2 --pbkdf-force-iterations 1000 "$@";;
              open) {TOOLS}/run-debian cryptsetup open --test-passphrase --type luks2 --key-file=- "$5" || exit $?
                echo "opened $6" >> {r}/calls; [ -e {r}/dev/mapper/$6 ] || truncate -s 32M {r}/dev/mapper/$6;;
              *) exec {TOOLS}/run-debian cryptsetup "$@";; esac'''}
        (r / "twins").write_text("/dev/sda3\n")
        for name, body in fakes.items():
            (r / "bin" / name).write_text("#!/bin/sh\n" + body + "\n")
            (r / "bin" / name).chmod(0o755)
        for name in ("mkfs.ext4", "grub-editenv"):
            (r / "tools" / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {r}/calls\nexec {TOOLS}/run-debian {name} "$@"\n')
            (r / "tools" / name).chmod(0o755)

    def tool(self, *argv):
        return subprocess.run([TOOLS + "/run-debian", *map(str, argv)], check=True, capture_output=True, text=True).stdout

    def run_it(self, *typed, edit=lambda s: s):
        r, text = self.r, edit(STATE.read_text("utf8"))
        text = text.replace("/usr/lib/troll", f"{r}/tools").replace('"/dev/${p##*/}"', f'"{r}/dev/${{p##*/}}"')
        text = re.sub(r"(?<![\w}/.])(/scripts/functions|/sys/class/block|/dev/mapper|/dev/ttyS0|/proc/|/run/)", rf"{r}\1", text)
        (r / "script").write_text(text)
        (r / "calls").write_text("")
        (r / "dev/ttyS0").write_text("")
        for leftover in (r / "run").iterdir():  # memory only: empty after every start
            leftover.unlink() if leftover.is_symlink() or leftover.is_file() else shutil.rmtree(leftover)
        # Marks are appended here, a real serial line keeps them all.
        text = text.replace(f"> {r}/dev/ttyS0", f">> {r}/dev/ttyS0")
        (r / "script").write_text(text)
        p = subprocess.run([f"{TOOLS}/busybox", "ash", str(r / "script")], input="".join(t + "\n" for t in typed),
                           capture_output=True, text=True, timeout=60,
                           env={"PATH": f"{r}/bin:/usr/bin:/bin:/usr/sbin", "rootmnt": f"{r}/root"})
        self.calls, tty = (r / "calls").read_text(), (r / "dev/ttyS0").read_text()
        self.marks = re.findall(r"(?m)^HX_TROLL_FIRST:(\w+)$", tty)
        self.assertNotIn(self.WORDS, self.calls + tty + p.stdout + p.stderr, "the passphrase is never shown")
        return p

    def is_luks(self):
        return subprocess.run([TOOLS + "/run-debian", "cryptsetup", "isLuks", str(self.r / "dev/sda5")]).returncode == 0

    def flag(self):
        return (self.r / "boot-disk/first-start").exists()

    def test_locked(self):
        p = self.run_it("", "maybe", "1", "short", self.WORDS, "different words here", self.WORDS, self.WORDS)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.marks, ["choose"] * 3 + ["new_passphrase"] * 2 + ["again", "new_passphrase", "again", "formatting", "ready"])
        self.assertTrue(self.is_luks())
        self.assertFalse(self.flag())
        self.assertIn("Forget it, and your files are gone for good", p.stdout)
        self.assertRegex(self.calls, r"mount -t ext4 -o rw,nodev,nosuid \S+/dev/mapper/troll-state ")
        tries = re.findall(r"A_TRY=(\d)", re.sub(r"(?m)^grub-editenv.*$", "", self.calls))
        self.assertEqual((tries[1], tries[-1]), ("0", "1"), "waiting for a person is not a failed start, what follows is")
        # Next starts: wrong, empty, then right.
        p = self.run_it("four unrelated word", "", self.WORDS)
        self.assertEqual((p.returncode, self.marks), (0, ["passphrase", "wrong", "passphrase", "passphrase"]), p.stdout + p.stderr)
        self.assertIn("cannot be recovered by anyone", p.stdout)
        self.assertNotRegex(self.calls, "mkfs|luksFormat")
        self.assertEqual(self.calls.count("opened troll-state"), 1)
        # Switched off at the question: the slot is not blamed.
        self.run_it("off")
        self.assertIn("poweroff -f", self.calls)
        self.assertIn("A_TRY=0", (self.r / "boot-disk/grub/grubenv").read_text())

    def test_storage_fault_is_not_called_a_wrong_passphrase(self):
        self.run_it("1", self.WORDS, self.WORDS)
        p = self.run_it(self.WORDS, edit=lambda s: s.replace("cryptsetup open --type luks2 --key-file=- \"$dev\" troll-state 2>", "sh -c 'exit 4' 2>"))
        self.assertIn("PANIC: Troll OS could not open its storage. Your files were not changed.", p.stdout)

    def test_not_locked(self):
        p = self.run_it("2")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(self.is_luks() or self.flag())
        self.assertRegex(self.calls, r"mount -t ext4 -o rw,nodev,nosuid \S+/dev/sda5 ")
        self.assertIn("has_journal", self.tool("dumpe2fs", "-h", self.r / "dev/sda5"), "ext4, not busybox's older kind")
        self.assertEqual((self.run_it().returncode, self.marks), (0, []), "no more questions")

    def test_cut_at_every_step_asks_again(self):
        cuts = (("  files=$dev\n  if", "  kill -9 $$\n  if"),
                ("    unset p1 p2\n    files", "    kill -9 $$\n    files"),
                ("  sync\n  open_boot", "  kill -9 $$\n  open_boot"))
        for old, new in cuts:
            self.assertEqual(STATE.read_text("utf8").count(old), 1, old)
            self.assertNotEqual(self.run_it("1", self.WORDS, self.WORDS, edit=lambda s: s.replace(old, new)).returncode, 0)
            self.assertTrue(self.flag(), old)
        self.assertTrue(self.is_luks())
        p = self.run_it("2")
        self.assertEqual((p.returncode, self.marks), (0, ["choose", "formatting", "ready"]), p.stdout + p.stderr)
        self.assertFalse(self.is_luks(), "an old lock header would ask for a passphrase nobody has")

    def test_used_storage_is_never_formatted(self):
        (self.r / "boot-disk/first-start").unlink()
        disk = self.r / "dev/sda5"
        for content in (bytes(64 * MIB), os.urandom(64 * MIB)):
            disk.write_bytes(content)
            p = self.run_it("1", self.WORDS, self.WORDS)
            self.assertIn("PANIC: Troll OS could not open its storage. Your files were not changed.", p.stdout)
            self.assertTrue(disk.read_bytes() == content)
        self.run_it("2", edit=lambda s: s.replace('if [ -n "$fresh" ]', "if true"))
        self.assertFalse(disk.read_bytes() == content, "without the guard it would have been formatted")

    def test_only_the_drive_it_started_from(self):
        (self.r / "dev/sdb5").write_bytes(b"other drive")
        self.assertEqual(self.run_it("2").returncode, 0)
        self.assertEqual((self.r / "dev/sdb5").read_bytes(), b"other drive")
        self.assertNotIn("sdb", self.calls)
        shutil.rmtree(self.r / "sys/pci/sda/sda5")
        self.assertIn("could not find its storage", self.run_it("2").stdout)
        self.assertNotIn("mkfs", self.calls)

    def test_start_up_area_and_update_links_are_this_drives(self):
        self.assertEqual(self.run_it("2").returncode, 0)
        self.assertRegex(self.calls, rf"mount -t ext4 -o rw,nodev,nosuid,noexec {self.r}/dev/sda2 {self.r}/root/boot\n")
        self.assertEqual(os.readlink(self.r / "run/troll-disk/HEXGENIE_ROOT_A"), f"{self.r}/dev/sda3")
        self.assertNotRegex((OVERLAY / "etc/fstab").read_text("utf8"), r"(?m)^[^#].*/boot")
        self.assertNotIn("by-part", re.sub("(?m)^#.*", "", (OVERLAY / "etc/rauc/system.conf").read_text("utf8")))

    def test_two_exact_copies_are_left_alone(self):
        for twins in ("/dev/sda3\n/dev/sdb3\n", ""):
            (self.r / "twins").write_text(twins)
            p = self.run_it("2")
            self.assertIn("PANIC: Two drives in this PC are exact copies", p.stdout)
            self.assertEqual((self.marks, "mount" in self.calls), ([], False))

    def test_a_restore_that_was_cut_short_holds_a_normal_start(self):
        self.assertEqual(self.run_it("2").returncode, 0)
        env = lambda: self.tool("grub-editenv", self.r / "boot-disk/grub/grubenv", "list")
        self.assertNotIn("rescue", env())
        for name in ("home", "hexgenie", "system"):
            shutil.rmtree(self.r / "root/state" / name)               # just what the cut left
        (self.r / "root/state/restore.json").write_text("{}")
        p = self.run_it("")
        self.assertIn("WAS CUT SHORT", p.stdout)
        self.assertEqual(self.marks, ["restore_waiting"])
        self.assertIn("reboot -f", self.calls)
        self.assertIn("HX_NEXT=rescue\n", env()); self.assertIn("A_TRY=0\n", env())
        self.assertEqual([x.name for x in (self.r / "root/state").iterdir()], ["restore.json"], "no empty folders were made in between")
        self.assertNotIn("mount -o bind", self.calls)
        (self.r / "root/state/restore.json").unlink()
        self.assertEqual((self.run_it().returncode, self.marks), (0, []))

    def test_only_a_start_past_the_storage_can_be_a_fault_of_the_screen(self):
        env = lambda: self.tool("grub-editenv", self.r / "boot-disk/grub/grubenv", "list")
        for cut in ("  sync\n  open_boot", "remember \"HX_DRAWN=early\""):                # in first setup, and right before the mark
            self.run_it("2", edit=lambda s: s.replace(cut, "  kill -9 $$\n" + cut))
            self.assertNotIn("HX_DRAWN", env(), cut)
        (self.r / "boot-disk/first-start").touch()
        self.assertEqual(self.run_it("2").returncode, 0)
        self.assertIn("HX_DRAWN=early\n", env())

    def test_flag_goes_before_first_use(self):
        self.run_it("2")
        self.assertLess(self.calls[:self.calls.index("HX_DRAWN=early")].rindex("umount"), self.calls.index(f" {self.r}/root/state\n"))
        (self.r / "boot-disk/first-start").touch()
        p = self.run_it("2", edit=lambda s: s.replace('rm "$boot/first-start"', "false"))
        self.assertIn("PANIC", p.stdout)
        self.assertNotIn(f" {self.r}/root/state\n", self.calls)


@unittest.skipUnless(LINUX and TOOLS, "needs HX_INSTALL_TOOLS")
class Spare(unittest.TestCase):
    spare = module(LIB / "troll-spare.py") if LINUX else None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r = Path(tmp.name)
        (self.r / "bin").mkdir()
        (self.r / "bin/grub-editenv").write_text(f'#!/bin/sh\nexec {TOOLS}/run-debian grub-editenv "$@"\n')
        (self.r / "bin/grub-editenv").chmod(0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = f"{self.r}/bin:{old}"
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        self.env = self.r / "grubenv"
        subprocess.run(["grub-editenv", self.env, "create"], check=True)
        subprocess.run(["grub-editenv", self.env, "set", "ORDER=A B", "A_OK=1", "A_TRY=0", "B_OK=0", "B_TRY=1"], check=True)
        self.a, self.b = self.r / "a", self.r / "b"
        self.a.write_bytes(os.urandom(9 * MIB) + bytes(3 * MIB) + b"x" * 512)
        self.b.write_bytes(os.urandom(12 * MIB + 512))
        self.src, self.dst = os.open(self.a, os.O_RDONLY), os.open(self.b, os.O_RDWR)
        self.addCleanup(os.close, self.src)
        self.addCleanup(os.close, self.dst)

    def fill(self):
        return self.spare.fill("A", self.src, self.dst, self.env)

    def ok(self):
        e = self.spare.read_env(self.env)
        return e["B_OK"], e["B_TRY"]

    def test_copy_then_ready(self):
        inode = self.env.stat().st_ino
        self.assertTrue(self.fill()["pass"])
        self.assertTrue(self.a.read_bytes() == self.b.read_bytes())
        self.assertEqual(self.ok(), ("1", "0"))
        self.assertEqual((self.env.stat().st_ino, self.env.stat().st_size), (inode, 1024), "written in place, where GRUB looks")
        self.assertEqual(self.spare.read_env(self.env)["ORDER"], "A B")
        self.assertEqual(self.fill()["wrote_mib"], 0, "only differences are written, so a cut copy continues")

    def test_not_ready_until_checked(self):
        real = self.spare.copy
        self.addCleanup(setattr, self.spare, "copy", real)
        self.spare.set_env("B_OK=1", env=self.env)

        def cut(src, dst, total):
            os.pwrite(dst, os.pread(src, MIB, 0), 0)
            raise KeyboardInterrupt  # the power goes here
        self.spare.copy = cut
        with self.assertRaises(KeyboardInterrupt):
            self.fill()
        self.assertEqual(self.ok()[0], "0", "switched off before the first byte changes")
        self.spare.copy = lambda src, dst, total: real(src, dst, total) and os.pwrite(dst, b"?", 11 * MIB)
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.fill()
        self.assertEqual(self.ok()[0], "0")
        os.truncate(self.b, 12 * MIB)
        with self.assertRaisesRegex(ValueError, "size"):
            self.fill()

    def test_other_slot_is_on_the_same_drive(self):
        for disk in ("sda", "sdb"):
            for n, name in ((3, "A"), (4, "B")):
                p = self.r / f"sys/devices/{disk}/{disk}{n}"
                p.mkdir(parents=True)
                (p / "partition").write_text(str(n))
                (p / "uevent").write_text(f"PARTNAME=HEXGENIE_ROOT_{name}\n")
        (self.r / "sys/dev/block").mkdir(parents=True)
        (self.r / "sys/dev/block/8:19").symlink_to(self.r / "sys/devices/sdb/sdb3")
        self.assertEqual(self.spare.other_slot("A", os.makedev(8, 19), self.r / "sys"), "/dev/sdb4")
        shutil.rmtree(self.r / "sys/devices/sdb/sdb4")
        with self.assertRaises(ValueError):
            self.spare.other_slot("A", os.makedev(8, 19), self.r / "sys")
        for minor, disk in ((3, "sda/sda3"), (20, "sdb/sdb3")):   # the start-up area must be on that drive too
            (self.r / f"sys/dev/block/8:{minor}").symlink_to(self.r / "sys/devices" / disk)
        self.spare.one_drive([os.makedev(8, 19), os.makedev(8, 20)], self.r / "sys")
        with self.assertRaisesRegex(ValueError, "another drive"):
            self.spare.one_drive([os.makedev(8, 19), os.makedev(8, 3)], self.r / "sys")


class Rules(unittest.TestCase):
    def test_slow_is_not_broken(self):
        f = module(LIB / "troll-health.py").patience
        self.assertEqual([f(120, 15), f(180, 15), f(120, 60), f(120, 300)], [120, 180, 240, 600])

    def test_restart_into_the_other_copy(self):
        f = module(LIB / "troll-health.py").should_restart
        dark, core = {"screen": False}, {"screen": True}
        ready = {"B_OK": "1", "B_TRY": "0", "A_OK": "1", "A_TRY": "1"}
        self.assertTrue(f(dark, "A", ready, True) and f(core, "A", ready, False))
        self.assertFalse(f(core, "A", ready, True), "someone may have open work")
        for env in ({**ready, "B_OK": "0"}, {**ready, "B_TRY": "1"}, {}):
            self.assertFalse(f(dark, "A", env, False), env)
        self.assertFalse(f(dark, "B", ready, False), "both failed: stop, do not go round and round")
        self.assertFalse(f(dark, "", ready, False))

    def test_half_made_account(self):
        accounts = module(LIB / "troll-accounts.py")
        people = accounts.troll_owner.people
        pw = "root:x:0:0::/root:/bin/bash\ngdm:x:120:1::/x:/bin/false\nsam:x:1000:1000::/home/sam:/bin/bash\n"
        never, always = (lambda home: False), (lambda home: True)
        f = lambda passwd, shadow, used, setup_open=True: accounts.half_made(people(passwd, shadow), setup_open, used)
        self.assertEqual(f(pw, "root:*:1\ngdm:!:1\nsam:!:1\n", never), "sam")
        self.assertIsNone(f(pw, "sam:!:1", never, False), "only while the welcome screens are written down as unfinished")
        for shadow, used in (("sam:$y$x:1", never), ("sam:!:1", always), ("sam:*:1", never), ("sam::1", never), ("", never),
                             ("sam:!$y$j9T$x:1", never), ("sam:!!:1", never), ("sam:!*:1", never)):   # locked on purpose
            self.assertIsNone(f(pw, shadow, used), shadow)
        self.assertIsNone(f(pw + "ann:x:1001:1001::/home/ann:/bin/sh\n", "sam:!:1\nann:!:1\n", never), "two are not one setup")
        self.assertIsNone(f("root:x:0:0::/root:/bin/bash\n", "root:!:1", never))

    @unittest.skipUnless(LINUX, "Linux")
    def test_the_setup_is_written_down_and_closed(self):
        accounts = module(LIB / "troll-accounts.py")
        with tempfile.TemporaryDirectory() as t:
            home, rows, gone = Path(t, "troll-os"), [], []
            accounts.troll_owner.now = lambda: list(rows)
            accounts.subprocess = type("S", (), {"run": staticmethod(lambda argv, check: gone.append(argv))})
            accounts.main(home)
            self.assertTrue((home / "setup-open").exists(), "nobody yet: the welcome screens are due")
            rows[:] = [("sam", 1000, t + "/none", "!")]
            accounts.main(home)
            self.assertEqual((gone, (home / "setup-open").exists()), ([["userdel", "sam"]], True))
            rows[:] = [("sam", 1000, t + "/none", "$y$x")]
            accounts.main(home)
            self.assertFalse((home / "setup-open").exists())
            rows[:] = [("sam", 1000, t + "/none", "!")]
            accounts.main(home)
            self.assertEqual(len(gone), 1, "an account that was finished once is never removed")
            accounts.troll_owner.write(home / "owner.json", '{"name": "sam", "uid": 1000}')
            (home / "setup-open").touch()
            accounts.main(home)
            self.assertEqual((len(gone), (home / "setup-open").exists()), (1, False))

    @unittest.skipUnless(LINUX, "bash")
    def test_real_image_has_nobody_in_it(self):
        text = (HERE / "builder.sh").read_text("utf8")
        body = "\n".join(re.search(rf"(?ms)^{f}\(\) \{{.*?^\}}", text)[0] for f in ("nobody_yet", "nothing", "no_update_key", "no_private_key"))
        self.assertRegex(text, r"(?s)if \[ -f /payload/proof \]; then\n.{0,500}else\n  nobody_yet /t > /tmp/log\nfi")
        with tempfile.TemporaryDirectory() as t:
            def check(passwd="", shadow="", gdm="", tools=False, lost="", extra="", call="nobody_yet"):
                for d in ("etc", "usr", "var", "root"):
                    shutil.rmtree(f"{t}/{d}", True)
                for d in ("etc/gdm3", "etc/rauc", "usr/libexec/hexgenie", "usr/lib/hexgenie", "var/lib", "root"):
                    os.makedirs(f"{t}/{d}")
                shutil.copy(OVERLAY / "etc/rauc/system.conf", t + "/etc/rauc")
                Path(t, "etc/passwd").write_text("root:x:0:0::/root:/bin/bash\nnobody:x:65534:1::/:/bin/false\n" + passwd)
                Path(t, "etc/shadow").write_text("root:*:1::::::\ngdm:!*:1::::::\n" + shadow)
                Path(t, "etc/gdm3/daemon.conf").write_text((OVERLAY / "etc/gdm3/daemon.conf").read_text("utf8") + gdm)
                if tools:
                    os.makedirs(t + "/usr/libexec/hexgenie/test")
                if extra:
                    Path(t, extra[0]).write_text(extra[1])
                if lost:
                    shutil.rmtree(Path(t, lost)) if Path(t, lost).is_dir() else os.unlink(Path(t, lost))
                return subprocess.run(["bash", "-euo", "pipefail", "-c", body + f'\n{call} "$1"', "x", t],
                                      capture_output=True, text=True)
            self.assertEqual(check().returncode, 0, check().stdout)
            for bad, words in ((dict(passwd="trolltest:x:1000:1000::/h:/bin/sh\n"), "account is in"),
                               (dict(shadow="sam:$y$j:1::::::\n"), "password"), (dict(shadow="sam::1::::::\n"), "password"),
                               (dict(gdm="AutomaticLoginEnable = true\n"), "automatically"),
                               (dict(gdm="AutomaticLogin=trolltest\n"), "automatically"), (dict(tools=True), "test tools"),
                               # What cannot be read is not clean.
                               (dict(lost="etc/passwd"), "could not be read"), (dict(lost="etc/shadow"), "could not be read"),
                               (dict(lost="etc/gdm3"), "search ended with 2"), (dict(lost="usr/libexec"), "test tools")):
                r = check(**bad)
                self.assertNotEqual(r.returncode, 0, bad)
                self.assertIn(words, r.stdout)
            key, cert = ("-----BEGIN %s-----\nx\n" % w for w in ("EC PRIVATE KEY", "CERTIFICATE"))
            for call, bads in (("no_private_key", (dict(extra=("var/lib/k", key)), dict(lost="root"))),
                               ("no_update_key", (dict(extra=("etc/rauc/keyring.pem", cert)), dict(lost="etc/rauc"),
                                                  dict(extra=("etc/rauc/more.conf", "[keyring]\npath=/x\n"))))):
                self.assertEqual(check(call=call).returncode, 0, check(call=call).stdout)
                for bad in bads:
                    self.assertNotEqual(check(call=call, **bad).returncode, 0, (call, bad))
        self.assertIn("\nno_private_key /t > /tmp/log 2>&1\n", text)
        self.assertIn("\nno_update_key /t > /tmp/log\n", text)
        self.assertNotIn("certs", text + (HERE / "build.py").read_text("utf8"), "no test certificate goes into any image")

    @unittest.skipUnless(LINUX, "bash")
    def test_no_service_is_off_without_a_decision(self):
        """28 Dec 2026: printing was installed and never started, because nothing had switched it on."""
        text = (HERE / "builder.sh").read_text("utf8")
        body = re.search(r'(?ms)^LEFT_OFF=".*?^services_decided\(\) \{.*?^\}', text)[0]
        self.assertRegex(text, r"(?s)systemctl enable NetworkManager.*\nservices_decided /t > /tmp/log\n")
        on = re.search(r'MUST_BE_ON="(.*?)"', body, re.S)[1].split()
        with tempfile.TemporaryDirectory() as t:
            etc, wants = Path(t, "etc/systemd/system"), Path(t, "var/lib/systemd/deb-systemd-helper-enabled")
            def check(change=lambda: None):
                shutil.rmtree(t + "/etc", True); shutil.rmtree(t + "/var", True)
                (etc / "x.wants").mkdir(parents=True); wants.mkdir(parents=True)
                for u in on:
                    (etc / "x.wants" / u).symlink_to("/usr/lib/systemd/system/" + u)
                for u in ("cups.socket", "cups.service", "udisks2.service", "off.service", "NetworkManager-dispatcher.service"):
                    (wants / (u + ".dsh-also")).touch()
                (etc / "off.service").symlink_to("/dev/null")
                (etc / "x.wants/NetworkManager-dispatcher.service").rename(etc / "dbus-org.nm-dispatcher.service")
                change()
                r = subprocess.run(["bash", "-euo", "pipefail", "-c", body + '\nservices_decided "$1"', "x", t], capture_output=True, text=True)
                return r.returncode, r.stdout
            self.assertEqual(check(), (0, ""))
            for change, words in ((lambda: (etc / "x.wants/cups.socket").unlink(), "cups.socket: its package wants"),
                                  (lambda: (etc / "x.wants/troll-door.path").unlink(), "troll-door.path is not"),
                                  (lambda: (etc / "troll-door.path").symlink_to("/dev/null"), "troll-door.path is not"),
                                  (lambda: (wants / "new.service.dsh-also").touch(), "new.service: its package wants"),
                                  (lambda: shutil.rmtree(wants), "could not be read")):
                code, said = check(change)
                self.assertNotEqual(code, 0)
                self.assertIn(words, said)

    def test_every_program_can_be_read_by_python(self):
        """One byte in a Windows encoding once kept the whole proof from starting."""
        for f in [*HERE.rglob("*.py"), *(HERE.parent / "rootfs_overlay").rglob("*.py")]:
            compile(f.read_bytes(), str(f), "exec")

    def test_only_reviewed_inputs_are_built(self):
        import build
        with tempfile.TemporaryDirectory() as t, mock.patch.multiple(build, BUILDER8=Path(t), MODULES=Path(t)), \
                mock.patch.multiple(build.payload_packager, GENESIS_HTML=Path(t, "HexGenieOS.html"), git_head=lambda root: "c0"):
            for name in ("vmlinuz", "root.cpio.gz", "modules.json", "HexGenieOS.html"):
                Path(t, name).write_text(name)
            want = {n: hashlib.sha256(n.encode()).hexdigest() for n in ("vmlinuz", "root.cpio.gz", "modules.json", "HexGenieOS.html")}
            build.inputs({"inputs": {**want, "hive-ai": "c0"}})
            for bad in ({**want, "hive-ai": "c1"}, want, *({**want, "hive-ai": "c0", n: "0" * 64} for n in want)):
                with self.assertRaises(ValueError):
                    build.inputs({"inputs": bad})
        self.assertEqual(build.pins.load()["inputs"], build.pins.INPUTS)

    def test_only_committed_files_are_built(self):
        import build
        for status, ignored, good in (("", "", True), (" M real_os/builder.sh\n", "", False), ("?? overlay/x\n", "", False), ("", "overlay/x.pyc\n", False)):
            said = {"status": status, "ls-files": ignored, "rev-parse": "c0"}
            with mock.patch.object(build.payload_packager, "git", lambda root, verb, *a: said[verb].encode()):
                if good:
                    self.assertEqual(build.committed(), "c0")
                else:
                    with self.assertRaisesRegex(ValueError, "not committed"):
                        build.committed()

    def test_wiring(self):
        text = (HERE / "builder.sh").read_text("utf8")
        self.assertIn("touch /mnt/first-start", text)
        self.assertIn("FIRST=TROLL_TEST_ONLY", text)
        self.assertIn("-c1:$FIRST", text)
        self.assertRegex(text, r"systemctl enable [^\n]*(\\\n[^\n]*)*troll-accounts\.service troll-spare\.service")
        names = {p["name"] for p in json.loads((HERE / "real-os.lock.json").read_text())["packages"]}
        self.assertLessEqual({"cryptsetup", "cryptsetup-bin", "cryptsetup-initramfs", "dmsetup", "e2fsprogs", "gdisk",
                              "grub-common", "gnome-initial-setup", "gdm3", "accountsservice"}, names)


@unittest.skipUnless(shutil.which("sh"), "needs a shell")
class Choice(unittest.TestCase):
    """The shipped menu's own lines, which a shell reads the same way once "set X=" is written "X="."""

    def choose(self, **env):
        text = (OVERLAY / "boot/grub/grub.cfg").read_text("utf8")
        part = text[text.index('set ORDER="A B"'):text.index("# Always the disk")]
        part = re.sub(r"(?m)^(\s*|.*then )set ", r"\1", part)
        part = re.sub(r"(?m)^load_env.*$", "; ".join(f"{k}={v}" for k, v in env.items()) or ":", part).replace("save_env", ": ")
        out = subprocess.run(["sh", "-euc", part.replace("then unset fallback", "then fallback=") + '\necho "$default ${fallback-} $A_TRY$B_TRY$HX_GFX_A$HX_GFX_B$HX_NEXT"'],
                             capture_output=True, text=True, check=True).stdout.splitlines()[-1]
        return out.replace("  ", " none ").split()

    def test_which_copy_starts(self):
        slots = lambda a_ok, a_try, b_ok, b_try: dict(A_OK=a_ok, A_TRY=a_try, B_OK=b_ok, B_TRY=b_try)
        for env, want in ((slots(1, 0, 0, 0), ["0", "10"]), (slots(1, 0, 1, 0), ["0", "1", "10"]), (slots(1, 1, 1, 0), ["1", "0", "11"]),
                          (slots(1, 1, 1, 1), ["0", "1", "00"]), (slots(1, 1, 0, 0), ["0", "00"]), (slots(1, 1, 0, 1), ["0", "00"]),
                          (slots(0, 0, 1, 1), ["1", "00"]),   # A is being refilled and B was tried: never the half-written A
                          (slots(0, 1, 1, 1), ["1", "00"]), (slots(0, 0, 0, 0), ["stop", "00"]), (slots(0, 1, 0, 1), ["stop", "00"]), ({}, ["stop", "00"]),
                          # neither copy is good: whatever was asked for, nothing starts
                          (dict(slots(0, 0, 0, 0), HX_NEXT="safe"), ["stop", "00"]), (dict(slots(0, 1, 0, 0), HX_NEXT="rescue"), ["stop", "00rescue"]),
                          (dict(slots(1, 0, 1, 0), HX_NEXT="safe"), ["2", "1", "00"]),        # asked for once: not a failed start
                          (dict(slots(1, 1, 1, 0), HX_NEXT="safe"), ["3", "0", "10"]),
                          (dict(slots(1, 0, 1, 0), HX_NEXT="rescue"), ["rescue", "1", "10"]),   # its own entry takes the count back
                          (dict(slots(1, 0, 1, 0), HX_GFX_A="basic"), ["0", "1", "10basic"]),
                          # the last start of the only copy: with a picture, and hanging before there was one
                          (dict(slots(1, 1, 0, 0), HX_DRAWN=1), ["0", "00"]), (dict(slots(1, 1, 0, 0), HX_DRAWN=0), ["0", "00basicbasic"]),
                          (dict(slots(1, 1, 1, 0), HX_DRAWN=0), ["1", "0", "11"])):
            self.assertEqual([w for w in self.choose(**env) if w != "none"], want, env)


@unittest.skipUnless(LINUX, "needs Linux")
class Ladder(unittest.TestCase):
    """Start after start: the shipped menu's own lines, and the shipped decision about the picture (troll-graphics.py)."""
    KEYS = "ORDER A_OK B_OK A_TRY B_TRY HX_GFX_A HX_GFX_B HX_NEXT HX_DRAWN HX_EARLY HX_TRIED".split()
    ONE, TWO = dict(ORDER="A B", A_OK="1"), dict(ORDER="A B", A_OK="1", B_OK="1")
    # How a start can end. early: hang, crash or cut before the desktop was due. due: the same after that. dark: it runs and shows nothing.
    BAD = ("early", "due", "dark")
    known = {}

    @classmethod
    def setUpClass(cls):
        cls.graphics = module(LIB / "troll-graphics.py")
        text = (OVERLAY / "boot/grub/grub.cfg").read_text("utf8")
        part = text[text.index('set ORDER="A B"'):text.index("# Always the disk")]
        part = re.sub(r"(?m)^(\s*|.*then )set ", r"\1", part)
        cls.menu = re.sub(r"(?m)^load_env.*$", 'eval "$MEMORY"', part) + '\nfor k in $KEYS; do eval "echo \\"$k=\\${$k-}\\""; done; echo "$default ${hxdark-}"'

    def grub(self, env, saves=True):
        """(what starts, whether the rescue screen says why, the memory afterwards)"""
        at = (tuple(sorted(env.items())), saves)
        if at not in self.known:
            p = subprocess.run(["sh", "-uc", self.menu.replace("save_env", ": " if saves else "false")], capture_output=True, text=True, check=True,
                               env={"PATH": os.environ["PATH"], "KEYS": " ".join(self.KEYS), "MEMORY": "; ".join(f"{k}='{v}'" for k, v in env.items())})
            rows = p.stdout.splitlines()
            new = {k: v for k, _, v in (r.partition("=") for r in rows[-len(self.KEYS) - 1:-1])}
            self.known[at] = rows[-1].split()[0], "troll.dark" in rows[-1], new if saves else dict(env)
        what, dark, new = self.known[at]
        return what, dark, dict(new)

    def start(self, env, end, saves=True):
        """One start that ends like this: (what started, the memory afterwards)."""
        what, _, new = self.grub(env, saves)
        slot = "B" if what in ("1", "3") else "A"
        if what == "rescue":
            new.update({f"{slot}_TRY": "0"}, HX_DRAWN="", HX_EARLY="", HX_TRIED="")          # its own menu entry does that
        elif what != "stop" and end != "question":                                          # question: before the storage was open
            new["HX_DRAWN"] = {"early": "early", "due": "0"}.get(end, "0")
            if end in ("dark", "drew"):
                basic = what in "01" and new["HX_GFX_" + slot] == "basic"
                changes, _, again = self.graphics.decide(slot, end == "drew", basic, True, True, False, False, False, *[True] * (what in "23"))
                new.update(c.split("=", 1) for c in changes)
                self.assertTrue(again or end == "drew")
                if end == "drew" and what in "01":
                    new[slot + "_TRY"] = "0"                                                # the start check approves it
        return what, new

    def way(self, env, *ends):
        went = []
        for end in ends:
            what, env = self.start(env, end)
            went.append(what + ("b" if what in "01" and env[f"HX_GFX_{'AB'[int(what)]}"] == "basic" and end != "dark" else ""))
        return went, env

    def test_one_step_down_each_time_and_then_it_waits(self):
        for end in ("dark", "due"):
            went, env = self.way(self.ONE, *[end] * 4)
            self.assertEqual([w[0] for w in went], ["0", "0", "2", "r"], end)
        self.assertEqual(self.grub(self.way(self.ONE, *["dark"] * 3)[1])[:2], ("rescue", True), "and the rescue screen says why")
        self.assertEqual(self.grub(dict(self.ONE, HX_NEXT="rescue"))[:2], ("rescue", False), "asked for something else: no word about the screen")

    def test_every_order_of_faults_ends_at_the_rescue_screen(self):
        """From every memory that any order of cuts, faults, pictures and wishes can leave: whatever goes wrong next, start after start,
        the rescue screen comes. So there is no circle."""
        for first in (self.ONE, self.TWO):
            seen, todo = {}, [{**dict.fromkeys(self.KEYS, ""), "B_OK": "0", "A_TRY": "0", "B_TRY": "0", **first}]
            while todo:
                env = todo.pop()
                key = tuple(sorted(env.items()))
                if key in seen:
                    continue
                seen[key] = nxt = {}
                for end in (*self.BAD, "drew", "question"):
                    nxt[end] = self.start(env, end)
                    todo.append(nxt[end][1])
                todo += [{**env, "HX_NEXT": "safe"}, {**env, "HX_GFX_A": "basic"}, {**env, "HX_GFX_A": ""}]           # the person's own choices
            longest = {}
            def steps(key, path=()):
                self.assertNotIn(key, path, "a circle")
                if key not in longest:
                    longest[key] = max(1 if what == "rescue" else 1 + steps(tuple(sorted(new.items())), (*path, key))
                                       for what, new in (seen[key][end] for end in self.BAD))
                return longest[key]
            worst = max(steps(k) for k in seen)
            print(f"{len(seen)} memories, at most {worst} starts to the rescue screen", file=sys.stderr)
            self.assertGreater(len(seen), 50)
            self.assertLessEqual(worst, 9)

    def test_a_cut_before_the_desktop_was_due_is_no_fault_of_the_screen(self):
        went, env = self.way(self.ONE, *["question"] * 5, "drew")
        self.assertEqual((set(went), env["HX_GFX_A"], env["HX_GFX_B"]), ({"0"}, "", ""), "first setup, cut again and again")
        self.assertEqual(self.way(self.ONE, "early", "drew", "early", "drew", "early", "drew")[1]["HX_GFX_A"], "", "one cut now and then")
        self.assertEqual(self.way(self.ONE, "early", "question", "question")[1]["HX_GFX_A"], "")
        self.assertEqual(self.way(self.ONE, "early", "early", "drew")[1]["HX_GFX_A"], "basic", "a driver that hangs the start twice")
        self.assertEqual(self.way(self.ONE, "due", "drew")[1]["HX_GFX_A"], "basic", "and one that hangs when the desktop starts")

    def test_two_real_power_cuts_and_the_way_back(self):
        went, env = self.way(self.ONE, "early", "early", "drew")
        self.assertEqual((went, env["HX_GFX_A"]), (["0", "0", "0b"], "basic"))
        page = module(LIB / "troll-safety.py")
        def write(*pairs): env.update(p.split("=", 1) for p in pairs)
        with mock.patch.multiple(page.safe, set_grub_env=write, slot=lambda: "A", notice=lambda *a: None):
            page.graphics_card(None, None)                                                   # "Try the graphics card again"
        went, env = self.way(env, "drew", "drew")
        self.assertEqual((went, env["HX_GFX_A"], env["HX_EARLY"]), (["0", "0"], "", ""))

    def test_a_memory_that_cannot_be_written(self):
        for end in self.BAD:
            what, env = self.start(self.ONE, end)
            self.assertEqual(self.grub(env, saves=False)[:2], ("rescue", True), end)
        for env in (self.ONE, dict(self.ONE, HX_DRAWN="1")):
            self.assertEqual(self.grub(env, saves=False)[0], "0", "a PC that worked still starts")
        self.assertEqual(self.grub({}, saves=False)[0], "stop")

    def test_it_all_fits(self):
        full = dict(ORDER="A B", HX_NEXT="rescue", HX_GFX_A="basic", HX_GFX_B="basic", HX_DRAWN="early", HX_TRIED="Abasic",
                    HX_KVER_A="6.12.121+deb13-amd64" * 2, HX_KVER_B="6.12.121+deb13-amd64" * 2, **dict.fromkeys(("A_OK", "B_OK", "A_TRY", "B_TRY", "HX_EARLY"), "1"))
        self.assertLess(sum(len(k) + len(v) + 2 for k, v in full.items()) + 80, 1024)


@unittest.skipUnless(LINUX and TOOLS, "needs HX_INSTALL_TOOLS")
class Menu(unittest.TestCase):
    def test_grub_reads_the_menu(self):
        cfg = OVERLAY / "boot/grub/grub.cfg"
        r = subprocess.run([TOOLS + "/run-debian", "grub-script-check", str(cfg)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(cfg.read_text(), r'"\$default" = "0" -a "\$B_OK" = "1" \]; then set fallback=1')
        self.assertRegex(cfg.read_text(), r'"\$default" = "1" -a "\$A_OK" = "1" \]; then set fallback=0')

    def test_with_no_good_copy_nothing_on_the_menu_starts_one(self):
        text = (OVERLAY / "boot/grub/grub.cfg").read_text("utf8")
        stop, rest = re.fullmatch(r'(?s).*\nif \[ "\$default" = "stop" \]; then\n(#.*?)\nelse\n(menuentry "Troll OS slot A".*)\nfi\n', text).groups()
        self.assertEqual(len(re.findall("(?m)^menuentry ", stop)), 3)
        self.assertNotRegex(stop, r"(?m)^\s*(linux|initrd|chainloader|configfile|source|boot)\b")
        self.assertIn("USB drive", stop); self.assertIn("--id stop {", stop)
        self.assertIn('if [ "$default" = "stop" ]; then set timeout=-1; fi', text)
        self.assertEqual(len(re.findall("(?m)^menuentry ", rest)), len(re.findall("(?m)^menuentry ", text)) - 3, "every other line is behind the else")

    def test_the_kernel_is_told_this_drives_own_ids(self):
        text = (OVERLAY / "boot/grub/grub.cfg").read_text("utf8")
        linux = re.findall(r"(?m)^    linux .*$", text)
        self.assertEqual(len(linux), 6)
        self.assertEqual(sum("$HX_BASIC" in row for row in linux), 2)
        rescue = re.findall(r"(?m)^        linux .*troll\.rescue systemd\.unit=troll-rescue\.target$", text)
        self.assertEqual(len(rescue), 2)
        self.assertEqual(len(re.findall(r"(?m)^menuentry .* --id rescue \{$", text)), 1)
        linux += rescue
        for row in linux:
            slot, hx = ("A", "3 root=PARTUUID=$hxa ") if "rauc.slot=A" in row else ("B", "4 root=PARTUUID=$hxb ")
            self.assertIn("rauc.slot=" + slot, row)
            self.assertIn(hx.split()[1], row)
            self.assertIn(f"gpt{hx[0]})/boot/vmlinuz", row)
        self.assertNotRegex(re.sub("(?m)^ *#.*", "", text), "PARTLABEL|--fs-uuid|--label")
        self.assertNotIn("search ", re.search(r"(?m)^  printf 'regexp.*$", (HERE / "builder.sh").read_text("utf8"))[0])

    @unittest.skipUnless(Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe").exists() and
                         Path("/home/hexgenie/hx-probe/root/usr/bin/qemu-io").exists(), "needs WSL and qemu-img")
    def test_pretend_drive_is_laid_out_by_the_installer(self):
        import build
        with tempfile.TemporaryDirectory(dir=Path.home()) as t:
            raw = Path(t, "os.raw")
            raw.write_bytes(image())
            target = build.installed(48 * MIB, raw, Path(t))
            build.qemu_tool("qemu-img", "convert", "-O", "raw", target, t + "/flat.raw")
            flat = Path(t, "flat.raw").read_bytes()
            self.assertEqual(table(flat)["HEXGENIE_STATE"], (6 * 2048, 47 * 2048 - 1))
            self.assertTrue(flat[MIB:8 * MIB] == raw.read_bytes()[MIB:8 * MIB])
            r = subprocess.run(["/usr/sbin/sgdisk", "-v", t + "/flat.raw"], capture_output=True, text=True)
            self.assertIn("No problems found", r.stdout)


class Verdict(unittest.TestCase):
    """Every virtual PC check must be able to fail."""

    def setUp(self):
        import build
        self.b = build
        from test_troll_home import Verdict as Home
        good = lambda slot="A": {"pass": True, "slot": slot}
        slots = [0, "ro rauc.slot=A\nORDER=A B\nA_OK=1\nB_OK=1\nA_TRY=0\nB_TRY=0\nsuccess"]
        size = 500 * 10**9
        run = lambda **m: {**dict(timed_out=False, cut=False, colours=900, first=[], health=good(), spare={"pass": True},
                                  broke=None, proof=None), **m}
        setup = ["choose", "new_passphrase", "again", "formatting", "ready"]
        proof = lambda kept: {"update": Home().update(kept), "kept_from_last_start": kept, "slots": slots,
                              "storage": [0, f"troll-state crypt ext4 /state\n{int(size * .85)}\ncrypto_LUKS"]}
        self.usb = [run(first=setup, proof=proof(False)),
                    run(first=["passphrase", "wrong", "passphrase"], proof=proof(True), broke=[0, ""]),
                    run(health={"pass": False, "slot": "A"}), run(health=good("B"), proof=proof(True))]
        self.cut = [run(first=setup[:4], cut=True, health=None, spare=None), run(first=setup, cut=True, spare=None),
                    run(first=["passphrase"], proof=proof(True))]
        self.usb_check = lambda r, same=True: build.usb_checks(r, size, same)
        self.cut_check = build.cut_checks

    def broken(self, check, runs, breaks, elsewhere=()):
        self.assertEqual([k for k, v in check(copy.deepcopy(runs), True).items() if not v], [])
        for name, spoil in breaks.items():
            r = copy.deepcopy(runs)
            spoil(r)
            self.assertFalse(check(r, True)[name], name)
        self.assertEqual(set(breaks) | {"windows_drive_unchanged", *elsewhere}, set(check(runs, True)))
        self.assertFalse(check(runs, False)["windows_drive_unchanged"])

    def test_usb(self):
        self.broken(self.usb_check, self.usb, {
            "asked_before_anything_was_saved": lambda r: r[0].update(first=[]),
            "healthy_from_usb": lambda r: r[1].update(health=None),
            "files_are_locked": lambda r: r[0]["proof"].update(storage=[0, "sda5 part ext4 /state"]),
            "storage_fills_the_drive": lambda r: r[0]["proof"].update(storage=[0, "crypt 21474836480 crypto_LUKS"]),
            "second_slot_filled": lambda r: r[0].update(spare=None),
            "wrong_passphrase_opens_nothing": lambda r: r[1].update(first=["passphrase"]),
            "files_kept": lambda r: r[3]["proof"].update(kept_from_last_start=False),
            "slot_a_broken": lambda r: r[2].update(health={"pass": True, "slot": "A"}),
            "restarted_by_itself": lambda r: r[2].update(timed_out=True),
            "slot_b_started": lambda r: r[3].update(health={"pass": True, "slot": "A"})}, self.b.update_checks([]))
        self.usb[3]["proof"]["update"]["tuning"]["paused_at_start"] = False
        self.assertFalse(self.usb_check(self.usb)["tuning_setting_kept"], "the other slot must find it too")

    def test_power_cut(self):
        self.broken(self.cut_check, self.cut, {
            "cut_while_making_storage": lambda r: r[0].update(first=["choose", "ready"]),
            "asked_again_and_finished": lambda r: r[1].update(first=["passphrase"]),
            "cut_while_filling_slot": lambda r: r[1].update(spare={"pass": True}),
            "not_asked_a_third_time": lambda r: r[2].update(first=["choose"]),
            "healthy_after_both_cuts": lambda r: r[2].update(spare=None)})

    def test_two_drives(self):
        def proof(no, marks):
            return {"slots": [0, "A_OK=1 B_OK=1 A_TRY=0 B_TRY=0 success"], "marks": marks, "drives": {
                **{k: [no] for k in ("root", "boot", "state", "home", "slot_a", "slot_b")},
                "attached": ["TROLLUSB usb", "TROLLNVME nvme"], "copies": ["/dev/sda5", "/dev/nvme0n1p5"]}}
        run = lambda no, marks, first, **spare: {**self.usb[3], "first": first, "health": {"pass": True, "slot": "A"},
                                                 "spare": {"pass": True, **spare}, "proof": proof(no, marks)}
        runs = [run("TROLLUSB", [], ["choose", "ready"]), run("TROLLNVME", [], ["choose", "ready"]),
                run("TROLLUSB", ["TROLLUSB"], [], already=True), run("TROLLNVME", ["TROLLNVME"], [], already=True)]
        self.broken(lambda r, same: self.b.two_drives_checks(r, [True] * 4, same), runs, {
            "both_drives_attached": lambda r: r[1]["proof"]["drives"].update(attached=["TROLLNVME nvme"]),
            "same_names_on_both": lambda r: r[0]["proof"]["drives"].update(copies=["/dev/sda5"]),
            "everything_from_the_drive_it_started_on": lambda r: r[2]["proof"]["drives"].update(boot=["TROLLNVME"]),
            "healthy": lambda r: r[3].update(health=None),
            "each_asks_its_own_first_question": lambda r: r[1].update(first=[]),
            "each_keeps_its_own_files": lambda r: r[3]["proof"].update(marks=["TROLLUSB"]),
            "each_fills_its_own_second_slot": lambda r: r[1].update(spare=None)}, ["other_drive_never_written"])
        self.assertFalse(self.b.two_drives_checks(runs, [True, True, False, True], True)["other_drive_never_written"])

    def test_slots(self):
        slots = [0, "A_OK=1 B_OK=1 A_TRY=0 B_TRY=0 success"]
        b = {"pass": True, "slot": "B"}
        base = {**self.usb[3], "spare": None, "broke": None, "grub": "A_OK=0 A_TRY=0 B_OK=1 B_TRY=1 default=1"}
        runs = [{**base, "health": {"pass": True, "slot": "A"}, "spare": {"pass": True}, "broke": [0, ""], "proof": {"slots": slots}},
                {**base, "health": b, "cut": True}, {**base, "health": None, "cut": True},
                {**base, "health": b, "grub": "A_OK=0 A_TRY=0 B_OK=1 B_TRY=0 default=1", "spare": {"pass": True, "from": "B"},
                 "proof": {"slots": slots, "kept_from_last_start": True}}]
        self.broken(self.b.slots_checks, runs, {
            "slot_a_broken": lambda r: r[0].update(broke=None),
            "cut_while_b_repairs_a": lambda r: r[1].update(spare={"pass": True}),
            "cut_before_b_is_approved_again": lambda r: r[2].update(health=b),
            "b_is_tried_again_not_a": lambda r: r[3].update(grub="A_OK=0 A_TRY=0 B_OK=1 B_TRY=0 default=0"),
            "a_is_repaired_in_the_end": lambda r: r[3].update(spare={"pass": True, "already": True}),
            "files_kept": lambda r: r[3]["proof"].update(kept_from_last_start=False)})

    def test_welcome(self):
        r = {**self.usb[0], "proof": None}
        self.assertTrue(all(self.b.welcome_checks(r, True).values()))
        for bad in (dict(health=None), dict(colours=1), dict(proof={}), dict(spare=None)):
            self.assertFalse(all(self.b.welcome_checks({**r, **bad}, True).values()), bad)


if __name__ == "__main__":
    unittest.main()
