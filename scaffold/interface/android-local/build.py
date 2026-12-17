"""Build or independently verify the local, permission-free Android proof APK."""
import argparse
from hashlib import file_digest, sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "genesis/HexGenieOS.html"
SDK = Path("D:/Tools/Android")
TOOLS = SDK / "build-tools/36.0.0"
PLATFORM = SDK / "platforms/android-35/android.jar"
JDK = Path("D:/Tools/android-dance/jdk-17.0.20.1+1")
WORK = Path("D:/hive-work/genesis-checks-1217/android")
APK = WORK / "HexGenieOS-offline-test.apk"
RECEIPT = WORK / "HexGenieOS-offline-test.json"
KEY = WORK / "local-test.p12"
PASS = WORK / "local-test.password"
CERT = WORK / "test-cert.sha256"
ALIAS = "hexgenie-local-test"
PACKAGE = "dev.hexgenie.offlineproof"
ENTRY = "assets/HexGenieOS.html"
# Pin the compiled shell independently of the evolving offline desk. Review
# these four entries again whenever the shell, manifest or SDK changes.
SHELL = {
    "AndroidManifest.xml": "083b6ed9e1eb8462c9be85e5ed0e449d45d2fe3237d7276bcb89c101e6a10e6b",
    "res/xml/deny_transfer.xml": "757f2049fb0d70af338a3e505fca6fa81f3f5bf62bf313ca34d75a64b7a3cd1e",
    "resources.arsc": "d605368663b4e8ff6c039242940a5bdffa73cad99492477917717d34c6b19bb7",
    "classes.dex": "df41f7ba058d32175cde5b814738420e8dce87943bf9e1bba3c9cc7a5fe9b110",
}
JAR = TOOLS / "lib/apksigner.jar"
JAVA = JDK / "bin/java.exe"
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
POWERSHELL = SYSTEM / "WindowsPowerShell/v1.0/powershell.exe"
PINNED = {
    PLATFORM: "4566663c3876e022b4fa4ced8c8697c4ab1688267f090114fd92d027b32e619b",
    TOOLS / "aapt.exe": "c528418af0c5152650d9532485f371e8eed98e1436d1ab1a197580b97917b561",
    TOOLS / "aapt2.exe": "babf3122e515ddb954c5ac4669e085ce990536c035e3072de30127bddd6e3608",
    TOOLS / "zipalign.exe": "c503c7da88bd4f6cddbcc8d3febd41e1e5022a525147f05f8caf4602353409c0",
    TOOLS / "dexdump.exe": "87ba68f855b0961ea55b2078e4b2a106c45c6b84f006432f83266d5125364bc6",
    TOOLS / "core-lambda-stubs.jar": "2feb8df434cae3218ed9ffe9bae01ddec101d1dc5e12824c4209f61e283e0d3d",
    TOOLS / "lib/d8.jar": "4097ff9c46c185c6e7214da7fe9b1befb5adeea5cc9ca349270e0249904f9240",
    JAR: "3716d9311e55d2b0918a2fd9d54ba9e406c5f6abeea700b287f11259bc163dec",
    JAVA: "1977f302375adbb920d41dac65c7e22eb9c2ed8e1e8d6258964154ff16f14406",
    JDK / "bin/keytool.exe": "38767197bb826db7bcdfbd0eae3c7578dc4d05d6d7db8368e677aad7505f6678",
    JDK / "bin/javac.exe": "9c71eee841aeebb723bfc2cceca7d72c6c1988fb679402f4123aa4d0e86aa549",
    JDK / "lib/modules": "a587ac5c7c093f0b17fb940d0bf46aca152c6013449a485538d43f136f5b92a8",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "Expected an ordinary non-linked file")


def private():
    subprocess.run([POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
                    HERE / "private-scratch.ps1"], check=True, timeout=30, stdout=subprocess.PIPE)
    for path in (KEY, PASS, CERT, APK, RECEIPT):
        if os.path.lexists(path):
            regular(path)


def preflight():
    private()
    for path, sha in PINNED.items():
        with path.open("rb") as f:
            require(file_digest(f, "sha256").hexdigest() == sha, f"Tool drift: {path.name}")


def run(*args):
    # Never inherit Java hooks, credentials, remote SDK, proxy or user Gradle settings.
    env = {"SystemRoot": str(SYSTEM.parent), "PATH": str(SYSTEM),
           "TMP": str(WORK), "TEMP": str(WORK), "USERPROFILE": str(WORK)}
    result = subprocess.run(args, cwd=WORK, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=120, check=False)
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} failed ({result.returncode})\n"
                           + (result.stderr or result.stdout).decode("utf-8", "replace")[:1800])
    return result.stdout


def java(*args):
    return run(JAVA, "-Duser.home=" + str(WORK), "-Djava.io.tmpdir=" + str(WORK),
               "-Duser.language=en", "-Duser.country=US", *args)


def certificate(create=False):
    inputs = (KEY, PASS, CERT)
    if create and not any(path.exists() for path in inputs):
        with PASS.open("xb") as f:
            f.write(secrets.token_urlsafe(36).encode("ascii") + b"\n")
        private()
        run(JDK / "bin/keytool.exe", "-J-Duser.home=" + str(WORK), "-genkeypair",
            "-storetype", "PKCS12", "-keystore", KEY, "-storepass:file", PASS,
            "-keypass:file", PASS, "-alias", ALIAS, "-keyalg", "RSA", "-keysize", "3072",
            "-sigalg", "SHA256withRSA", "-validity", "90", "-noprompt",
            "-dname", "CN=HexGenieOS Local Test,OU=Development Only,O=Local")
        private()
        with CERT.open("xb") as f:
            f.write(public_certificate().encode("ascii") + b"\n")
    require(all(path.exists() for path in inputs), "Missing or partial test identity")
    private()
    actual = public_certificate()
    require(CERT.read_text("ascii").strip() == actual, "Test identity drift")
    return actual


def public_certificate():
    return digest(run(JDK / "bin/keytool.exe", "-J-Duser.home=" + str(WORK),
                      "-exportcert", "-alias", ALIAS, "-keystore", KEY, "-storepass:file", PASS))


class DeskPolicy(HTMLParser):
    def __init__(self):
        super().__init__()
        self.csp = []
        self.scripts = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        require(tag not in {"iframe", "frame", "base", "object", "embed"}, "Embedded content")
        for k, v in attrs:
            if k in {"src", "srcset", "href", "action", "formaction", "poster"}:
                require(v and v.startswith(("data:", "#")), "External HTML resource")
        if tag == "script":
            require("src" not in attributes and len(self.csp) == 1, "Unprotected script")
            self.scripts += 1
        if tag == "meta":
            policy = attributes.get("http-equiv", "").lower()
            require(policy != "refresh", "Redirect")
            if policy == "content-security-policy":
                self.csp.append(attributes["content"])


def validate_html(data):
    require(0 < len(data) <= 8 * 1024 * 1024, "Unexpected HTML size")
    parser = DeskPolicy()
    parser.feed(data.decode("utf-8"))
    parser.close()
    expected = {"default-src 'none'", "style-src 'unsafe-inline'", "script-src 'unsafe-inline'",
                "font-src data:", "img-src data:", "base-uri 'none'", "form-action 'none'",
                "frame-src 'none'", "object-src 'none'"}
    require(len(parser.csp) == parser.scripts == 1 and
            {item.strip() for item in parser.csp[0].split(";")} == expected, "Unexpected CSP")


def assemble(work, html):
    assets, classes, dex = (work / sub for sub in ("assets", "classes", "dex"))
    for folder in (assets, classes, dex):
        folder.mkdir()
    (assets / SOURCE.name).write_bytes(html)
    resources = work / "compiled.zip"
    unsigned, aligned, signed = (work / name for name in ("base.apk", "aligned.apk", "proof.apk"))
    aapt = TOOLS / "aapt2.exe"
    run(aapt, "compile", "--dir", HERE / "res", "-o", resources)
    run(aapt, "link", "-I", PLATFORM, "--manifest", HERE / "AndroidManifest.xml",
        "-A", assets, "-o", unsigned, resources)
    boot = os.pathsep.join(map(str, (TOOLS / "core-lambda-stubs.jar", PLATFORM)))
    run(JDK / "bin/javac.exe", "-J-Duser.home=" + str(WORK), "-encoding", "UTF-8", "-proc:none",
        "-source", "8", "-target", "8", "-bootclasspath", boot, "-d", classes, HERE / "DeskActivity.java")
    java("-cp", TOOLS / "lib/d8.jar", "com.android.tools.r8.D8", "--min-api", "26",
         "--lib", PLATFORM, "--output", dex, *sorted(classes.rglob("*.class")))
    with ZipFile(unsigned, "a") as package:
        # The other four entries already use the fixed ZIP epoch from AAPT2.
        package.writestr(ZipInfo("classes.dex"), (dex / "classes.dex").read_bytes())
    run(TOOLS / "zipalign.exe", "-P", "16", "4", unsigned, aligned)
    java("-jar", JAR, "sign", "--ks", KEY, "--ks-key-alias", ALIAS,
         "--ks-pass", "file:" + str(PASS),
         "--v1-signing-enabled", "false", "--v2-signing-enabled", "true",
         "--v3-signing-enabled", "true", "--v4-signing-enabled", "false",
         "--out", signed, aligned)
    return signed


def inspect_zip(apk, html):
    entries = {ENTRY, *SHELL}
    with ZipFile(apk) as package:
        names = package.namelist()
        require(len(names) == len(entries) and set(names) == entries, "Unexpected package entries")
        require(package.getinfo(ENTRY).file_size == len(html)
                and package.read(ENTRY) == html, "Embedded desk mismatch")
        for name, expected in SHELL.items():
            require(0 < package.getinfo(name).file_size <= 65536 and digest(package.read(name)) == expected,
                    f"Shell changed: {name}")
        require(package.testzip() is None, "Corrupt package")
        return SHELL["classes.dex"]


def inspect_manifest(tree):
    for key, value in (("testOnly", "0xffffffff"), ("debuggable", "0x0"),
                       ("allowBackup", "0x0"), ("usesCleartextTraffic", "0x0")):
        require(re.search(r"android:" + key + r"\(0x[0-9a-f]+\)=\(type 0x12\)" + value + r"\s", tree),
                "Unexpected manifest flag " + key)
    nodes = re.findall(r"^\s*E: ([\w-]+)", tree, re.MULTILINE)
    require(nodes == ["manifest", "uses-sdk", "application", "activity", "intent-filter", "action", "category"],
            "Unexpected component or permission")
    require("android.intent.action.MAIN" in tree and "android.intent.category.LAUNCHER" in tree,
            "Unexpected intents")


def verify(apk, html, identity):
    require(html == SOURCE.read_bytes(), "Desk changed during build")
    validate_html(html)
    before = digest(apk.read_bytes())
    dex = inspect_zip(apk, html)
    run(TOOLS / "zipalign.exe", "-c", "-P", "16", "4", apk)
    signature = java("-jar", JAR, "verify", "--verbose", "--print-certs", apk).decode()
    require(re.findall(r"Signer #\d+ certificate SHA-256 digest: ([0-9a-f]+)", signature) == [identity]
            and "Number of signers: 1" in signature, "APK signer mismatch")
    for version in (2, 3):
        require(re.search(rf"Verified using v{version} scheme .*: true", signature), "Missing APK signature")
    aapt = TOOLS / "aapt.exe"
    badging = run(aapt, "dump", "badging", apk).decode()
    require(f"package: name='{PACKAGE}'" in badging and "sdkVersion:'26'" in badging
            and "targetSdkVersion:'35'" in badging and "uses-permission" not in badging
            and f"launchable-activity: name='{PACKAGE}.DeskActivity'" in badging, "APK badging")
    inspect_manifest(run(aapt, "dump", "xmltree", apk, "AndroidManifest.xml").decode())
    # This Windows dexdump cannot mmap a ZIP entry. Inspect the signed DEX bytes directly.
    with TemporaryDirectory(dir=WORK, prefix="verify-") as tmp, ZipFile(apk) as archive:
        extracted = Path(tmp) / "classes.dex"
        extracted.write_bytes(archive.read("classes.dex"))
        code = run(TOOLS / "dexdump.exe", "-d", extracted).decode("utf-8", "replace")
    for symbol in ("loadDataWithBaseURL", "setBlockNetworkLoads", "setAllowFileAccess",
                   "setAllowUniversalAccessFromFileURLs", "setAllowContentAccess", "shouldOverrideUrlLoading",
                   "shouldInterceptRequest", "setDisabledActionModeMenuItems", "onShowFileChooser"):
        require(symbol in code, "Missing WebView guard " + symbol)
    for symbol in ("addJavascriptInterface", "startActivity", "getIntent", "loadUrl", "evaluateJavascript"):
        require(symbol not in code, "Unexpected native surface " + symbol)
    require(before == digest(apk.read_bytes()), "APK changed during verification")
    return dict(package=PACKAGE, min_sdk=26, target_sdk=35, permissions=[], test_only=True,
                html_bytes=len(html), html_sha256=digest(html), dex_sha256=dex, apk_sha256=before,
                signing_certificate_sha256=identity, signature_schemes=[2, 3], device="NOT_RUN")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the existing signed output only")
    args = parser.parse_args()
    preflight()
    regular(SOURCE)
    html = SOURCE.read_bytes()
    validate_html(html)
    identity = certificate(not args.check)
    if args.check:
        result = verify(APK, html, identity)
        require(json.loads(RECEIPT.read_bytes()) == result, "Receipt differs")
    else:
        with TemporaryDirectory(dir=WORK, prefix="compile-") as tmp:
            work = Path(tmp)
            signed = assemble(work, html)
            result = verify(signed, html, identity)
            receipt = work / "receipt.json"
            receipt.write_bytes((json.dumps(result, indent=2) + "\n").encode())
            signed.replace(APK)
            receipt.replace(RECEIPT)
    print(APK)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
