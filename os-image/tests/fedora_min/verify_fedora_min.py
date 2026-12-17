"""Strict offline verifier for Fedora 44 bootc minimal-candidate METADATA (stdlib only).

Run: python -I -B verify_fedora_min.py [--meta DIR] [--json]
Reads only small metadata already saved under the meta dir. No network, no image layers, no signing,
no legal conclusion (D13: nothing AGPL ships; counsel signs). Exit 0 = consistent and no blocker,
1 = a check FAILED, 2 = consistent but hard prerequisites for a signed offline trial remain (BLOCKED).
"""
import base64, hashlib, json, os, re, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_FILE = 32 * 1024 * 1024
DIG = re.compile(r"^sha256:[0-9a-f]{64}$")
OCI_INDEX = "application/vnd.oci.image.index.v1+json"
OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
OCI_CONFIG = "application/vnd.oci.image.config.v1+json"
LAYER_OK = {"application/vnd.oci.image.layer.v1.tar+gzip", "application/vnd.oci.image.layer.v1.tar+zstd"}
COSIGN_SIG = "application/vnd.dev.cosign.simplesigning.v1+json"
SLSA_V02 = "https://slsa.dev/provenance/v0.2"


class Report:
    def __init__(self):
        self.rows = []

    def add(self, cid, status, detail=""):
        assert status in ("PASS", "FAIL", "UNVERIFIED", "BLOCKER", "INFO")
        self.rows.append({"id": cid, "status": status, "detail": detail})

    def check(self, cid, ok, detail=""):
        self.add(cid, "PASS" if ok else "FAIL", detail)
        return ok

    @property
    def failed(self):
        return [r for r in self.rows if r["status"] == "FAIL"]

    @property
    def open_items(self):
        return [r for r in self.rows if r["status"] in ("UNVERIFIED", "BLOCKER")]


def dig(b):
    return "sha256:" + hashlib.sha256(b).hexdigest()


def read(meta, rel):
    """Bounded read; path must stay inside meta (no traversal, no symlink escape)."""
    p = os.path.realpath(os.path.join(meta, rel))
    root = os.path.realpath(meta)
    if os.path.commonpath([p, root]) != root:
        raise ValueError("path escapes metadata dir: " + rel)
    if os.path.getsize(p) > MAX_FILE:
        raise ValueError("file too large: " + rel)
    with open(p, "rb") as f:
        return f.read()


def jload(b):
    def no_dup(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                raise ValueError("duplicate JSON key " + k)
            d[k] = v
        return d
    return json.loads(b.decode("utf-8"), object_pairs_hook=no_dup)


def pinned(rep, meta, cid, pin):
    """Read file and require sha256(raw bytes) == pinned digest. Returns bytes or None."""
    try:
        b = read(meta, pin["file"])
    except (OSError, ValueError) as e:
        rep.add(cid, "FAIL", "unreadable: %s" % e)
        return None
    ok = rep.check(cid + ".digest", dig(b) == pin["digest"], "%s %s" % (pin["file"], dig(b)))
    return b if ok else None


# ---- OpenPGP public key fingerprint (v4) ------------------------------------------------------
def _crc24(data):
    crc = 0xB704CE
    for byte in data:
        crc ^= byte << 16
        for _ in range(8):
            crc <<= 1
            if crc & 0x1000000:
                crc ^= 0x1864CFB
    return crc & 0xFFFFFF


def pgp_info(armored):
    """Return (fingerprint_hex_upper, [user ids]) of the first v4 public key; verifies armor CRC."""
    lines = armored.decode("ascii").replace("\r", "").split("\n")
    if lines[0].strip() != "-----BEGIN PGP PUBLIC KEY BLOCK-----":
        raise ValueError("not an armored public key")
    i = 1
    while lines[i].strip():  # armor headers end at a blank line
        i += 1
    body, crc = [], None
    for ln in lines[i + 1:]:
        if ln.startswith("-----END"):
            break
        if ln.startswith("="):
            crc = base64.b64decode(ln[1:])
        elif ln.strip():
            body.append(ln.strip())
    raw = base64.b64decode("".join(body), validate=True)
    if crc is None or int.from_bytes(crc, "big") != _crc24(raw):
        raise ValueError("armor CRC24 missing or wrong")
    pos, fpr, uids = 0, None, []
    while pos < len(raw):
        h = raw[pos]
        pos += 1
        if not h & 0x80:
            raise ValueError("bad packet header")
        if h & 0x40:
            tag, o = h & 0x3F, raw[pos]
            if o < 192:
                n, pos = o, pos + 1
            elif o < 224:
                n, pos = ((o - 192) << 8) + raw[pos + 1] + 192, pos + 2
            elif o == 255:
                n, pos = int.from_bytes(raw[pos + 1:pos + 5], "big"), pos + 5
            else:
                raise ValueError("partial lengths unsupported")
        else:
            tag, lt = (h >> 2) & 0xF, h & 3
            w = {0: 1, 1: 2, 2: 4}.get(lt)
            if w is None:
                raise ValueError("indeterminate length unsupported")
            n, pos = int.from_bytes(raw[pos:pos + w], "big"), pos + w
        pkt = raw[pos:pos + n]
        if len(pkt) != n:
            raise ValueError("truncated packet")
        pos += n
        if tag == 6 and fpr is None:
            if pkt[0] != 4:
                raise ValueError("only v4 keys supported")
            fpr = hashlib.sha1(b"\x99" + len(pkt).to_bytes(2, "big") + pkt).hexdigest().upper()
        elif tag == 13:
            uids.append(pkt.decode("utf-8"))
    if fpr is None:
        raise ValueError("no public key packet")
    return fpr, uids


# ---- budget -----------------------------------------------------------------------------------
def budget(b, candidate_layers, use_bib=True, expanded=0):
    """Arithmetic only. Compressed bytes are the staged transport; `expanded` (bytes) is unmeasured."""
    staged = candidate_layers + b["context"] + (b["bib_compressed"] if use_bib else 0)
    base = b["preserved_old"] + b["overlay"] + b["target"]
    total = base + staged + expanded
    t_max = b["target"] - (total - b["cap"])  # largest target disk that still fits at the old overlay
    return {"staged": staged, "total_before_staging": base, "excess_before_staging": base - b["cap"],
            "total_with_staging": total, "deficit_with_staging": total - b["cap"],
            "max_target_bytes": t_max, "fits_at_10GiB_target": t_max >= 10 * 2**30,
            "margin_at_10GiB_target": t_max - 10 * 2**30}


# ---- checks -----------------------------------------------------------------------------------
def check_oci(rep, tag, idx_b, man_b, cfg_b, pin, platform_digest):
    idx, man, cfg = jload(idx_b), jload(man_b), jload(cfg_b)
    rep.check(tag + ".index.shape", idx.get("schemaVersion") == 2 and idx.get("mediaType") == OCI_INDEX)
    amd = [m for m in idx.get("manifests", []) if m.get("platform", {}).get("architecture") == "amd64"
           and m["platform"].get("os") == "linux"]
    rep.check(tag + ".index.single_amd64", len(amd) == 1)
    if amd:
        rep.check(tag + ".index.amd64_digest", amd[0]["digest"] == platform_digest
                  and amd[0]["mediaType"] == OCI_MANIFEST and amd[0]["size"] == len(man_b),
                  amd[0]["digest"])
    rep.check(tag + ".manifest.shape", man.get("schemaVersion") == 2 and man.get("mediaType") in (None, OCI_MANIFEST)
              and man["config"]["mediaType"] == OCI_CONFIG)
    rep.check(tag + ".config.digest_size", man["config"]["digest"] == dig(cfg_b) and man["config"]["size"] == len(cfg_b))
    layers = man["layers"]
    rep.check(tag + ".layers.valid", all(DIG.match(l["digest"]) and l["mediaType"] in LAYER_OK and l["size"] > 0
                                         and "urls" not in l for l in layers), "%d layers" % len(layers))
    rep.check(tag + ".layers.unique", len({l["digest"] for l in layers}) == len(layers))
    total = sum(l["size"] for l in layers)
    if "layers" in pin:
        rep.check(tag + ".layers.pinned", [(l["digest"], l["size"]) for l in layers]
                  == [(p["digest"], p["size"]) for p in pin["layers"]])
    else:
        rep.check(tag + ".layers.count", len(layers) == pin["layer_count"], str(len(layers)))
    rep.check(tag + ".layers.compressed_total", total == pin["compressed_layer_bytes"], str(total))
    rep.check(tag + ".config.platform", cfg.get("architecture") == "amd64" and cfg.get("os") == "linux")
    diff = cfg["rootfs"]["diff_ids"]
    rep.check(tag + ".config.diff_ids", cfg["rootfs"]["type"] == "layers" and len(diff) == len(layers)
              and all(DIG.match(d) for d in diff) and diff == pin.get("diff_ids", diff))
    labels = cfg["config"].get("Labels") or {}
    rep.check(tag + ".config.bootc_label", labels.get("containers.bootc") == "1")
    rep.check(tag + ".config.version", labels.get("org.opencontainers.image.version") == pin["version_label"],
              str(labels.get("org.opencontainers.image.version")))
    return idx, man, cfg, labels, total


def check_dev_minimal(rep, meta, pins):
    p = pins["dev_minimal"]
    idx_b = pinned(rep, meta, "dev.index", p["index"])
    man_b = pinned(rep, meta, "dev.manifest", p["manifest"])
    cfg_b = pinned(rep, meta, "dev.config", p["config"])
    if not (idx_b and man_b and cfg_b):
        return None
    _, man, cfg, labels, total = check_oci(rep, "dev", idx_b, man_b, cfg_b, p, p["manifest"]["digest"])
    rep.check("dev.revision", labels.get("org.opencontainers.image.revision") == p["revision"] == labels.get("vcs-ref"))
    rep.check("dev.registry_status", True, "development registry; upstream README: location and naming subject to change")
    # cosign signature: payload binds the exact digest; cryptography NOT verifiable (no public key published)
    sm_b = pinned(rep, meta, "dev.sig_manifest", p["sig_manifest"])
    sp_b = pinned(rep, meta, "dev.sig_payload", p["sig_payload"])
    if sm_b and sp_b:
        sm, sp = jload(sm_b), jload(sp_b)
        lay = sm["layers"][0]
        rep.check("dev.sig.layer_binds_payload", len(sm["layers"]) == 1 and lay["mediaType"] == COSIGN_SIG
                  and lay["digest"] == dig(sp_b) and lay["size"] == len(sp_b))
        sig = base64.b64decode(lay["annotations"]["dev.cosignproject.cosign/signature"], validate=True)
        rep.check("dev.sig.der_ecdsa_shape", sig[0] == 0x30 and sig[1] == len(sig) - 2)
        crit = sp["critical"]
        rep.check("dev.sig.payload_digest", crit["type"] == "cosign container image signature"
                  and crit["image"]["docker-manifest-digest"] == p["manifest"]["digest"])
        rep.check("dev.sig.identity", crit["identity"]["docker-reference"] == p["signed_repo"], crit["identity"]["docker-reference"])
        rep.check("dev.sig.keyless", lay["annotations"].get("dev.sigstore.cosign/certificate", "") == "",
                  "key-based signature, no certificate chain")
    rep.add("dev.sig.cryptographic", "UNVERIFIED",
            "no public key for signer %s is published beside the image; upstream signature not verified" % p["att_key_id"])
    # SLSA v0.2 provenance (DSSE)
    am_b = pinned(rep, meta, "dev.att_manifest", p["att_manifest"])
    ab_b = pinned(rep, meta, "dev.att_blob", p["att_blob"])
    if am_b and ab_b:
        am = jload(am_b)
        rep.check("dev.att.layer_binds_blob", am["layers"][0]["digest"] == dig(ab_b) and am["layers"][0]["size"] == len(ab_b))
        env = jload(ab_b)
        st = jload(base64.b64decode(env["payload"], validate=True))
        rep.check("dev.att.type", env["payloadType"] == "application/vnd.in-toto+json" and st["predicateType"] == SLSA_V02)
        rep.check("dev.att.subject", any(s["name"] == p["signed_repo"] and "sha256:" + s["digest"]["sha256"] == p["manifest"]["digest"]
                                         for s in st["subject"]))
        pr = st["predicate"]
        rep.check("dev.att.builder_commit", pr["builder"]["id"] == "https://tekton.dev/chains/v2"
                  and p["revision"] in json.dumps(pr["invocation"]["environment"]["annotations"]))
        rep.check("dev.att.keyid", [s["keyid"] for s in env["signatures"]] == [p["att_key_id"]])
        rep.add("dev.att.reproducible", "INFO", "provenance says reproducible=%s, completeness=%s" %
                (pr["metadata"].get("reproducible"), pr["metadata"].get("completeness")))
    # SPDX SBOM: identity, AGPL scan, unresolved licence classes
    smb = pinned(rep, meta, "dev.sbom_manifest", p["sbom_manifest"])
    sbb = pinned(rep, meta, "dev.sbom_blob", p["sbom_blob"])
    if smb and sbb:
        lay = jload(smb)["layers"][0]
        rep.check("dev.sbom.layer_binds_blob", lay["digest"] == dig(sbb) and lay["size"] == len(sbb) and lay["mediaType"] == "text/spdx+json")
        sbom = jload(sbb)
        amd_hex = p["manifest"]["digest"][7:]
        rep.check("dev.sbom.subject", sbom["spdxVersion"] == "SPDX-2.3" and sbom["name"].endswith("@" + p["manifest"]["digest"])
                  and any(c["checksumValue"] == amd_hex for pk in sbom["packages"] for c in pk.get("checksums", [])))
        kinds, rpm = {}, {}
        for pk in sbom["packages"]:
            purl = next((r["referenceLocator"] for r in pk.get("externalRefs", []) if r["referenceType"] == "purl"), "pkg:none/")
            k = purl.split(":", 1)[1].split("/", 1)[0]
            kinds[k] = kinds.get(k, 0) + 1
            if k == "rpm":
                rpm[pk["name"]] = pk
        rep.check("dev.sbom.counts", kinds == p["sbom_counts"], json.dumps(kinds, sort_keys=True))
        rep.check("dev.sbom.rpm_licences_declared", all(pk.get("licenseDeclared") not in (None, "", "NOASSERTION", "NONE")
                                                        for pk in rpm.values()))
        agpl = re.findall(r"agpl", sbb.decode("utf-8"), re.I)
        rep.check("dev.sbom.no_agpl_token", not agpl, "%d occurrences of 'agpl' in the whole SBOM" % len(agpl))
        missing = [n for n in p["required_rpms"] if n not in rpm]
        rep.check("dev.sbom.required_rpms", not missing, ",".join(missing))
        rep.check("dev.sbom.kernel", rpm.get("kernel-core", {}).get("versionInfo") == p["kernel_core"])
        cls = {}
        for pk in sbom["packages"]:
            purl = next((r["referenceLocator"] for r in pk.get("externalRefs", []) if r["referenceType"] == "purl"), "pkg:none/")
            lic = pk.get("licenseDeclared")
            kind = "noassertion" if lic in (None, "NOASSERTION", "NONE") else "licenseref" if str(lic).startswith("LicenseRef-") else None
            if kind:
                key = "%s:%s" % (kind, purl.split(":", 1)[1].split("/", 1)[0])
                cls[key] = cls.get(key, 0) + 1
        rep.check("dev.sbom.unresolved_classes", cls == p["unresolved_classes"], json.dumps(cls, sort_keys=True))
        rep.add("dev.sbom.unresolved_licences", "UNVERIFIED",
                "unresolved classes %s (Go modules inside podman/skopeo; kernel-module LicenseRef-*); repo gates treat "
                "NOASSERTION/LicenseRef as unresolved; the AGPL token scan covers declared metadata only, not a clearance" % json.dumps(cls, sort_keys=True))
    return cfg, total


def check_official(rep, meta, pins):
    p = pins["official_standard"]
    idx_b = pinned(rep, meta, "std.index", p["index"])
    man_b = pinned(rep, meta, "std.manifest", p["manifest"])
    cfg_b = pinned(rep, meta, "std.config", p["config"])
    if not (idx_b and man_b and cfg_b):
        return None
    _, _, _, labels, total = check_oci(rep, "official", idx_b, man_b, cfg_b, p, p["manifest"]["digest"])
    rep.check("std.kernel_label", labels.get("ostree.linux") == p["kernel_label"], str(labels.get("ostree.linux")))
    for r in p["referrers"]:
        try:
            ref = jload(read(meta, r))
            rep.check("std." + r, ref.get("manifests") == [], "no referrers (no signature/SBOM/provenance attached)")
        except (OSError, ValueError) as e:
            rep.add("std." + r, "FAIL", str(e))
    rep.add("std.signature", "UNVERIFIED", "no cosign .sig tag, no referrers, no registry lookaside signature found; only digest + TLS")
    return total


def check_key(rep, meta, pins):
    k = pins["fedora_key"]
    b = pinned(rep, meta, "key", {"file": k["file"], "digest": "sha256:" + k["sha256"]})
    if not b:
        return
    try:
        fpr, uids = pgp_info(b)
    except (ValueError, IndexError) as e:
        rep.add("key.parse", "FAIL", str(e))
        return
    rep.check("key.fingerprint", fpr == k["fingerprint"], fpr)
    rep.check("key.uid", any(k["uid_contains"] in u for u in uids), "; ".join(uids))


def verify(meta, pins):
    rep = Report()
    dev = check_dev_minimal(rep, meta, pins)
    std = check_official(rep, meta, pins)
    check_key(rep, meta, pins)
    b = pins["budget"]
    old = budget(b, 0)
    rep.check("budget.old_recipe_reproduced", old["total_before_staging"] == b["old_recipe_total_before_staging"]
              and old["excess_before_staging"] == b["old_recipe_excess"])
    rep.check("budget.old_deficit_reproduced", b["old_recipe_total_before_staging"] + b["old_recipe_staged"] - b["cap"]
              == b["old_recipe_deficit_with_staging"])
    out = {}
    for name, comp in (("dev_minimal", dev and dev[1]), ("official_standard", std)):
        if comp:
            out[name] = {"with_bib": budget(b, comp), "without_bib_bootc_install": budget(b, comp, use_bib=False)}
    out["count_once_diagnostic_margin_dev_minimal"] = (b["cap"] - b["count_once_before_staging_diagnostic"]
                                                       - (budget(b, dev[1])["staged"] if dev else 0))
    rep.add("budget.old_layout_alone", "BLOCKER" if all(v["with_bib"]["deficit_with_staging"] > 0 for v in out.values()
            if isinstance(v, dict)) else "INFO",
            "no candidate clears 60 GB under the unchanged 43.0 GB + 5 GiB overlay + 12 GiB target layout")
    rep.add("budget.expanded_size", "UNVERIFIED", "uncompressed/extracted size needs layers; not measured (no downloads allowed)")
    rep.add("rpm.signatures", "UNVERIFIED", "package signatures live in layers; verify with rpmkeys against the pinned Fedora 44 key in a disposable builder")
    return rep, out


def main(argv):
    meta = None
    as_json = "--json" in argv
    if "--meta" in argv:
        meta = argv[argv.index("--meta") + 1]
    pins = jload(read(HERE, "candidate.json"))
    rep, out = verify(meta or pins["meta_dir_default"], pins)
    fails = rep.failed
    if as_json:
        print(json.dumps({"rows": rep.rows, "budget": out}, indent=1, sort_keys=True))
    else:
        for r in rep.rows:
            print("%-10s %-38s %s" % (r["status"], r["id"], r["detail"][:150]))
        print(json.dumps(out, indent=1, sort_keys=True))
    return 1 if fails else (2 if rep.open_items else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
