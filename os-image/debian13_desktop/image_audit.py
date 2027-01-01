"""Focus 6 image audit: deterministic SBOM + zero-AGPL licence gate + secret scan + Genesis HTML check.

  python3 image_audit.py [--payload PAYLOAD.tar] [--out SBOM.json]

Fails closed (exit 1) on: any AGPL / Affero / 'mellow' hit in staged files, wheel metadata or Debian
copyright files; any private key or credential-shaped secret in the staged payload; a <meta
name="hg-coordinator"> tag inside the on-disk HexGenieOS.html; drift of any pinned .deb or wheel.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import payload_packager
import trixie_pins
import vendor_wheels
from common import DEBS, ROOM_INSTALL, REPORTS, SCAFFOLD, canonical, need, sha256_bytes
from common import check_build_slot, checked_output, write_output

Q_H_FILES = ("portal-board-jelly.mjs", "character-phone-sensor.mjs")

AGPL = re.compile(rb"\bAGPL(?:-?[0-9.]+)?\b|Affero|GNU AFFERO|mellow", re.I)
# Debian copyright files: mention of AGPL in any licence stanza is a hit; packages whose copyright only
# lists AGPL as an *excluded/removed* component are still flagged for human review (fail closed).
SECRETS = [
    (b"private_key", re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED |DSA )?PRIVATE KEY-----")),
    (b"aws_key", re.compile(rb"\bAKIA[0-9A-Z]{16}\b")),
    (b"github_token", re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    (b"openai_key", re.compile(rb"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b")),
    (b"anthropic_key", re.compile(rb"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    (b"nvidia_key", re.compile(rb"\bnvapi-[A-Za-z0-9_-]{30,}\b")),
    (b"slack_token", re.compile(rb"\bxox[abpr]-[A-Za-z0-9-]{10,}\b")),
]
TEXT_SUFFIX = (".py", ".sh", ".json", ".yaml", ".yml", ".toml", ".cfg", ".conf", ".txt", ".md", ".html", ".js",
               ".service", ".pth", ".ini", ".env", "")


# The bridge only checks the policy and rejects a disallowed application.
# Keep the exact byte pin even for the docstring that describes that refusal.
BRIDGE_POLICY = "usr/lib/hexgenie/scaffold/v4_forge/app_bridge.py"
SCOUT_POLICY = "usr/lib/hexgenie/scaffold/scout/screen.py"
PINNED_POLICY_FILES = {
    BRIDGE_POLICY: "fe15ebc01b6ec4e56609d95f80710bb01864764a912c84037d7289edd11deec3",
    SCOUT_POLICY: "a81d5f1e748f79bcf33f3126271e86c47d5be5f3ed9e0995fe140dd8fba78f29",
    "usr/lib/hexgenie/scaffold/adapters_factory/media_3d.py":
        "82bd3fee20bfbb3d5d584a83eedfcd4658395dfb0bdec58908c306c17d35b99d",
}
POLICY = re.compile(rb"never[ -]bundl", re.I)
# Exact verbatim MPL-2.0 s1.12 definition of "Secondary License" (no wildcard matching).
MPL_SECONDARY = re.compile(
    rb'"Secondary\s+License"\s+means\s+either\s+the\s+GNU\s+General\s+Public\s+License,\s+'
    rb'Version\s+2\.0,\s+the\s+GNU\s+Lesser\s+General\s+Public\s+License,\s+Version\s+2\.1,\s+'
    rb'the\s+GNU\s+Affero\s+General\s+Public\s+License,\s+Version\s+3\.0,\s+or\s+any\s+later\s+'
    rb'versions\s+of\s+those\s+licenses\.',
    re.S,
)


def scan_agpl(name: str, blob: bytes, policy: list | None = None, *, origin: int | None = None):
    hits = []
    pinned_ok = (
        policy is not None
        and name in PINNED_POLICY_FILES
        and sha256_bytes(blob) == PINNED_POLICY_FILES[name]
    )
    for m in AGPL.finditer(blob):
        ctx_b = blob[max(0, m.start() - 60): m.end() + 60]
        wide_ctx = blob[max(0, m.start() - 120): m.end() + 120]
        row = {"path": name, "match": m.group(0).decode("utf-8", "replace"),
               "context": ctx_b.decode("utf-8", "replace").replace("\n", " ")}
        if origin is not None:
            row["offset"] = origin + m.start()
        bridge_doc = name == BRIDGE_POLICY and b"Zero AGPL entries in app_bridge.yaml (D13)." in ctx_b
        scout_guard = (
            name == SCOUT_POLICY
            and b'require("agpl" not in licence, "Its licence is AGPL, which Troll OS does not ship.")' in wide_ctx
        )
        if (pinned_ok and b"mellow" not in m.group(0).lower()
                and (bridge_doc or scout_guard or POLICY.search(wide_ctx))):
            policy.append(row)
        else:
            hits.append(row)
    return hits


def owner_exceptions(files):
    """Owner-approved AGPL coach-app modules built into HexGenieOS.html (rulings Q-H, D-LOCAL-ROOTS-ALL)."""
    notice = SCAFFOLD / "interface/genesis/vendor/coach-portal/NOTICE.md"
    rows = re.findall(r"(?m)^\| `([^`]+\.mjs)` \| `([^`]+)` \| `([0-9a-f]{64})` \|$", notice.read_text("utf-8"))
    html = files.get("usr/lib/hexgenie/interface/genesis/HexGenieOS.html", b"")
    agpl = []
    for f, src, sha in rows:
        blob = (notice.parent / f).read_bytes()
        if AGPL.search(blob):
            agpl.append({"file": f, "source": "coach-app@16618a6:" + src, "sha256": sha,
                         "sha256_matches_notice": sha256_bytes(blob) == sha,
                         "named_in_q_h": f in Q_H_FILES})
    return {"bundled_in": "usr/lib/hexgenie/interface/genesis/HexGenieOS.html",
            "html_sha256": sha256_bytes(html),
            "room_html_sha256": sha256_bytes(files.get("usr/lib/hexgenie/interface/genesis/HomeRoom.html", b"")),
            "rulings": ["Q-H", "D-LOCAL-ROOTS-ALL"],
            "agpl_owner_modules": agpl,
            "caveat": "Q-H names only portal-board-jelly.mjs and character-phone-sensor.mjs; the broader "
                      "D-LOCAL-ROOTS-ALL text covers owner coach-app files generally. Not Mellow; owner to confirm."}


def scan_secrets(name: str, blob: bytes):
    out = []
    for label, rx in SECRETS:
        if rx.search(blob):
            out.append({"path": name, "kind": label.decode()})
    return out


CHUNK = 4 << 20
OVERLAP = 4096  # longer than any AGPL / secret match plus the 60-byte context window


# A line of Base64 in Home Room spells a licence abbreviation by chance.
# These three canonical payloads were identified in spatial/pack-lock.json
# and spatial/boards/inventory.json. Keep scanning *all* the HTML including
# those bytes, scan the decoded files too, and report the exact collisions.
_ROOM_ASSETS = {
    "loki-full": (2564600, "7faa9eeadfa8975442d11bcb19ad9f858187561b6267c08748ba6d01bf5d6932", b"AGpL2"),
    "loki-lean": (1114532, "6d120447552cacf44de668b919d0f10478df47ee8aa30f4ba74c0d36d9af08ef", b"AGpL2"),
    "relief-hera-scenes": (504544, "3e4d5c3dee86ba44efe21483d0e3b7ecd53652e50dc253371068f419bf4357cd", b"AGpl"),
}


def _room_collisions(blob):
    reviewed = {}
    for asset, (size, digest, expected) in _ROOM_ASSETS.items():
        tag = f'<template id="{asset}">'.encode("ascii")
        at = blob.find(tag)
        if at < 0 or blob.find(tag, at + 1) >= 0:
            continue
        start = at + len(tag)
        end = start + 4 * ((size + 2) // 3)
        if not blob.startswith(b"</template>", end):
            continue
        encoded = blob[start:end]
        try:
            raw = base64.b64decode(encoded, validate=True)
        except ValueError:
            continue
        if len(raw) != size or sha256_bytes(raw) != digest or base64.b64encode(raw) != encoded:
            continue
        if scan_agpl(asset, raw) or scan_secrets(asset, raw):
            continue  # The original encoded hit stays blocking.
        matches = list(AGPL.finditer(encoded))
        if len(matches) == 1 and matches[0].group() == expected:
            offset = start + matches[0].start()
            reviewed[offset] = {"asset": asset, "sha256": digest, "bytes": size,
                                "match": expected.decode("ascii"), "offset": offset}
    return reviewed


# Reviewed v0.13.0 portable Linux CLI. The dictionary contains one lower-case
# token between other alphabetic entries. The MIT licence and all third-party
# notices are scanned separately. New binaries need their own review.
CBM_DICTIONARY_SHA = "5de0b8c9dcf511fe1960c5f42f1b06f3bb9426a3a1beb5e7b3c7bb12567b090e"
CBM_DICTIONARY_OFFSET = 24435651


def cbm_dictionary_match(name, blob, offset, match):
    before = b"\0affection\0affects\0affen\0"
    after = b"affero\0affid\0affidavit\0affili\0"
    return (name == payload_packager.CBM_CLI and offset == CBM_DICTIONARY_OFFSET
            and match == "affero" and blob[offset-len(before):offset+len(after)] == before + after
            and sha256_bytes(blob) == CBM_DICTIONARY_SHA)


# In the MIT picture library this is vocabulary entry 129575, between "signale"
# and the next token. Require a report, exact bytes, path, digest and offset.
SD_VOCAB_SHA = "ae5a696e4e1bb411a63de0c308f841d38ecc1716b48d3bd94d5dc1f0c191a9b1"
SD_VOCAB_OFFSET = 46687021


def sd_vocab_match(name, blob, offset, match):
    before = b'"signale":129574,"\xe2\x96\x81'
    after = b'mellow":129575,"\xe8\x87\xb4\xe5\x8a\x9b":129576,'
    return (name == payload_packager.SD_DIR + "libstable-diffusion.so" and offset == SD_VOCAB_OFFSET
            and match == "mellow" and blob[offset-len(before):offset+len(after)] == before + after
            and sha256_bytes(blob) == SD_VOCAB_SHA)


def check_cbm_members(members):
    seen = set()
    for member in members:
        if member.name not in payload_packager.CBM_PATHS.values():
            continue
        need(member.name not in seen and member.isfile() and member.uid == member.gid == 0
             and member.mode == payload_packager.mode_for(member.name), "unsafe Codebase Memory payload member")
        seen.add(member.name)


def scan_chunked(name: str, blob: bytes, policy: list | None = None, *, stats=None):
    """Scan every byte of a large blob in bounded overlapping chunks (no size-based skip)."""
    agpl, secrets, seen = [], [], set()
    reviewed = _room_collisions(blob) if name == ROOM_INSTALL and stats is not None else {}
    for off in range(0, len(blob), CHUNK):
        origin = max(0, off - OVERLAP)
        part = blob[origin:off + CHUNK + OVERLAP]
        for h in scan_agpl(name, part, policy, origin=origin):
            offset = h.pop("offset")
            if stats is not None and cbm_dictionary_match(name, blob, offset, h["match"]):
                stats["cbm_dictionary_match"] = dict(path=name, offset=offset, match=h["match"],
                                                     sha256=CBM_DICTIONARY_SHA)
                continue
            if stats is not None and sd_vocab_match(name, blob, offset, h["match"]):
                stats["sd_vocab_match"] = dict(path=name, offset=offset, match=h["match"], sha256=SD_VOCAB_SHA)
                continue
            if offset in reviewed and reviewed[offset]["match"] == h["match"]:
                row = reviewed[offset]
                if row not in stats.setdefault("room_encoding_matches", []):
                    stats["room_encoding_matches"].append(row)
                continue
            key = (offset, h["match"])
            if key not in seen:
                seen.add(key)
                agpl.append(h)
        for s in scan_secrets(name, part):
            if s not in secrets:
                secrets.append(s)
    return agpl, secrets


def _vendor_mpl_stripped(name: str, blob: bytes) -> bytes:
    """Strip verbatim MPL-2.0 s1.12 Secondary License definition only in vendored licence notices."""
    if name.startswith("usr/lib/hexgenie/vendor/"):
        fname = Path(name).name.upper()
        if any(tok in fname for tok in ("LICENSE", "COPYING", "NOTICE")):
            return MPL_SECONDARY.sub(b" ", blob)
    return blob


def audit_files(files: dict[str, bytes], policy: list | None = None, stats: dict | None = None):
    agpl, secrets, licences = [], [], {}
    for name, blob in sorted(files.items()):
        agpl_blob = _vendor_mpl_stripped(name, blob)
        if len(blob) >= CHUNK:  # large files are scanned too (chunked), never skipped
            if agpl_blob is blob:
                a, s = scan_chunked(name, blob, policy, stats=stats)
            else:
                a, _ = scan_chunked(name, agpl_blob, policy, stats=stats)
                _, s = scan_chunked(name, blob, policy, stats=stats)
            agpl += a
            secrets += s
            if stats is not None:
                stats["large_files_scanned"] = stats.get("large_files_scanned", 0) + 1
        else:
            agpl += scan_agpl(name, agpl_blob, policy)
            secrets += scan_secrets(name, blob)
        if name.endswith(".dist-info/METADATA"):
            text = blob.decode("utf-8", "replace")
            dist = re.search(r"(?m)^Name: (.+)$", text)
            lic = re.findall(r"(?m)^(?:License-Expression|License|Classifier: License :: .*?)(?:: )?(.+)$", text)
            licences[dist.group(1).strip() if dist else name] = sorted(set(l.strip()[:80] for l in lic))[:4]
    return agpl, secrets, licences


HG_META = re.compile(rb"<\s*meta\b[^>]*\bname\s*=\s*['\"]?hg-coordinator['\"]?", re.I)


PAGES = ("usr/lib/hexgenie/interface/genesis/HexGenieOS.html", "usr/lib/hexgenie/interface/genesis/HomeRoom.html")


def html_meta(files):
    """hg-coordinator meta count over every shipped page (flat desk and the kiosk's Home Room)."""
    total = 0
    for page in PAGES:
        need(files.get(page), page.rsplit("/", 1)[-1] + " missing from payload")
        total += len(HG_META.findall(files[page]))
    return total


def room_matches_pin(files, pin=None) -> bool:
    """The shipped HomeRoom.html is the pinned build (size and sha256), whatever put it in the payload."""
    try:
        payload_packager.room_blob_matches(files.get(ROOM_INSTALL, b""), Path(pin or common.ROOM_PIN))
    except ValueError:
        return False
    return True


def deb_copyright(deb: Path):
    """Return the package's /usr/share/doc/<pkg>/copyright bytes without unpacking to disk."""
    out = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(deb)], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(out)) as t:
        for m in t.getmembers():
            if m.isfile() and re.fullmatch(r"\./usr/share/doc/[^/]+/copyright", m.name):
                return t.extractfile(m).read()
    return b""


SOF_NOTICE_SHA256 = "f769db7d9007c9e2c6aaa4076fc6604e771c88c685c2fda4045e0d0ab11ffc06"


def firmware_notice(name, raw):
    need(name == "firmware-sof-signed" and sha256_bytes(raw) == SOF_NOTICE_SHA256,
         "unreviewed firmware or missing SOF copyright notice")
    return {"notice_sha256": SOF_NOTICE_SHA256, "notice_path": "/usr/share/doc/" + name + "/copyright",
            "status": "local image only", "redistribution": "requires release review"}


_SPEECH_NOTICE = "bf721eede49d50f84bd2c50f96888629ced572b66ad4087c7a224c4a5e1193bb"
LOCAL_NOTICES = {
    "pocketsphinx-en-us": "91659750a0e32efdc83de917f3012cff154e1fefabacf48228bb4993becda8d7",
    "espeak-ng": _SPEECH_NOTICE, "espeak-ng-data": _SPEECH_NOTICE, "libespeak-ng1": _SPEECH_NOTICE,
    "libpcaudio0": "05fdc049b7fb1b6f1f7013e5c68d0ddff2447cb5afcc215fb8c09155169bc41b",
    "libsonic0": "c69b1356c1cd6695efdb5562f09e748e89dde311f3b8bf7beb030f46fa09e548",
    "python3-psutil": "4dcac00171a77778be39f295a97d8471c99e68e77b53eab1445611a9ebb1c6ef",
}


def local_notice(name, raw):
    need(raw and name in LOCAL_NOTICES and sha256_bytes(raw) == LOCAL_NOTICES[name],
         "local tools copyright notice changed or missing")
    need(not scan_agpl(f"deb:{name}/copyright", raw), "local tools notice failed the image licence gate")
    return {"notice_sha256": LOCAL_NOTICES[name], "notice_path": f"/usr/share/doc/{name}/copyright",
            "status": "local image only", "redistribution": "requires release review"}


def audit_debs(lock: dict, debs: Path = DEBS, with_copyright: bool = True):
    trixie_pins.verify_cache(lock, debs)
    rows, hits = [], []
    for p in lock["packages"]:
        lic = []
        notice = {}
        if with_copyright or p["component"] == "non-free-firmware" or p["name"] in trixie_pins.LOCAL_EXTRA:
            cp = deb_copyright(trixie_pins.package_path(p, debs))
            if p["name"] in trixie_pins.LOCAL_EXTRA:
                notice = local_notice(p["name"], cp)
            if p["component"] == "non-free-firmware":
                notice = firmware_notice(p["name"], cp)
            lic = sorted(set(m.decode("utf-8", "replace").strip() for m in
                             re.findall(rb"(?m)^License: *([^\n]+)$", cp)))[:12]
            for h in scan_agpl(f"deb:{p['name']}/copyright", MPL_SECONDARY.sub(b" ", cp)):
                hits.append(h)
        hits += scan_agpl(f"deb-name:{p['name']}", p["name"].encode())
        rows.append({"name": p["name"], "version": p["version"], "arch": p["arch"], "sha256": p["sha256"],
                     "licenses": lic, "component": p["component"], **notice})
    return rows, hits


def run(payload: Path | None, with_copyright=True):
    check_build_slot()
    lock = trixie_pins.image_lock()
    vlock = json.loads(vendor_wheels.VLOCK.read_text("utf-8"))
    vendor_wheels.check(vlock)
    if payload is not None:
        need(payload.is_file() and not payload.is_symlink() and payload.resolve() == payload.absolute(),
             "expected a regular payload archive")
        with tarfile.open(payload) as t:
            check_cbm_members(t.getmembers())
            files = {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}
    else:
        files = {p: b for p, (b, _s) in payload_packager.entries().items()}
    local_tools = lock["lock_sha256"] == trixie_pins.LOCAL_LOCK_SHA
    expected = (trixie_pins.LOCAL_LOCK_SHA + "\n").encode("ascii") if local_tools else None
    need(files.get(trixie_pins.LOCAL_RECEIPT) == expected, "local tools receipt differs from the selected image")
    filters = files.get(payload_packager.DPKG_FILTER, b"")
    if local_tools:
        need(filters.endswith(payload_packager.SPEECH_DOC), "incomplete speech package file filter")
    else:
        need(payload_packager.SPEECH_DOC not in filters, "unexpected private speech package file filter")
    policy, stats = [], {}
    agpl, secrets, licences = audit_files(files, policy, stats)
    deb_rows, deb_hits = audit_debs(lock, with_copyright=with_copyright)
    meta = html_meta(files)
    sbom = {
        "schema": "hexgenie.focus6.sbom.v1",
        "debian": {"suite": "trixie", "lock_sha256": lock["lock_sha256"], "count": len(deb_rows), "packages": deb_rows,
                   "components": lock["components"]},
        "firmware": [r for r in deb_rows if r["component"] == "non-free-firmware"],
        "wheels": [{k: w[k] for k in ("name", "version", "filename", "sha256", "license")} for w in vlock["wheels"]],
        "wheel_metadata_licenses": licences,
        "standalone_engines": payload_packager.checked_engines(files),
        "payload": {"files": len(files),
                    "manifest_sha256": sha256_bytes(canonical({p: sha256_bytes(b) for p, b in sorted(files.items())}))},
    }
    if local_tools:
        sbom["release_hold"] = {
            "scope": "local image only", "redistribution": "blocked pending review",
            "reasons": ["Resolve the libpcaudio0 GPL and LGPL notice discrepancy.",
                        "The PocketSphinx English exception is only for the private D: test image.",
                        "Review the corresponding source and GPL source offer before redistribution."]}
    sbom["sbom_sha256"] = sha256_bytes(canonical(sbom))
    result = {"agpl_hits": agpl + deb_hits, "secret_hits": secrets, "hg_coordinator_meta_in_html": meta,
              "debian_packages": len(deb_rows), "wheels": len(vlock["wheels"]), "payload_files": len(files),
              "sbom_sha256": sbom["sbom_sha256"], "agpl_policy_mentions": policy,
              "mellow_hits": sum("mellow" in h["match"].lower() for h in agpl + deb_hits),
              "owner_agpl_exception": owner_exceptions(files),
              "room_encoding_matches": stats.get("room_encoding_matches", []),
              "cbm_dictionary_match": stats.get("cbm_dictionary_match"),
              "sd_vocab_match": stats.get("sd_vocab_match"),
              "large_files_scanned": stats.get("large_files_scanned", 0),
              "room_matches_pin": room_matches_pin(files)}
    result["copyright_scanned"] = with_copyright  # --no-copyright can never certify a pass
    result["pass"] = bool(with_copyright and not result["agpl_hits"] and not secrets and meta == 0
                          and result["room_matches_pin"])
    return result, sbom


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=REPORTS / "focus6-sbom.json")
    ap.add_argument("--no-copyright", action="store_true", help="skip per-.deb copyright scan (no dpkg-deb)")
    a = ap.parse_args(argv)
    checked_output(a.out)
    if a.out.parent == REPORTS:
        need(REPORTS.is_dir() and REPORTS.resolve() == REPORTS,
             "build the fresh isolated slot first, or specify --out for preflight")
    result, sbom = run(a.payload, with_copyright=not a.no_copyright)
    write_output(a.out, json.dumps(sbom, indent=1, sort_keys=True).encode("utf-8"))
    result["sbom"] = str(a.out)
    print(json.dumps(result, indent=1, sort_keys=True))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
