"""Project inert code and pinned wheels for inspection in an offline Fedora guest."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib
import urllib.request
import urllib.parse

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT.parent / "integration/.deps/freefall"
PKG = ROOT / "artifacts/freefall-cp314"
REV = "e92774592e0f7502c630040acdf3fe2df6da1872"
LOCK = "f75cc2d584183906a63eac8c99b6e2815d24ebe09bbc2d431e53ec048aaf1685"
META = "d7815e4863f965269358bb4ca042ca5e2fa4a3260843bca9595c0cc47e9702b2"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", UPSTREAM, *args], timeout=30)


def pinned():
    raw = git("show", REV + ":pyproject.toml")
    lock = git("show", REV + ":scripts/brain-lock.txt")
    check(sha(raw) == META and sha(lock) == LOCK, "source pin")
    entries = re.split(r"(?m)(?=^[a-zA-Z0-9])", lock.decode())
    hashes = {x.split()[0].lower(): set(re.findall(r"sha256:([0-9a-f]{64})", x)) for x in entries if x.strip()}
    dependencies = tomllib.loads(raw.decode())["project"]["dependencies"]
    pins = {s: hashes[s.lower()] for s in dependencies if ";" not in s}
    check(len(pins) == 34 and all(pins.values()), "missing pin")
    return pins


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("unexpected redirect")


def get(url, hostname, ceiling=16 << 20):
    split = urllib.parse.urlsplit(url)
    check(split.scheme == "https" and split.netloc == hostname, "URL")
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    with client.open(url, timeout=30) as res:
        data = res.read(ceiling + 1)
        check(len(data) <= ceiling and res.status == 200, "response")
        return data


def compatible(filename):
    if not re.fullmatch(r"[A-Za-z0-9_.+-]+[.]whl", filename):
        return False
    py, abi, plat = filename[:-4].rsplit("-", 3)[1:]
    if abi == "none" and plat == "any":
        return "py3" in py.split(".")
    return (py == "cp314" and abi == "cp314" or
            re.fullmatch("cp3[0-9]{1,2}", py) and int(py[2:]) <= 314 and abi == "abi3") and any(
                re.fullmatch(r"manylinux(2014|_2_[12][0-9]|_2_3[0-9])_x86_64", p) for p in plat.split("."))


def acquire(item):
    pin, hashes = item
    name, version = pin.split("==")
    meta = json.loads(get(f"https://pypi.org/pypi/{name}/{version}/json", "pypi.org"))
    choices = [x for x in meta["urls"] if not x["yanked"] and compatible(x["filename"])
               and x["digests"]["sha256"] in hashes and x["size"] <= 16 << 20]
    check(choices, "no matching locked wheel " + pin)
    asset = min(choices, key=lambda x: (x["size"], x["filename"]))
    dest = PKG / asset["filename"]
    check(dest.resolve() == dest, "indirect wheel")
    data = dest.read_bytes() if dest.exists() else get(asset["url"], "files.pythonhosted.org")
    check(len(data) == asset["size"] and sha(data) == asset["digests"]["sha256"], "wheel digest")
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(data)
    return dict(pin=pin, file=dest.name, sha256=sha(data), bytes=len(data), url=asset["url"])


if __name__ == "__main__":
    check(sys.flags.isolated and sys.dont_write_bytecode and PKG.resolve() == PKG, "use -IB")
    PKG.mkdir(exist_ok=True, parents=True)
    pins = pinned()
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        futures = {pool.submit(acquire, x): x[0] for x in pins.items()}
        results = []
        for task in concurrent.futures.as_completed(futures):
            try:
                results.append(task.result())
            except Exception as exc:
                print(futures[task], type(exc).__name__, str(exc)[:90])
        check(len(results) == len(pins), "incomplete")
    data = json.dumps(sorted(results, key=lambda row: row["pin"]), indent=2) + "\n"
    manifest = Path(__file__).with_name("wheels.json")
    if manifest.exists():
        check(json.loads(manifest.read_bytes()) == json.loads(data), "manifest differs")
    else:
        with manifest.open("x", encoding="utf8", newline="\n") as f:
            f.write(data)
    print(len(results), "wheels", sum(x["bytes"] for x in results), "bytes")
