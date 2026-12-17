"""Host-side package checks. No emulator, device, browser or signing operation."""
from pathlib import Path
import json
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build


class OfflineProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build.preflight()
        cls.html = build.SOURCE.read_bytes()
        cls.identity = build.CERT.read_text(encoding="ascii").strip()
        cls.tree = build.run(build.TOOLS / "aapt.exe", "dump", "xmltree", build.APK,
                             "AndroidManifest.xml").decode()

    def test_signed_package(self):
        result = build.verify(build.APK, self.html, self.identity)
        self.assertEqual(result, json.loads(build.RECEIPT.read_bytes()))
        self.assertEqual(result["permissions"], [])
        self.assertEqual(result["device"], "NOT_RUN")
        self.assertTrue(result["test_only"])

    def test_signer_mismatch(self):
        with self.assertRaisesRegex(ValueError, "signer mismatch"):
            build.verify(build.APK, self.html, "0" * 64)

    def test_stale_html(self):
        changed = b"X" + self.html[1:]
        with self.assertRaisesRegex(ValueError, "Embedded desk"):
            build.inspect_zip(build.APK, changed)

    def test_external_resources(self):
        for markup in (b'<img src="https://example.invalid/test">', b'<iframe></iframe>',
                       b'<a href="intent://other">', b'<form action="file:///private">',
                       b'<meta http-equiv="refresh" content="0;url=https://example.invalid/">',
                       b'<script src="data:text/javascript,void(0)"></script>', b'<base href="#">'):
            with self.subTest(markup=markup), self.assertRaises(ValueError):
                build.validate_html(self.html + markup)

    def test_closed_csp(self):
        for raw in (b"<script></script>" + self.html, self.html.replace(b"default-src 'none'", b"default-src *"),
                    self.html.replace(b"form-action 'none'", b"form-action 'self'"), b""):
            with self.assertRaises(ValueError):
                build.validate_html(raw)

    def test_manifest_scope(self):
        for bad in ("E: uses-permission", "E: provider", "E: service", "E: receiver", "E: data"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "component or permission"):
                build.inspect_manifest(self.tree + "\n    " + bad + "\n")
        for token in ("testOnly", "debuggable", "allowBackup", "usesCleartextTraffic"):
            with self.assertRaisesRegex(ValueError, "manifest flag"):
                build.inspect_manifest(self.tree.replace("android:" + token, "android:other"))

    def test_manifest_actions(self):
        for name in ("android.intent.action.MAIN", "android.intent.category.LAUNCHER"):
            with self.assertRaisesRegex(ValueError, "Unexpected intents"):
                build.inspect_manifest(self.tree.replace(name, "android.intent.action.VIEW"))

    def test_untrusted_repack_and_extra_assets(self):
        with build.TemporaryDirectory(dir=build.WORK, prefix="verify-") as tmp:
            path = Path(tmp) / "copy.apk"
            with ZipFile(build.APK) as source, ZipFile(path, "x") as out:
                for name in source.namelist():
                    out.writestr(name, source.read(name))
            build.inspect_zip(path, self.html)
            with self.assertRaises(RuntimeError):
                build.java("-jar", build.JAR, "verify", path)
            with ZipFile(path, "a") as out:
                out.writestr("assets/second.html", b"unexpected")
            with self.assertRaisesRegex(ValueError, "Unexpected package entries"):
                build.inspect_zip(path, self.html)

    def test_native_shell_drift(self):
        with build.TemporaryDirectory(dir=build.WORK, prefix="verify-") as tmp:
            path = Path(tmp) / "copy.apk"
            with ZipFile(build.APK) as source, ZipFile(path, "x") as out:
                for name in source.namelist():
                    data = source.read(name)
                    out.writestr(name, data if name != "classes.dex" else data[:-1] + bytes([data[-1] ^ 1]))
            with self.assertRaisesRegex(ValueError, "Shell changed"):
                build.inspect_zip(path, self.html)

    def test_no_private_or_external_native_hooks(self):
        java = (build.HERE / "DeskActivity.java").read_text(encoding="utf-8")
        for method in ("addJavascriptInterface(", "startActivity(", "getIntent(", "loadUrl(",
                       "evaluateJavascript(", "getExternalStorageDirectory("):
            self.assertNotIn(method, java)
        for method in ("setAllowFileAccess(false)", "setAllowContentAccess(false)",
                       "setBlockNetworkLoads(true)"):
            self.assertEqual(java.count(method), 2)
        for method in ("setAllowFileAccessFromFileURLs(false)", "setAllowUniversalAccessFromFileURLs(false)",
                       "setJavaScriptCanOpenWindowsAutomatically(false)", "setNetworkAvailable(false)",
                       "setWebContentsDebuggingEnabled(false)", "callback.onReceiveValue(null)",
                       "request.deny()", "setAcceptCookie(false)"):
            self.assertIn(method, java)
        self.assertEqual(java.count("shouldOverrideUrlLoading("), 2)
        self.assertEqual(java.count("shouldInterceptRequest("), 3)
        self.assertEqual(java.count("loadDataWithBaseURL("), 1)
        # A single empty Chromium document placeholder may reach local WebView.
        self.assertEqual(java.count("return null;"), 1)
        self.assertIn('request.isForMainFrame() && "GET".equals(request.getMethod())', java)
        self.assertIn('"data:text/html;charset=utf-8;base64,".equals(request.getUrl().toString())', java)
        self.assertEqual(java.count("return blocked();"), 3)


if __name__ == "__main__":
    unittest.main()
