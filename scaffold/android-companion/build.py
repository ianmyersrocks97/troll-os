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
SRCS = [
    HERE / "src/dev/hexgenie/companion/Ed25519Jca.java",
    HERE / "src/dev/hexgenie/companion/MiniJson.java",
    HERE / "src/dev/hexgenie/companion/BridgeSessionGate.java",
    HERE / "src/dev/hexgenie/companion/CoordinatorBridge.java",
    HERE / "src/dev/hexgenie/companion/SingleGenieActivity.java",
    HANDOFF_SRC / "HandoffClient.java",
    HANDOFF_SRC / "AndroidJournal.java",
]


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


def compile_dex(tmp: Path) -> bytes:
    classes, dex = tmp / "classes", tmp / "dex"
    classes.mkdir(exist_ok=True)
    dex.mkdir(exist_ok=True)
    boot = os.pathsep.join([str(TOOLS / "core-lambda-stubs.jar"), str(PLATFORM)])
    run(JAVAC, "-encoding", "UTF-8", "-proc:none", "-source", "8", "-target", "8",
        "-bootclasspath", boot, "-d", classes, *SRCS)
    java("-cp", TOOLS / "lib/d8.jar", "com.android.tools.r8.D8", "--min-api", "33",
         "--lib", PLATFORM, "--output", dex, *sorted(classes.rglob("*.class")))
    return (dex / "classes.dex").read_bytes()


def assemble(tmp: Path, html: bytes):
    assets = tmp / "assets"
    assets.mkdir()
    (assets / PHONE_HTML.name).write_bytes(html)
    res_zip = tmp / "compiled.zip"
    unsigned, aligned, signed = tmp / "base.apk", tmp / "aligned.apk", tmp / "companion.apk"
    aapt2 = TOOLS / "aapt2.exe"
    run(aapt2, "compile", "--dir", HERE / "res", "-o", res_zip)
    run(aapt2, "link", "-I", PLATFORM, "--manifest", HERE / "AndroidManifest.xml",
        "-A", assets, "-o", unsigned, res_zip)
    with ZipFile(unsigned, "a") as z:
        z.writestr(ZipInfo("classes.dex"), compile_dex(tmp))
    run(TOOLS / "zipalign.exe", "-P", "16", "4", unsigned, aligned)
    java("-jar", JAR, "sign", "--ks", KEY, "--ks-key-alias", ALIAS,
         "--ks-pass", "file:" + str(PASS),
         "--v1-signing-enabled", "false", "--v2-signing-enabled", "true",
         "--v3-signing-enabled", "true", "--v4-signing-enabled", "false",
         "--out", signed, aligned)
    return signed


def _parse_xmltree(tree: str) -> list[dict]:
    """Parse `aapt dump xmltree` into elements with DIRECT attributes only and child element lists."""
    root: list[dict] = []
    stack: list[tuple[int, dict]] = []
    for raw in tree.splitlines():
        if not raw.strip():
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.lstrip(" ")
        if line.startswith("E: "):
            tag = line[3:].split(" ", 1)[0]
            node = {"tag": tag, "attrs": {}, "children": []}
            while stack and stack[-1][0] >= indent:
                stack.pop()
            if stack:
                stack[-1][1]["children"].append(node)
            else:
                root.append(node)
            stack.append((indent, node))
        elif line.startswith("A: ") and stack and indent == stack[-1][0] + 2:
            m = re.match(r"A: ([^(=]+)(?:\(0x[0-9a-f]+\))?=(.+)$", line)
            if m:
                stack[-1][1]["attrs"][m.group(1).strip()] = m.group(2).strip()
    return root


def _walk_nodes(nodes: list[dict]):
    for n in nodes:
        yield n
        yield from _walk_nodes(n["children"])


def _resolve_resource_string(apk: Path, res_ref: str) -> str:
    m = re.match(r"^@(0x[0-9a-fA-F]+)$", res_ref)
    if not m:
        raise ValueError(f"Expected resource reference @0x..., got {res_ref!r}")
    res_id = m.group(1).lower()
    dump = run(TOOLS / "aapt.exe", "dump", "--values", "resources", apk).decode("utf-8", "replace")
    pat = re.search(rf"resource {re.escape(res_id)}\b[^\n]*\n\s*\(string8\)\s+\"([^\"]+)\"", dump)
    if not pat:
        raise ValueError(f"Could not resolve string8 value for resource {res_id}")
    return pat.group(1)


def verify(apk: Path, html: bytes, identity: str):
    activity_src = (HERE / "src/dev/hexgenie/companion/SingleGenieActivity.java").read_text(encoding="utf-8")
    if "toggleHomeLauncher" in activity_src:
        raise ValueError("toggleHomeLauncher must not exist in SingleGenieActivity.java")
    run(TOOLS / "zipalign.exe", "-c", "-P", "16", "4", apk)
    sig = java("-jar", JAR, "verify", "--verbose", "--print-certs", apk).decode("utf-8", "replace")
    if re.findall(r"Signer #\d+ certificate SHA-256 digest: ([0-9a-f]+)", sig) != [identity]:
        raise ValueError("APK signer mismatch")
    for v in (3,):
        if not re.search(rf"Verified using v{v} scheme .*: true", sig):
            raise ValueError(f"Missing v{v} APK signature")
    with TemporaryDirectory(dir=WORK, prefix="companion-dex-verify-") as td:
        fresh_dex_sha = digest(compile_dex(Path(td)))
    with ZipFile(apk) as z:
        if z.read(ENTRY) != html:
            raise ValueError("Embedded PhoneGenie.local.html digest mismatch")
        dex_sha = digest(z.read("classes.dex"))
        if dex_sha != fresh_dex_sha:
            raise ValueError(f"Stale classes.dex in APK: apk={dex_sha} != source={fresh_dex_sha}")
    badging = run(TOOLS / "aapt.exe", "dump", "badging", apk).decode("utf-8", "replace")
    if f"package: name='{PACKAGE}'" not in badging or "sdkVersion:'33'" not in badging or "targetSdkVersion:'35'" not in badging:
        raise ValueError("Unexpected APK package/SDK")
    perms = re.findall(r"uses-permission: name='([^']+)'", badging)
    if perms != ["android.permission.INTERNET"]:
        raise ValueError(f"Unexpected permissions: {perms}")

    tree_nodes = _parse_xmltree(run(TOOLS / "aapt.exe", "dump", "xmltree", apk, "AndroidManifest.xml").decode("utf-8", "replace"))
    apps = [n for n in _walk_nodes(tree_nodes) if n["tag"] == "application"]
    if len(apps) != 1:
        raise ValueError("Manifest must contain exactly one <application>")
    aa = apps[0]["attrs"]
    if aa.get("android:allowBackup") != "(type 0x12)0x0":
        raise ValueError(f"application allowBackup must be false, got {aa.get('android:allowBackup')!r}")
    if aa.get("android:debuggable") != "(type 0x12)0x0":
        raise ValueError(f"application debuggable must be false, got {aa.get('android:debuggable')!r}")
    if aa.get("android:testOnly") != "(type 0x12)0xffffffff":
        raise ValueError(f"application testOnly must be true, got {aa.get('android:testOnly')!r}")
    nsc_ref = aa.get("android:networkSecurityConfig")
    if not nsc_ref:
        raise ValueError("application missing direct android:networkSecurityConfig reference")
    nsc_path = _resolve_resource_string(apk, nsc_ref)
    if nsc_path != "res/xml/network_security_config.xml":
        raise ValueError(f"networkSecurityConfig resolved to unexpected path: {nsc_path!r}")

    aliases = [
        n for n in apps[0]["children"]
        if n["tag"] == "activity-alias" and any(
            n["attrs"].get("android:name", "").startswith(f'"{nm}"')
            for nm in (".GenieHomeLauncher", "dev.hexgenie.companion.GenieHomeLauncher")
        )
    ]
    if len(aliases) != 1:
        raise ValueError("Manifest must contain exactly one direct GenieHomeLauncher activity-alias")
    ha = aliases[0]
    if ha["attrs"].get("android:enabled") != "(type 0x12)0x0":
        raise ValueError(f"GenieHomeLauncher direct enabled must be false, got {ha['attrs'].get('android:enabled')!r}")
    if not ha["attrs"].get("android:targetActivity", "").startswith('".SingleGenieActivity"'):
        raise ValueError(f"GenieHomeLauncher targetActivity mismatch: {ha['attrs'].get('android:targetActivity')!r}")
    has_home = any(
        c["tag"] == "category" and c["attrs"].get("android:name", "").startswith('"android.intent.category.HOME"')
        for f in ha["children"] if f["tag"] == "intent-filter" for c in f["children"]
    )
    if not has_home:
        raise ValueError("GenieHomeLauncher missing direct CATEGORY_HOME category")

    nsc_nodes = _parse_xmltree(run(TOOLS / "aapt.exe", "dump", "xmltree", apk, nsc_path).decode("utf-8", "replace"))
    base_cfgs = [n for n in _walk_nodes(nsc_nodes) if n["tag"] == "base-config"]
    if len(base_cfgs) != 1 or base_cfgs[0]["attrs"].get("cleartextTrafficPermitted") != "(type 0x12)0x0":
        raise ValueError("network_security_config <base-config> must directly set cleartextTrafficPermitted=false")
    if any(n["attrs"].get("cleartextTrafficPermitted") == "(type 0x12)0xffffffff" for n in _walk_nodes(nsc_nodes)):
        raise ValueError("network_security_config must never permit cleartext traffic")

    return {
        "package": PACKAGE,
        "min_sdk": 33,
        "target_sdk": 35,
        "crypto_provider": "JCA Ed25519 (SunEC / Android API 33+ Conscrypt)",
        "permissions": perms,
        "home_launcher_alias": "GenieHomeLauncher (direct enabled=false verified)",
        "network_security_config": f"{nsc_ref} -> {nsc_path} (cleartext=false)",
        "cleartext_permitted": False,
        "html_bytes": len(html),
        "html_sha256": digest(html),
        "dex_sha256": dex_sha,
        "source_digests": {s.name: digest(s.read_bytes()) for s in SRCS},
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
        print(json.dumps(verify(APK, html, identity), indent=2))
        return
    with TemporaryDirectory(dir=WORK, prefix="companion-build-") as td:
        built = assemble(Path(td), html)
        receipt = verify(built, html, identity)
        APK.write_bytes(built.read_bytes())
        RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
