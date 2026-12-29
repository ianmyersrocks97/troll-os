"""Everything of other people's in the image has its licence notice there too. builder.sh runs this inside the finished system:

  python3 -IB licences.py        lists what has no notice, and ends with 1

A Debian package answers with its own copyright file. Everything that came in without a package has to be named in PIECES, or be
a Python package with its notice beside it. A program or model that nobody named is a fault too, so a new piece cannot slip in.
This looks for the notices. Whether a licence allows giving the image to somebody is for a person to read."""
import re
import sys
from pathlib import Path

VENDOR, PYTHON = "usr/lib/hexgenie/vendor/", "usr/share/doc/troll-python/copyright"
RUNTIME = "usr/lib/hexgenie-runtime13/"                                # in the base system: Python packages for saved jobs and for HIVE
SITES = (VENDOR, RUNTIME + "dbos/site/", RUNTIME + "hive/site/")       # folders of Python packages, each with its notice beside it
DATABASE = "usr/share/doc/troll-psycopg/copyright"
PAGES = "usr/share/doc/troll-pages/copyright"
# {where it is in the image: its notices}. Asked only when that piece is there.
PIECES = {
    RUNTIME + "dbos/site/psycopg_binary.libs/": (DATABASE, *(f"usr/share/doc/{p}/copyright" for p in (
        "libpq5", "libssl3t64", "libkrb5-3", "libcom-err2", "libldap2", "libsasl2-2", "libkeyutils1", "libcrypt1", "libc6"))),
    "usr/libexec/hexgenie/llama/": ("usr/share/doc/troll-llama/copyright",),
    "usr/libexec/hexgenie/codebase-memory-mcp": ("usr/share/doc/codebase-memory-mcp/copyright", "usr/share/doc/codebase-memory-mcp/THIRD_PARTY_NOTICES.md"),
    "usr/libexec/hexgenie/sculta": ("usr/share/doc/hexgenie-sculta/copyright",),
    "usr/libexec/hexgenie/troll-listen": ("usr/share/doc/troll-listen/copyright",),                    # whisper.cpp
    "usr/share/hexgenie/models/whisper-base.en/": ("usr/share/doc/troll-listen/copyright",),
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
STARTS = (b"\x7fELF", b"\0asm", b"GGUF", b"lmgg")                       # programs, web programs, and models for llama.cpp and whisper.cpp


def rows(reranker=False):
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
    found = missing()
    print("\n".join(found) or "every piece has its notice")
    sys.exit(1 if found else 0)
