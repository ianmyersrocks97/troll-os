"""Offline, read-only check of the two authorized Windows release pins."""
import hashlib, json, subprocess as sp, sys
from pathlib import Path

d = Path(__file__).resolve().parent
root = d.parents[4]
assert Path.cwd().resolve() == root and __debug__
def digest(f):
    with f.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
def read(name):
    return json.loads((d/name).read_bytes())

proof = read("official-verification.json")
pins = proof["pins"]
assert set(pins) == {"codex", "claude"}
def matches(h, expected, content):
    return h == expected and content.count(h.encode()) == 1
rel = "scaffold/runner/lanes.yaml"
lanes = (root/rel).read_bytes().replace(b"\r\n", b"\n")
if sys.argv[1] == "test":
    for name, h in proof["metadata"].items():
        assert digest(d/name) == h
    release = read("codex-release.json")
    assert release["tag_name"] == "rust-v0.177.4"
    assert read("codex-package.json")["version"] == "0.177.4-win32-x64"
    matches_asset = [v for v in release["assets"] if v["name"] == "codex-x86_64-pc-windows-msvc.exe"]
    asset, = matches_asset
    assert asset["browser_download_url"] == proof["asset"]
    manifest = read("manifest.json")
    assert manifest["version"] == "2.1.346"
    platform = manifest["platforms"]["win32-x64"]
    for key, checksum, size, version in [
        ("codex", asset["digest"].removeprefix("sha256:"), asset["size"], "codex-cli 0.177.4"),
        ("claude", platform["checksum"], platform["size"], "2.1.346 (Claude Code)")]:
        pin = pins[key]
        f = Path(pin["path"])
        assert pin["new_version"] == version and f.stat().st_size == size == pin["size"]
        assert matches(digest(f), checksum, lanes) and checksum == pin["new_sha256"]
        print(key, version, size, checksum, pin["release_url"])
elif sys.argv[1] == "contract":
    assert proof["base"] == "c49e476a29494d755eb47b913a620bd92cc1f95f"
    expected = sp.check_output(["git", "--no-optional-locks", "show", proof["base"] + ":" + rel]).replace(b"\r\n", b"\n")
    for key, pin in pins.items():
        old, new = pin["old_sha256"].encode(), pin["new_sha256"].encode()
        assert expected.count(old) == 1 and new not in expected
        expected = expected.replace(old, new)
        print(key, old.decode(), "->", new.decode())
    assert expected == lanes
    print("Only the two approved digest scalars differ from", proof["base"])
elif sys.argv[1] == "security":
    def verify(data):
        return sp.run(["C:/Program Files/Git/usr/bin/gpgv.exe", "--homedir", ".", "--keyring",
                       "./release.gpg", "--status-fd", "1", "manifest.json.sig", "-"],
                      cwd=d, input=data, capture_output=True, timeout=15)
    body = (d/"manifest.json").read_bytes()
    actual = verify(body)
    signer = b"31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"
    assert actual.returncode == 0 and (b"[GNUPG:] VALIDSIG " + signer + b" ") in actual.stdout
    changed = verify(body + b" ")
    assert changed.returncode and b"BADSIG" in changed.stdout
    print("VALIDSIG", signer.decode(), "and rejected altered manifest")
    for name, pin in pins.items():
        h = pin["new_sha256"]
        wrong = pin["old_sha256"]
        assert matches(h, h, lanes)
        assert not matches(h, h, lanes.replace(h.encode(), wrong.encode()))
        assert not matches(wrong, h, lanes)
        print(name, "rejected changed digest and mismatched binary hash")
else:
    raise ValueError("Unknown check")
