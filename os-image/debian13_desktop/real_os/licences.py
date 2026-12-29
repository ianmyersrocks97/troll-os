"""Everything of other people's in the image has its licence notice there too. builder.sh runs this inside the finished system:

  python3 -IB licences.py        lists what has no notice, and ends with 1

A Debian package answers with its own copyright file. Everything that came in without a package has to be named in PIECES, or be
a Python package with its notice beside it. A program or model that nobody named is a fault too, so a new piece cannot slip in.
It also looks for AI models, by what is in the file and not by its name, in the whole system: also in packages, in the folders
named here and inside zip files. Only those that build.py wrote into models.json beside this file may be there, at that place and
with that SHA-256. (A model written out as text inside a page, or one packed a second time, does not look like a model.)

This looks for the notices. Whether a licence allows giving the image to somebody is for a person to read."""
import hashlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path

VENDOR, PYTHON = "usr/lib/hexgenie/vendor/", "usr/share/doc/troll-python/copyright"
RUNTIME = "usr/lib/hexgenie-runtime13/"                                # in the base system: Python packages for saved jobs and for HIVE
SITES = (VENDOR, RUNTIME + "dbos/site/", RUNTIME + "hive/site/")       # folders of Python packages, each with its notice beside it
DATABASE = "usr/share/doc/troll-psycopg/copyright"
PAGES = "usr/share/doc/troll-pages/copyright"
OWNERS = "usr/share/doc/troll-private-models/copyright"                # what only the owner's private image has
# {where it is in the image: its notices}. Asked only when that piece is there.
PIECES = {
    RUNTIME + "dbos/site/psycopg_binary.libs/": (DATABASE, *(f"usr/share/doc/{p}/copyright" for p in (
        "libpq5", "libssl3t64", "libkrb5-3", "libcom-err2", "libldap2", "libsasl2-2", "libkeyutils1", "libcrypt1", "libc6"))),
    "usr/libexec/hexgenie/llama/": ("usr/share/doc/troll-llama/copyright",),
    "usr/libexec/hexgenie/codebase-memory-mcp": ("usr/share/doc/codebase-memory-mcp/copyright", "usr/share/doc/codebase-memory-mcp/THIRD_PARTY_NOTICES.md"),
    "usr/libexec/hexgenie/sculta": ("usr/share/doc/hexgenie-sculta/copyright",),
    "usr/libexec/hexgenie/troll-listen": ("usr/share/doc/troll-listen/copyright",),                    # whisper.cpp
    "usr/share/hexgenie/models/whisper-base.en/": ("usr/share/doc/troll-listen/copyright",),
    "usr/share/hexgenie/models/faster-whisper-small.en/": (OWNERS,),
    "usr/share/hexgenie/models/kokoro-en/": (OWNERS,),
    "usr/lib/hexgenie/private-dictation/": (OWNERS,),                                                  # CTranslate2
    "usr/share/troll-os/private-chat/": (OWNERS,),
    "usr/libexec/hexgenie/sd/": tuple("usr/share/doc/troll-sd/" + n for n in ("stable-diffusion.cpp.txt", "ggml.txt", "libwebm.txt", "libwebp.txt", "openssl.txt", "opus.txt")),
    "usr/share/hexgenie/models/Qwen3-Reranker-0.6B/": ("usr/share/doc/troll-reranker/copyright",),
    "usr/share/hexgenie/senses/": ("usr/share/hexgenie/senses/mediapipe-LICENSE.txt",),
    "usr/share/troll-os/gesture-lab.html": ("usr/share/doc/troll-gesture-lab/copyright",),             # MediaPipe again
    "usr/lib/hexgenie/interface/genesis/": (PAGES,),
    "usr/lib/modules/": ("usr/share/doc/troll-nvidia/copyright",),                                     # those no package owns
}
# These two are only named as Apache-2.0 by their makers, without the text. Debian has the text. A new version has to be looked at again.
BARE = {"sqlite-vec 0.1.9": "https://github.com/asg017/sqlite-vec (MIT or Apache-2.0, used here under Apache-2.0)",
        "tokenizers 0.23.3": "https://github.com/huggingface/tokenizers (Apache-2.0)"}
LIBRARIES = """The Python package psycopg-binary 3.3.10 (LGPL-3.0, its text is beside it) brings copies of these libraries, without their notices.
Debian ships the same projects, and its files below carry their notices. The copies can be other versions than Debian's.

  libpq (PostgreSQL)                                         /usr/share/doc/libpq5/copyright
  libssl, libcrypto (OpenSSL)                                /usr/share/doc/libssl3t64/copyright
  libkrb5, libk5crypto, libkrb5support, libgssapi_krb5 (MIT) /usr/share/doc/libkrb5-3/copyright
  libcom_err (MIT Kerberos and e2fsprogs)                    /usr/share/doc/libkrb5-3/copyright, /usr/share/doc/libcom-err2/copyright
  libldap, liblber (OpenLDAP)                                /usr/share/doc/libldap2/copyright
  libsasl2 (Cyrus SASL)                                      /usr/share/doc/libsasl2-2/copyright
  libkeyutils (keyutils, LGPL-2.1 or later)                  /usr/share/doc/libkeyutils1/copyright
  libcrypt (glibc or libxcrypt, LGPL-2.1 or later)           /usr/share/doc/libc6/copyright, /usr/share/doc/libcrypt1/copyright

Whoever gives this image to somebody else also has to offer the source of the LGPL parts.
"""
APACHE = "usr/share/common-licenses/Apache-2.0"
NOTICE = re.compile(r"(?i)(licen[cs]e|copying|notice|copyright)[^/]*$")
KINDS = (".jar", ".whl", ".task", ".onnx", ".safetensors", ".ko", ".ttf", ".otf", ".woff", ".woff2")
PRIVATE_MODELS = f"""Only in the private image of its owner. Not to be given to anybody else.

faster-whisper-small.en, unchanged, https://huggingface.co/Systran/faster-whisper-small.en
License: MIT, as its makers name it there.
CTranslate2 4.8.1, unchanged, https://github.com/OpenNMT/CTranslate2
License: MIT, as its package names it. The package has no licence text in it. It brings a copy of libgomp (GCC, GPL-3 with the
runtime library exception); Debian's notice for the same library is in /usr/share/doc/libgomp1/copyright.
Kokoro-82M v1.0 (ONNX) and its voice af_heart, unchanged, https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX
License: Apache-2.0. The text is in /{APACHE}
Nanbeige4.3-3B, unchanged, https://huggingface.co/Nanbeige/Nanbeige4.3-3B-GGUF
License: Apache-2.0. The text is in /{APACHE}
"""
STARTS = (b"\x7fELF", b"\0asm", b"GGUF", b"lmgg")                       # programs, web programs, and models for llama.cpp and whisper.cpp


# How a model file begins: llama.cpp, whisper.cpp and their older kinds, TensorFlow Lite, CTranslate2, PyTorch, ONNX.
MODEL = re.compile(rb"GGUF|FUGG|lmgg|tjgg|algg|fmgg|.{4}TFL3|[\x01-\x1f]\0\0\0.\0[A-Z]\w*Spec\0|\x80[\x02-\x05]\x8a\x0al\xfc\x9cF\xf9"
                   rb"|\x08[\x01-\x1f](?:\x12[\x01-\x40][ -~]{3}|\x1a[\x01-\x40][ -~]{3}|\x3a[\x80-\xff])", re.S)


def is_model(start, size):
    """start: the first 64 bytes. A safetensors file begins with the length of the JSON after it."""
    head = int.from_bytes(start[:8], "little")
    return bool(MODEL.match(start)) or 2 <= head <= min(size, 100 << 20) and re.match(rb"\{\s*\"", start[8:]) is not None


def is_model_file(path):
    with path.open("rb") as f:
        start = f.read(64)
        if is_model(start, os.fstat(f.fileno()).st_size):
            return True
        if not start.startswith(b"PK\3\4"):
            return False
        f.seek(0)
        try:
            with zipfile.ZipFile(f) as z:
                for one in z.infolist():
                    if one.filename.endswith("data.pkl"):                  # PyTorch
                        return True
                    if not one.is_dir() and not one.flag_bits & 1:
                        with z.open(one) as g:
                            if is_model(g.read(64), one.file_size):
                                return True
        except (zipfile.BadZipFile, NotImplementedError, EOFError):        # not a zip file after all, or a kind Python cannot read
            pass
    return False


def strangers(root, allowed):
    """[every model in the whole system that is not at its approved place with its approved SHA-256]. Other drives and /proc are not
    the image. A file or folder that cannot be read ends the build."""
    root, bad = Path(root), []
    disk = root.stat().st_dev
    def stop(exc):
        raise exc
    for base, folders, files in os.walk(root, onerror=stop):
        folders[:] = [d for d in folders if os.path.islink(p := os.path.join(base, d)) or os.stat(p).st_dev == disk]
        for name in files:
            f = Path(base, name)
            if f.is_symlink() or not f.is_file():
                continue
            path = f.relative_to(root).as_posix()
            if path in allowed or is_model_file(f):
                with f.open("rb") as g:
                    if hashlib.file_digest(g, "sha256").hexdigest() != allowed.get(path):
                        bad.append("a model that nobody approved for this image: " + path)
    return sorted(bad)


def rows(reranker=False, owner=False):
    """{path: text} the build adds, for pieces that brought no notice of their own into the image."""
    genesis = Path(__file__).resolve().parents[3] / "scaffold/interface/genesis"
    names = ("vendor/coach-portal/NOTICE.md", "vendor/coach-portal/cracked-glass-core.LICENSE.txt", "arena/bodies/player-hands-LICENSE.txt",
             "arena/materials/NOTICE.md", "arena/mediapipe-LICENSE.txt")
    pages = "\n\n".join(f"==== {n}\n{(genesis / n).read_text('utf-8')}" for n in names)
    out = {PAGES: "Other people's work inside the pages of Troll OS. The notices of three.js and of the font are in the pages themselves.\n\n" + pages,
           PYTHON: "Python packages whose makers put no licence text beside them.\n\n" + "".join(f"{k}: {v}\n" for k, v in BARE.items())
           + f"\nThe text of the Apache License 2.0 is in /{APACHE}\n"}
    out[DATABASE] = LIBRARIES
    if reranker:
        out["usr/share/doc/troll-reranker/copyright"] = ("Qwen3-Reranker-0.6B, unchanged, https://huggingface.co/Qwen/Qwen3-Reranker-0.6B\n"
                                                         f"License: Apache-2.0. The text is in /{APACHE}\n")
    if owner:
        out[OWNERS] = PRIVATE_MODELS
    return {k: v.replace("\r\n", "\n").encode() for k, v in out.items()}


def plain(path):
    """dpkg lists some files by their old places."""
    return re.sub(r"^(bin|sbin|lib|lib32|lib64|libx32)/", r"usr/\1/", path.strip().lstrip("/"))


def missing(root=Path("/"), least=500):
    """[what has no notice]. least: with fewer packages than that, the list was not really read."""
    root, bad = Path(root), []
    full = lambda path: (root / path).is_file() and (root / path).stat().st_size > 0
    here = {m[1] for block in (root / "var/lib/dpkg/status").read_text("utf-8").split("\n\n")
            if re.search(r"(?m)^Status: \S+ \S+ installed$", block) and (m := re.search(r"(?m)^Package: (\S+)$", block))}
    owned, lists = set(), set()
    for f in (root / "var/lib/dpkg/info").glob("*.list"):
        lists.add(f.name[:-5].partition(":")[0])
        owned.update(map(plain, f.read_text("utf-8").splitlines()))
    moved = root / "var/lib/dpkg/diversions"                              # three lines each: from, to, by whom
    names = list(map(plain, moved.read_text("utf-8").splitlines())) if moved.is_file() else []
    owned.update(to for was, to in zip(names[::3], names[1::3]) if was in owned)
    if len(here) < least or here - lists:
        raise SystemExit("the list of installed packages could not be read: " + " ".join(sorted(here - lists)[:9]))
    bad += [f"package {p}" for p in sorted(here) if not full(f"usr/share/doc/{p}/copyright")]

    known = (root / PYTHON).read_text("utf-8") if full(PYTHON) and full(APACHE) else ""
    for d in sorted(d for site in SITES for d in (root / site).glob("*.dist-info")):
        if not any(NOTICE.search(f.name) and f.is_file() and f.stat().st_size for f in d.rglob("*")):
            about = (d / "METADATA").read_text("utf-8")
            name = " ".join(re.search(rf"(?m)^{k}: (.+)$", about)[1].strip() for k in ("Name", "Version"))
            if name not in BARE or f"\n{name}: " not in known:
                bad.append("Python package " + name)

    used, folders = set(), [root / p for p in ("usr", "opt", "srv") if p == "usr" or (root / p).is_dir()]
    while folders:
        for f in folders.pop().iterdir():
            path = f.relative_to(root).as_posix()
            if f.is_symlink():
                continue
            if f.is_dir():
                folders.append(f)
            elif f.is_file() and plain(path) not in owned:
                piece = next((p for p in PIECES if path == p or p.endswith("/") and path.startswith(p)), None)
                if piece:
                    used.add(piece)
                elif not path.startswith(SITES):
                    with f.open("rb") as g:
                        if g.read(4) in STARTS or path.lower().endswith(KINDS):
                            bad.append("a program or model that nobody named: " + path)
    # What depmod makes is ours. Only a module makes that piece one of somebody else's.
    used = {p for p in used if p != "usr/lib/modules/" or any(plain(f.relative_to(root).as_posix()) not in owned for f in (root / p).rglob("*.ko"))}
    bad += [f"{p}: no {n}" for p in sorted(used) for n in PIECES[p] if not full(n)]
    return bad


if __name__ == "__main__":
    found = missing() + strangers("/", json.loads(Path(__file__).with_name("models.json").read_bytes()))
    print("\n".join(found) or "every piece has its notice, and every model its approval")
    sys.exit(1 if found else 0)
