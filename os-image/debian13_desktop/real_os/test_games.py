"""Private desktop games stay offline, pinned, and outside the release channel."""
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from games import bundle


class OwnerGames(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pin = self.root / "pin.json"
        self.tree = "1" * 40
        self.apk = "haunt-p3-v49.apk"
        self.data = {bundle.PAGE: b"Offline sandbox", self.apk: b"private apk"}
        self.files = {name: bundle.digest(blob) for name, blob in self.data.items()}
        self.cache = bundle.location(self.root, self.files)
        self.cache.mkdir()
        for name, blob in self.data.items():
            (self.cache / name).write_bytes(blob)
        self.write_pin()

    def write_pin(self):
        self.pin.write_text(json.dumps(dict(client_tree=self.tree, files=self.files)))

    def assets(self):
        return bundle.assets(self.tree, self.root, self.pin)

    def test_launcher_files_and_download_match_exact_payload(self):
        (self.cache / ".env").write_bytes(b"not in payload")
        rows = self.assets()
        self.assertEqual(len(rows), 6)
        for app, page, query in (("sandbox", bundle.PAGE, "sandbox=1"), ("haunt", "HAUNT.html", "")):
            desktop = rows[f"usr/share/applications/troll-{app}.desktop"].decode()
            command = next(line[5:] for line in desktop.splitlines() if line.startswith("Exec="))
            firefox, flag, url = shlex.split(command)
            self.assertEqual((firefox, flag), ("/usr/bin/firefox-esr", "--new-window"))
            self.assertEqual(urlsplit(url), ("file", "", "/" + bundle.INSTALL + page, query, ""))
            self.assertIn(bundle.INSTALL + page, rows)
        page = rows[bundle.INSTALL + "HAUNT.html"].decode()
        self.assertIn(f'href="{self.apk}" download="{self.apk}"', page)
        self.assertIn(bundle.digest(rows[bundle.INSTALL + self.apk])["sha256"], page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("<script", page)
        checks = rows[bundle.INSTALL + "SHA256SUMS"].decode().splitlines()
        self.assertEqual({line.split()[1] for line in checks}, {*self.data, "HAUNT.html"})
        for line in checks:
            sha, name = line.split()
            self.assertEqual(hashlib.sha256(rows[bundle.INSTALL + name]).hexdigest(), sha)

    def test_stale_source_and_changed_or_missing_artifact_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "source changed"):
            bundle.assets("2" * 40, self.root, self.pin)
        for name, blob in self.data.items():
            path = self.cache / name
            path.write_bytes(b"x" * len(blob))
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                self.assets()
            path.unlink()
            with self.assertRaisesRegex(ValueError, "Missing"):
                self.assets()
            path.write_bytes(blob)

    @unittest.skipUnless(os.name == "posix" and shutil.which("gio"), "needs the GNOME app launcher")
    def test_gio_passes_exact_local_urls_to_browser(self):
        browser = self.root / "firefox-esr"
        browser.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$HX_GAME_ARGS\"\n")
        browser.chmod(0o755)
        rows = self.assets()
        for app, page in (("sandbox", bundle.PAGE + "?sandbox=1"), ("haunt", "HAUNT.html")):
            target = self.root / f"troll-{app}.desktop"
            desktop = rows["usr/share/applications/" + target.name].decode()
            target.write_text(desktop.replace("/usr/bin/firefox-esr", str(browser)))
            args = self.root / app
            subprocess.run(["gio", "launch", target], env={**os.environ, "HX_GAME_ARGS": str(args)},
                           capture_output=True, check=True, timeout=15)
            self.assertEqual(args.read_text().splitlines(), ["--new-window", "file:///" + bundle.INSTALL + page])

    def test_no_other_paths_allowed(self):
        self.files["../other.apk"] = self.files.pop(self.apk)
        self.write_pin()
        with self.assertRaisesRegex(ValueError, "only the Sandbox"):
            self.assets()

    @patch.object(bundle, "verify_apk")
    @patch.object(bundle, "git")
    def test_stage_checks_offline_rigs_and_effects(self, git, verify_apk):
        html = (b"Content-Security-Policy default-src 'none' Fine symbols Box World Monsters &amp; NPCs "
                b'<template id="optional-gore"></template><template id="actor-weights">YWJj</template>'
                b'<input data-haunt-code></html>')
        expected = hashlib.sha256(b"abc").hexdigest()
        client = self.root / "client"
        client.mkdir()
        sandbox = client / bundle.PAGE
        sandbox.write_bytes(html)
        git.side_effect = ["", self.tree, json.dumps({"sha256": expected})]
        cache = self.root / "build"
        tree = bundle.stage(sandbox, self.cache / self.apk, cache, self.root, self.pin)
        self.assertEqual(tree, self.tree)
        verify_apk.assert_called_once()
        self.assertEqual(bundle.assets(tree, cache, self.pin)[bundle.INSTALL + bundle.PAGE], html)
        with self.assertRaisesRegex(ValueError, "weights"):
            bundle.verify_sandbox(html.replace(b"YWJj", b"YWJk"), expected)
        for marker in (b"optional-gore", b"data-haunt-code", b"Fine symbols", b"</html>"):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                bundle.verify_sandbox(html.replace(marker, b""), expected)

    @patch.object(bundle.subprocess, "check_output")
    def test_stage_requires_existing_package_version_and_signature(self, command):
        package = b"package: name='com.horror.party.p3' versionCode='49' versionName='49'"
        certificate = b"Signer #1 certificate SHA-256 digest: " + bundle.SIGNER.encode()
        for wrong in (package.replace(b"p3", b"other"), package.replace(b"49", b"48")):
            command.side_effect = [wrong]
            with self.assertRaisesRegex(ValueError, "package"):
                bundle.verify_apk(self.cache / self.apk, self.root)
        command.side_effect = [package, certificate + b"0"]
        with self.assertRaisesRegex(ValueError, "signer"):
            bundle.verify_apk(self.cache / self.apk, self.root)
        command.side_effect = [package, certificate]
        bundle.verify_apk(self.cache / self.apk, self.root)
