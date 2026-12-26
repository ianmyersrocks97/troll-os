"""Build or independently verify the paired Single-Genie Android companion APK (dev.hexgenie.companion)."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PHONE_HTML = REPO / "scaffold/interface/genesis/PhoneGenie.local.html"
HANDOFF_SRC = REPO / "scaffold/android"
SDK = Path("D:/Tools/Android")
TOOLS = SDK / "build-tools/36.0.0"
PLATFORM = SDK / "platforms/android-35/android.jar"
JDK = Path("D:/Tools/android-dance/jdk-17.0.20.1+1")
WORK = Path("D:/hive-work/genesis-checks-1217/android")
APK = WORK / "HexGenieOS-companion-test.apk"
RECEIPT = WORK / "HexGenieOS-companion-test.json"
KEY = WORK / "local-test.p12"
PASS = WORK / "local-test.password"
CERT = WORK / "test-cert.sha256"
ALIAS = "hexgenie-local-test"
PACKAGE = "dev.hexgenie.companion"
ENTRY = "assets/PhoneGenie.local.html"
JAR = TOOLS / "lib/apksigner.jar"
JAVA = JDK / "bin/java.exe"
JAVAC = JDK / "bin/javac.exe"
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"


def digest(data):
    return sha256(data).hexdigest()


def run(*args):
    env = {"SystemRoot": str(SYSTEM.parent), "PATH": str(SYSTEM),
           "TMP": str(WORK), "TEMP": str(WORK), "USERPROFILE": str(WORK)}
    res = subprocess.run([str(a) for a in args], cwd=WORK, env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, timeout=120, check=False)
    if res.returncode:
        raise RuntimeError(f"{Path(args[0]).name} failed ({res.returncode}):\n"
                           + (res.stderr or res.stdout).decode("utf-8", "replace")[:2000])
    return res.stdout


def java(*args):
    return run(JAVA, "-Duser.home=" + str(WORK), "-Djava.io.tmpdir=" + str(WORK), *args)


def ensure_keystore():
    WORK.mkdir(parents=True, exist_ok=True)
    if not (KEY.exists() and PASS.exists() and CERT.exists()):
        PASS.write_bytes(secrets.token_urlsafe(36).encode("ascii") + b"\n")
        run(JDK / "bin/keytool.exe", "-genkeypair", "-storetype", "PKCS12", "-keystore", KEY,
            "-storepass:file", PASS, "-keypass:file", PASS, "-alias", ALIAS, "-keyalg", "RSA",
            "-keysize", "3072", "-sigalg", "SHA256withRSA", "-validity", "90", "-noprompt",
            "-dname", "CN=HexGenieOS Local Test,OU=Development Only,O=Local")
        cert = digest(run(JDK / "bin/keytool.exe", "-exportcert", "-alias", ALIAS, "-keystore", KEY, "-storepass:file", PASS))
        CERT.write_text(cert + "\n", encoding="ascii")
    return CERT.read_text(encoding="ascii").strip()


def assemble(tmp: Path, html: bytes):
    assets, classes, dex = tmp / "assets", tmp / "classes", tmp / "dex"
    for d in (assets, classes, dex):
        d.mkdir()
    (assets / PHONE_HTML.name).write_bytes(html)
    res_zip = tmp / "compiled.zip"
    unsigned, aligned, signed = tmp / "base.apk", tmp / "aligned.apk", tmp / "companion.apk"
    aapt2 = TOOLS / "aapt2.exe"
    run(aapt2, "compile", "--dir", HERE / "res", "-o", res_zip)
    run(aapt2, "link", "-I", PLATFORM, "--manifest", HERE / "AndroidManifest.xml",
        "-A", assets, "-o", unsigned, res_zip)
    boot = os.pathsep.join([str(TOOLS / "core-lambda-stubs.jar"), str(PLATFORM)])
    srcs = [
        HERE / "src/dev/hexgenie/companion/Ed25519Mini.java",
        HERE / "src/dev/hexgenie/companion/CoordinatorBridge.java",
        HERE / "src/dev/hexgenie/companion/SingleGenieActivity.java",
        HANDOFF_SRC / "HandoffClient.java",
        HANDOFF_SRC / "AndroidJournal.java",
    ]
    run(JAVAC, "-encoding", "UTF-8", "-proc:none", "-source", "8", "-target", "8",
        "-bootclasspath", boot, "-d", classes, *srcs)
    java("-cp", TOOLS / "lib/d8.jar", "com.android.tools.r8.D8", "--min-api", "26",
         "--lib", PLATFORM, "--output", dex, *sorted(classes.rglob("*.class")))
    with ZipFile(unsigned, "a") as z:
        z.writestr(ZipInfo("classes.dex"), (dex / "classes.dex").read_bytes())
    run(TOOLS / "zipalign.exe", "-P", "16", "4", unsigned, aligned)
    java("-jar", JAR, "sign", "--ks", KEY, "--ks-key-alias", ALIAS,
         "--ks-pass", "file:" + str(PASS),
         "--v1-signing-enabled", "false", "--v2-signing-enabled", "true",
         "--v3-signing-enabled", "true", "--v4-signing-enabled", "false",
         "--out", signed, aligned)
    return signed


def verify(apk: Path, html: bytes, identity: str):
    run(TOOLS / "zipalign.exe", "-c", "-P", "16", "4", apk)
    sig = java("-jar", JAR, "verify", "--verbose", "--print-certs", apk).decode("utf-8", "replace")
    if re.findall(r"Signer #\d+ certificate SHA-256 digest: ([0-9a-f]+)", sig) != [identity]:
        raise ValueError("APK signer mismatch")
    for v in (2, 3):
        if not re.search(rf"Verified using v{v} scheme .*: true", sig):
            raise ValueError(f"Missing v{v} APK signature")
    with ZipFile(apk) as z:
        if z.read(ENTRY) != html:
            raise ValueError("Embedded PhoneGenie.local.html digest mismatch")
        dex_sha = digest(z.read("classes.dex"))
    badging = run(TOOLS / "aapt.exe", "dump", "badging", apk).decode("utf-8", "replace")
    if f"package: name='{PACKAGE}'" not in badging or "sdkVersion:'26'" not in badging or "targetSdkVersion:'35'" not in badging:
        raise ValueError("Unexpected APK package/SDK")
    perms = re.findall(r"uses-permission: name='([^']+)'", badging)
    if perms != ["android.permission.INTERNET"]:
        raise ValueError(f"Unexpected permissions: {perms}")
    tree = run(TOOLS / "aapt.exe", "dump", "xmltree", apk, "AndroidManifest.xml").decode("utf-8", "replace")
    if not re.search(r"android:allowBackup\(0x[0-9a-f]+\)=\(type 0x12\)0x0\s", tree):
        raise ValueError("Manifest missing allowBackup=false")
    if not re.search(r"android:name\(0x[0-9a-f]+\)=\"\.GenieHomeLauncher\"", tree):
        raise ValueError("Manifest missing GenieHomeLauncher alias")
    if "android.intent.category.HOME" not in tree:
        raise ValueError("Manifest missing opt-in CATEGORY_HOME alias")
    if not re.search(r"android:enabled\(0x[0-9a-f]+\)=\(type 0x12\)0x0\s", tree):
        raise ValueError("GenieHomeLauncher alias must be disabled by default")
    return {
        "package": PACKAGE,
        "min_sdk": 26,
        "target_sdk": 35,
        "permissions": perms,
        "home_launcher_alias": "GenieHomeLauncher (enabled=false by default)",
        "html_bytes": len(html),
        "html_sha256": digest(html),
        "dex_sha256": dex_sha,
        "apk_sha256": digest(apk.read_bytes()),
        "hardware_tested": False,
        "device": "NOT_RUN",
        "hardware_note": "host build & signature checks passed; physical Pixel 10 pairing deferred per D-PHONE",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    identity = ensure_keystore()
    html = PHONE_HTML.read_bytes()
    if args.check:
        receipt = verify(APK, html, identity)
        print(json.dumps(receipt, indent=2))
        return
    with TemporaryDirectory(dir=WORK, prefix="companion-build-") as td:
        built = assemble(Path(td), html)
        receipt = verify(built, html, identity)
        APK.write_bytes(built.read_bytes())
        RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
