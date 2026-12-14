"""Windows-only W10 builder checks. Keep trial proofs and synthetic faults in this packet."""
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import secrets
import stat
import sys
import time
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
if (sys.platform != "win32" or not sys.flags.isolated or not sys.dont_write_bytecode
        or Path.cwd() != ROOT or Path(__file__).absolute().parents[2] != ROOT):
    raise SystemExit("Use python -IB at the W10 checkout root")
sys.path[:0] = [str(ROOT), str(ROOT / "scaffold/runner")]  # process owner imports run_workorder
from tools import provision_syft as s


def approval():
    trial = s.PACKET / ("trial-" + secrets.token_hex(8))
    return s.Grant("HX-W10", "stage_syft_offline", trial / "install", s.INPUT_DIGEST,
                   time.time_ns() + 60_000_000_000)


def fallback():
    with s._locked(s.FALLBACK) as binary:
        return hashlib.file_digest(binary, "sha256").hexdigest()


class Real(unittest.TestCase):
    def test_install_scan_undo(self):
        grant = approval()
        trial = grant.destination.parent
        self.assertEqual(fallback(), s.BINARY_SHA)
        original = s.processes.owned_run

        def observe(argv, cwd, env, prompt, out, err, seconds, guard):
            self.assertEqual(cwd, trial)
            self.assertEqual(argv, [str(grant.destination / "syft.exe"), "scan", "dir:manifests",
                                    "--config", str(trial / "syft.yaml"), "--override-default-catalogers",
                                    "python-package-cataloger", "--select-catalogers=-file", "-q", "-o", "syft-json"])
            self.assertEqual((seconds, prompt), (20, ""))
            self.assertEqual(env, s._environment(trial / "profile"))
            for name, digest in s.INSTALL.items():
                path = grant.destination / name
                with path.open("rb") as f:
                    self.assertEqual(hashlib.file_digest(f, "sha256").hexdigest(), digest)
                with self.assertRaises(PermissionError), path.open("r+b"):
                    self.fail("write handle allowed")
            return original(argv, cwd, env, prompt, out, err, seconds, guard)

        with patch.object(s.processes, "owned_run", side_effect=observe) as owner:
            result = s.provision(grant)
            print(json.dumps(result), flush=True)
            self.assertFalse(grant.destination.exists())
            self.assertEqual(fallback(), s.BINARY_SHA)
            raw = (trial / "sbom.json").read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), result["run"]["stdout"]["sha256"])
            report = json.loads(raw)
            self.assertEqual(report["descriptor"]["version"], "1.57.2")
            rows = sorted(p["name"] + "==" + p["version"] for p in report["artifacts"])
            self.assertEqual(rows, ["dbos==3.7.0", "psutil==7.2.2", "uvicorn==0.56.0", "websockets==15.0.1"])
            with self.assertRaises(FileExistsError):
                s.provision(grant)
            owner.assert_called_once()
            self.assertEqual((trial / "sbom.json").read_bytes(), raw)


class Contract(unittest.TestCase):
    def test_bad_digest_tampered_archive_and_fallback_before_zip_parse(self):
        locked = s._locked
        for changed in (s.ROOT / "pins.yaml", s.PACKET / "s9-syft-pin.json",
                        s.ROOT / "requirements.lock", s.ARCHIVE, s.FALLBACK):
            grant = approval()

            @contextmanager
            def source(path):
                with locked(path) as original:
                    if path == changed:
                        yield io.BytesIO(original.read(4096) + b"tamper")
                    else:
                        yield original

            with (self.subTest(changed.name), patch.object(s, "_locked", source),
                  patch.object(s.zipfile, "ZipFile") as parse, patch.object(s.processes, "owned_run") as owner):
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    s.provision(grant)
                parse.assert_not_called()
                owner.assert_not_called()
                self.assertFalse(grant.destination.parent.exists())

    def test_member_contract(self):
        expected = {"syft.exe": {"bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}}
        for names, mode in ((["../syft.exe"], stat.S_IFREG), (["syft.exe", "extra"], stat.S_IFREG),
                            (["syft.exe", "syft.exe"], stat.S_IFREG), (["syft.exe"], stat.S_IFLNK),
                            (["syft.exe"], stat.S_IFREG)):
            with self.subTest(names=names, mode=mode), zipfile.ZipFile(io.BytesIO(), "w") as bundle:
                for name in set(names):
                    entry = zipfile.ZipInfo(name)
                    entry.external_attr = mode << 16
                    bundle.writestr(entry, b"x")
                if len(names) != len(set(names)):
                    bundle.filelist.append(entry)
                with self.assertRaises(ValueError):
                    s._members(bundle, expected)

    def test_installed_reference(self):
        with s._locked(s.PACKET / "s9-syft-reference.json") as source:
            raw = source.read(8192)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "e0676d14d038742337a155f81f334cb8fb1bc4b6ad563561573600ddf374cde9")
        data = json.loads(raw)
        observed = data["observation"]
        self.assertEqual((data["exit"], observed["descriptor"], observed["argv"][0]),
                         (0, "Syft 1.57.2", str(s.FALLBACK)))
        self.assertEqual(observed["packages"], list(s.ROWS))
        self.assertEqual(observed["argv"][5:], list(s.FLAGS))
        self.assertEqual(observed["config_sha256"], hashlib.sha256(s.CONFIG).hexdigest())
        self.assertEqual(fallback(), s.BINARY_SHA)

    def test_short_write_undo_then_recheck_fallback(self):
        grant = approval()
        original = s._copy

        def fault(source, out, authority):
            if Path(out.name).name == "syft.exe":
                self.assertTrue((grant.destination / "LICENSE").is_file())
                out.write(source.read(4096))
                raise OSError("injected short write")
            original(source, out, authority)

        with patch.object(s, "_copy", fault), patch.object(s.processes, "owned_run") as owner:
            with self.assertRaisesRegex(OSError, "injected short write"):
                s.provision(grant)
            self.assertFalse(grant.destination.exists())
            self.assertEqual(fallback(), s.BINARY_SHA)
            owner.assert_not_called()
        print("partial rollback confirmed", grant.destination, "fallback", fallback(), flush=True)

    def test_refuse_foreign_files_and_changed_staged_binary(self):
        grant = approval()
        original = s._copy
        foreign = grant.destination / "foreign.txt"

        def drift(source, out, authority):
            if Path(out.name).name == "syft.exe":
                with foreign.open("xb") as other:
                    other.write(b"leave me")
                out.write(b"synthetic wrong binary")
            else:
                original(source, out, authority)

        with patch.object(s, "_copy", drift), patch.object(s.processes, "owned_run") as owner:
            with self.assertRaisesRegex(RuntimeError, "rollback unconfirmed") as failure:
                s.provision(grant)
            self.assertIn("digest mismatch", str(failure.exception.__context__))
            owner.assert_not_called()
            self.assertEqual(foreign.read_bytes(), b"leave me")
            self.assertEqual((grant.destination / "syft.exe").read_bytes(), b"synthetic wrong binary")
            self.assertFalse((grant.destination / "LICENSE").exists())
            self.assertEqual(fallback(), s.BINARY_SHA)
        print("synthetic conflict preserved", grant.destination, flush=True)


class Security(unittest.TestCase):
    def test_grant_limits_revocation_stop_and_exclusion(self):
        grant = approval()
        destination = grant.destination
        other = [None, object(), replace(grant, operation="stage_receipt"),
                 replace(grant, work_id="HX-W11"), replace(grant, input_digest="0" * 64),
                 replace(grant, vault_ref="vault:stage:1"), replace(grant, expires_ns=0),
                 replace(grant, expires_ns=time.time_ns() + 600_000_000_000),
                 replace(grant, destination=destination / ".." / "install"),
                 replace(grant, destination=destination.parent / "install:ads"),
                 replace(grant, destination=s.PACKET / "trial-1" / "install"),
                 replace(grant, destination=s.PACKET.parent / destination.parent.name / "install")]
        with patch.object(s.processes, "owned_run") as owner:
            for bad in other:
                with self.assertRaises(ValueError):
                    s.provision(bad)
            with patch.object(s, "STOP", s.PACKET / "s9-syft-pin.json"), self.assertRaises(InterruptedError):
                s.provision(grant)
            with s._slot(), self.assertRaises(BlockingIOError):
                s.provision(grant)
            grant.revoke()
            with self.assertRaises(ValueError):
                s.provision(grant)
            self.assertFalse(destination.parent.exists())
            owner.assert_not_called()

    def test_revocation_stops_real_child_and_undo(self):
        grant = approval()
        real = s.processes.owned_run
        stopped = []

        def interrupt(*args):
            poll = args[-1]

            def revoke_on_poll():
                grant.revoke()
                return poll()

            run = real(*args[:-1], revoke_on_poll)
            stopped.append(run["stop_reason"])
            print("revoked", json.dumps(run), flush=True)
            return run

        with patch.object(s.processes, "owned_run", interrupt), self.assertRaises(InterruptedError):
            s.provision(grant)
        self.assertEqual(stopped, ["EXPIRED_OR_REVOKED"])
        self.assertFalse(grant.destination.exists())

    def test_environment(self):
        profile = approval().destination.parent / "profile"
        with patch.object(s.os, "environ", {"SystemRoot": "C:\\Windows", "TOKEN": "synthetic",
                                            "HTTPS_PROXY": "synthetic", "SYFT_CONFIG": "external"}):
            env = s._environment(profile)
        self.assertEqual({name for name in env if env[name] == str(profile)},
                         set("USERPROFILE HOME APPDATA LOCALAPPDATA TEMP TMP XDG_CONFIG_HOME XDG_CACHE_HOME XDG_DATA_HOME".split()))
        self.assertEqual({k: v for k, v in env.items() if v != str(profile)},
                         dict(SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows", PATH=r"C:\Windows\System32",
                              DO_NOT_TRACK="1", SYFT_CHECK_FOR_APP_UPDATE="false", SYFT_JAVA_USE_NETWORK="false",
                              SYFT_GOLANG_SEARCH_REMOTE_LICENSES="false", SYFT_JAVASCRIPT_SEARCH_REMOTE_LICENSES="false",
                              SYFT_PYTHON_SEARCH_REMOTE_LICENSES="false"))
        with patch.object(s.os, "environ", {"SystemRoot": "wrong"}), self.assertRaises(ValueError):
            s._environment(profile)

    def test_changed_inputs_and_foreign_files_block_use(self):
        original = s._copy
        for name in ("syft.yaml", "manifests/requirements.txt", "manifests/extra", "profile/other"):
            grant = approval()
            path = grant.destination.parent / name

            def inject(source, out, authority):
                if Path(out.name).name == "LICENSE":
                    with path.open("ab") as f:
                        f.write(b"unexpected")
                original(source, out, authority)

            with (self.subTest(name=name), patch.object(s, "_copy", inject),
                  patch.object(s.processes, "owned_run") as owner):
                with self.assertRaises(ValueError):
                    s.provision(grant)
                owner.assert_not_called()
                self.assertTrue(path.read_bytes().endswith(b"unexpected"))
                self.assertFalse(grant.destination.exists())

    def test_fresh_directory_and_hardlink(self):
        grant = approval()
        trial = grant.destination.parent
        trial.mkdir()
        marker = trial / "marker"
        with marker.open("xb") as f:
            f.write(b"preserve")
        (trial / "alias").hardlink_to(marker)
        with self.assertRaises(ValueError), s._locked(marker):
            self.fail("hardlink allowed")
        with patch.object(s.processes, "owned_run") as owner, self.assertRaises(FileExistsError):
            s.provision(grant)
        owner.assert_not_called()
        self.assertEqual(marker.read_bytes(), b"preserve")
        self.assertFalse(grant.destination.exists())

    def test_output_limit(self):
        grant = approval()
        reasons = []

        def oversized(argv, cwd, env, prompt, out, err, seconds, guard):
            with out.open("xb") as f, err.open("xb"):
                f.write(b"x" * 65537)
            reasons.append(guard())
            return dict(exit_code=0, stop_reason=reasons[-1])

        with patch.object(s.processes, "owned_run", oversized), self.assertRaisesRegex(ValueError, "OUTPUT_LIMIT"):
            s.provision(grant)
        self.assertEqual(reasons, ["OUTPUT_LIMIT"])
        self.assertFalse(grant.destination.exists())

    def test_sbom_semantics_and_strict_json(self):
        catalogers = dict(requested=dict(default=[s.CATALOGER], removal=["file"]), used=[s.CATALOGER])
        settings = {name: {"search-remote-licenses": False} for name in ("golang", "javascript", "python")}
        settings["java-archive"] = {"use-network": False}
        location = dict(path="/requirements.txt", accessPath="/requirements.txt", annotations=dict(evidence="primary"))
        packages = [dict(name=name, version=version, type="python", foundBy=s.CATALOGER, locations=[location])
                    for name, version in (row.split("==") for row in s.ROWS)]
        data = dict(descriptor=dict(name="syft", version="1.57.2",
                                    configuration=dict(catalogers=catalogers, packages=settings)),
                    source=dict(name="manifests", type="directory", metadata=dict(path="manifests")),
                    files=[dict(location=dict(path="/requirements.txt"))], artifacts=packages)
        raw = json.dumps(data)
        self.assertEqual(s._verify_sbom(raw), list(s.ROWS))
        for needle, replacement in (('"version": "1.57.2"', '"version":"fake", "version":"1.57.2"'),
                                    ('"name": "dbos"', '"name":"evil","name":"dbos"'),
                                    ("1.57.2", "0"), ('"used": [', '"used": ["file",'),
                                    ('"removal": ["file"]', '"removal": []'), ("false", "true"),
                                    ("dbos", "other"), ("3.7.0", "3.7.1"), ('"type": "python"', '"type": "go"'),
                                    ('"foundBy": "', '"foundBy": "other'), ("manifests", "other"),
                                    ('"accessPath": "/requirements.txt"', '"accessPath":"../other"')):
            self.assertIn(needle, raw)
            with self.assertRaises(ValueError):
                s._verify_sbom(raw.replace(needle, replacement, 1))
        for invalid in ("NaN", "-Infinity", "Infinity", "1e9999"):
            with self.assertRaisesRegex(ValueError, "non-finite"):
                s._verify_sbom(raw.replace('"descriptor": {', '"descriptor": {"extra":[' + invalid + '],'))
        for changed in (packages[:-1], packages + [packages[0]], packages[:-1] + [packages[0]]):
            with self.assertRaises(ValueError):
                s._verify_sbom(json.dumps(dict(data, artifacts=changed)))


if __name__ == "__main__":
    suites = {"test": Real, "contract": Contract, "security": Security}
    if len(sys.argv) != 2 or sys.argv[1] not in suites:
        raise SystemExit("Choose test, contract or security")
    unittest.main(argv=[sys.argv[0], suites[sys.argv[1]].__name__],
                  testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
