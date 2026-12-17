"""Builder6 offline cross-checks. Nothing in this module starts a VM."""
import base64
import hashlib
import json
import lzma
from pathlib import Path
import re
import tarfile
import textwrap
import guest as b6


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("ascii")


def unique(pairs):
    out = {}
    for name, value in pairs:
        need(name not in out, "duplicate key")
        out[name] = value
    return out


def parse(data):
    return json.loads(data, object_pairs_hook=unique)


def pin(path, digest, size=None):
    need(path.resolve(strict=True) == path and path.is_file()
         and (size is None or path.stat().st_size == size), "source path " + path.name)
    with path.open("rb") as f:
        need(hashlib.file_digest(f, "sha256").hexdigest() == digest, "source pin " + path.name)


def roster(mirror):
    """Reproduce debootstrap 1.0.141's trixie minbase policy from signed Packages."""
    with mirror.open("rb") as source:
        b6.b6_source(source)
        with tarfile.open(fileobj=source, mode="r:") as archive:
            xz = archive.extractfile("mirror/debian/dists/trixie/main/binary-amd64/Packages.xz").read()
            need(sha(xz) == "be3d7d96a040eda0505c1808cccc67f183bbc05dff0842c50f88e6c396557412", "xz")
            packages = lzma.decompress(xz)
            need(sha(packages) == "2efd6103f013081f8118f4c9f228739bc97bff2e4e1de496f80458c7e72a24ac",
                 "index")
            inventory = hashlib.sha256()
            available = {}
            previous = ""
            for member in archive:
                b6.b6_member(member, previous)
                previous = member.name
                with archive.extractfile(member) as f:
                    digest = hashlib.file_digest(f, "sha256").hexdigest()
                inventory.update(f"{member.name}\0{member.size}\0{digest}\n".encode("ascii"))
                available[member.name] = (digest, member.size)
            need(inventory.hexdigest() == b6.B6_INVENTORY and len(available) == 391, "mirror contents")
    # debootstrap follows the first alternative, strips architecture/version and
    # ignores virtual names absent from the index. It excludes usrmerge on trixie.
    fields = re.compile(rb"(?m)^(Package|Priority|Depends|Pre-Depends|Filename|SHA256|Size): (.*)$")
    table, ambiguous, selected = {}, set(), {b"apt"}
    for block in packages.split(b"\n\n"):
        row = dict(fields.findall(block))
        if b"Package" in row:
            name = row[b"Package"]
            if name in table:
                ambiguous.add(name)
            if row.get(b"Priority") == b"required":
                selected.add(name)
            table[name] = row
    remaining = list(selected)
    while remaining:
        row = table[remaining.pop()]
        for key in (b"Depends", b"Pre-Depends"):
            for term in row.get(key, b"").split(b","):
                dep = re.split(rb"[|(:]", term, 1)[0].strip()
                if dep in table and dep != b"usrmerge" and dep not in selected:
                    selected.add(dep)
                    remaining.append(dep)
    need(not ambiguous & selected, "ambiguous minbase package")
    for name in selected:
        row = table[name]
        need(available.get("mirror/debian/" + row[b"Filename"].decode("ascii"))
             == (row[b"SHA256"].decode("ascii"), int(row[b"Size"])), "missing minbase archive")
    need(len(selected) == 78 and sha(b"\n".join(sorted(selected)) + b"\n") == b6.B6_NAMES, "minbase list")
    return [x.decode("ascii") for x in sorted(selected)]


OLD = "4ab5d4b6a043ee743ce4dbad92f7a3c6"
OLD_BOOT = "c0468295-d38c-48d5-8079-481ffc056073"
SEED = "0be85afff7357cbcb36a7fe0db0ace67f1fa0886634584ba923dbd39c9a79082"
ORACLE = "d4a6a81b17b4359c122a18aa9918e5f9e880d40857dc8872172dbf2aed263f48"
OBSERVED = "219e9733a8713b38584ed1cb9edb6fb1f822cdba6e3f3eef38cc4c3a42fc33cf"


def challenge(value):
    need(type(value) is str and re.fullmatch("[a-f0-9]{32}", value) and value not in (OLD, "0" * 32),
         "challenge")


def make_seed(builder5, token):
    challenge(token)
    raw = (builder5 / "checked-seed.json").read_bytes()
    need(sha(raw) == SEED and raw.count(OLD.encode()) == 5, "seed pin")
    data = parse(raw.replace(OLD.encode(), token.encode()))
    script = Path(__file__).with_name("guest.py").read_text(encoding="ascii")
    need("HX_UNPACK" not in script, "heredoc")
    body = data["user-data"]
    anchor = "\n    guest()\n    HX_UNPACK\n"
    need(body.count(anchor) == 1 and body.count("      configure(media)\n") == 1, "seed anchors")
    # Existing guest() calls configure(media) and emits the pinned lb evidence.
    # Couple the extra step to the successful branch, inside that same Python process.
    addition = "\n     assert msg['passed']\n     b6_closure(msg['challenge'],msg['boot_id'])\n\n"
    entry = "\n    b6_checkpoint('layout')\n    b6_layout()"
    body = body.replace(anchor, addition + textwrap.indent(script, "    ") + entry + anchor)
    code = textwrap.dedent(body.split("<<'HX_UNPACK'\n")[1].split("\n    HX_UNPACK\n")[0])
    compile(code, "<NoCloud:builder6>", "exec")
    data["user-data"] = body
    need(set(data) == {"user-data", "meta-data"} and all(v.isascii() and 0 < len(v) < 128000
         for v in data.values()) and token in data["meta-data"] and OLD not in body, "seed bounds")
    return data


def baseline(builder5, token, boot_id):
    challenge(token)
    need(type(boot_id) is str and boot_id != OLD_BOOT and re.fullmatch(
        "[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", boot_id), "boot id")
    def current(name, ref):
        raw = (builder5 / name).read_bytes()
        need(sha(raw) == ref, "oracle " + name)
        return parse(raw.replace(OLD.encode(), token.encode()).replace(OLD_BOOT.encode(), boot_id.encode()))
    oracle = current("verified.json", ORACLE)
    return {"HIVE_W14_V1": oracle["sql"], "HX_DEB": oracle["debian"], "HX_LB": oracle["configuration"],
            "HX_ENV": current("host-observed.json", OBSERVED)["environment"]}


def markers(raw):
    need(type(raw) is bytes and len(raw) <= 4194304 and raw.count(b"HIVE_W14_") == 1
         and b"kernel panic" not in raw.lower() and b"Traceback (most recent call last)" not in raw,
         "serial bounds")
    rows = {}
    for name in ("HIVE_W14_V1", "HX_ENV", "HX_DEB", "HX_LB", "HX_B6"):
        prefix = name.encode() + b":"
        match = re.search(rb"^" + prefix + rb"([A-Za-z0-9+/=]{4,3060})\r?\n", raw, re.M)
        need(match and raw.count(prefix) == 1, "marker " + name)
        decoded = base64.b64decode(match[1], validate=True)
        row = parse(decoded)
        need(base64.b64encode(decoded) == match[1] and type(row) is dict
             and (name != "HIVE_W14_V1" or canonical(row) == decoded), "marker encoding")
        rows[name] = row
    return rows


def check(raw, builder5, token, names):
    rows = markers(raw)
    boot_id = rows["HIVE_W14_V1"].get("boot_id")
    expected = baseline(builder5, token, boot_id)
    free = rows["HX_ENV"].get("root_free")
    need(type(free) is int and free > 1800000000, "disk")
    expected["HX_ENV"]["root_free"] = free
    # live-build's normal output includes the current time. Only its digest varies.
    log = rows["HX_LB"]["config"]["stdout"]
    need(re.fullmatch("[a-f0-9]{64}", log), "config log")
    expected["HX_LB"]["config"]["stdout"] = log
    for key, reference in expected.items():
        need(canonical(rows[key]) == canonical(reference), "baseline " + key)
    result = rows["HX_B6"]
    need(result.get("signer") in b6.B6_SIGNERS and all(re.fullmatch("[a-f0-9]{64}", result[k])
         for k in ("stdout_sha256", "stderr_sha256")), "resolver evidence")
    need(len(names) == 78 and sha(("\n".join(names) + "\n").encode("ascii")) == b6.B6_NAMES, "expected roster")
    fixed = dict(challenge=token, boot_id=boot_id, uid=65534, gid=65534, network=["lo"], exit=0,
                 inventory=b6.B6_INVENTORY, source=b6.B6_MEDIA, target_removed=True, read_only=True,
                 names_sha256=b6.B6_NAMES, packages=names, count=78, signer=result["signer"],
                 stdout_sha256=result["stdout_sha256"], stderr_sha256=result["stderr_sha256"])
    need(canonical(result) == canonical(fixed), "resolver result")
    return rows


def verify_stream(raw, builder5, token, names):
    good = check(raw, builder5, token, names)
    controls = []
    for key in good:
        record = re.search(rb"^" + key.encode() + rb":[^\n]*\n", raw, re.M)[0]
        for condition, buf in (("duplicate", raw + record), ("missing", raw.replace(record, b""))):
            try:
                check(buf, builder5, token, names)
            except ValueError:
                controls.append(key + "-" + condition)
            else:
                raise ValueError("negative control failed")
    try:
        check(raw, builder5, "1" * 32 if token != "1" * 32 else "2" * 32, names)
    except ValueError:
        controls.append("stale")
    else:
        raise ValueError("stale control failed")
    return dict(rows=good, rejected=controls)
