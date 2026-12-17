"""Inert size measurement + strict offline verifier for Fedora 44 minimal candidate A's two pinned layers (stdlib only).

Run (pinned runtime):  python -I -B verify_fedora_measure.py [--report measurement.json] [--rescan --blobs DIR] [--json]
Scan to (re)write the report: python -I -B verify_fedora_measure.py --scan --blobs DIR --out FILE --date YYYY-MM-DD

Nothing is extracted, executed or mounted. Each layer file is first checked against its pinned length and sha256
(compressed), then streamed through gzip -> tar header parsing only (file data is skipped, never read into memory),
with the uncompressed stream hashed and compared with the pinned diff_id. Hard bounds: uncompressed bytes, entry count,
name length. No network. Exit 0 = consistent and nothing open, 1 = a check FAILED, 2 = consistent, trust gaps remain.
No licence, product-trust or install claim is made.
"""
import gzip, hashlib, heapq, io, json, os, re, sys, tarfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PINS_PATH = os.path.join(HERE, "..", "fedora_min", "candidate.json")
DIG = re.compile(r"^sha256:[0-9a-f]{64}$")
MAX_UNCOMPRESSED = 8 * 2**30      # per layer; a bomb stops here and the scan FAILS
MAX_ENTRIES = 2_000_000
MAX_NAME = 4096
MAX_REPORT = 8 * 1024 * 1024
BLOCK, INODE = 4096, 256          # planning heuristics: fs block size, per-entry inode/metadata bytes
FACTOR = 2                        # builder-side extracted copy + installed copy (assumption, see README)
TARGET_10GIB = 10 * 2**30
STRICT_ZERO = ("absolute_name", "dotdot_name", "long_name", "nul_or_surrogate_name", "device_or_fifo")
INFO_ONLY = ("setuid_setgid", "abs_symlink", "dotdot_link")
FETCH = {"method": "anonymous HTTPS GET; the public pull grant went to quay.io only, never to the CDN; blobs by pinned digest",
         "redirect_host": "cdn01.quay.io", "credentials": "none", "extraction": "none"}
BOOT_CLASSES = [  # first match wins; (name, regex, list_paths)
    ("kernel_initramfs", re.compile(r"^usr/lib/modules/[^/]+/(vmlinuz|initramfs)[^/]*$|^usr/lib/ostree-boot/"), True),
    ("efi_binaries", re.compile(r"\.efi$|^usr/lib/efi/.*\.CSV$", re.I), True),
    ("boot_dir", re.compile(r"^boot(/|$)"), True),
    ("bootupd_metadata", re.compile(r"^usr/lib/bootupd(/|$)"), False),
    ("grub_files", re.compile(r"^usr/lib/grub(/|$)|^usr/share/grub(/|$)|^usr/lib/systemd/boot(/|$)"), False)]
TRUST_GAP = [
    "Layer bytes are verified against the registry-served manifest digest only (TLS + pinned sha256). The upstream "
    "cosign signature remains UNVERIFIED (no public key published); RPM signatures were not checked (no rpmdb read).",
    "Only tar headers were parsed. File contents, the RPM database, SELinux labels/xattrs and executable behaviour "
    "were not inspected, so package identity and licence status are unchanged from fedora_min (no clearance).",
    "Sizes are for candidate A's two layers only. bootc-image-builder expanded size, the application payload, "
    "container-storage and ostree-repo overhead and any boot/disk image are unmeasured; factor %d is an assumption." % FACTOR,
    "Candidate A is a development-registry artifact; tag location/naming may change. fedora_min files are not "
    "committed to Git (untracked), so the pin set is frozen here by sha256 of candidate.json only.",
]


class ScanError(Exception):
    pass


class Report:
    def __init__(self):
        self.rows = []

    def add(self, cid, status, detail=""):
        assert status in ("PASS", "FAIL", "UNVERIFIED", "BLOCKER", "INFO")
        self.rows.append({"id": cid, "status": status, "detail": str(detail)})

    def check(self, cid, ok, detail=""):
        self.add(cid, "PASS" if ok else "FAIL", detail)
        return bool(ok)

    @property
    def failed(self):
        return [r for r in self.rows if r["status"] == "FAIL"]

    @property
    def open_items(self):
        return [r for r in self.rows if r["status"] in ("UNVERIFIED", "BLOCKER")]


def jload(b):
    def no_dup(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                raise ValueError("duplicate JSON key " + k)
            d[k] = v
        return d
    return json.loads(b.decode("utf-8"), object_pairs_hook=no_dup)


def read_small(path, cap=MAX_REPORT):
    if os.path.getsize(path) > cap:
        raise ValueError("file too large: " + os.path.basename(path))
    with open(path, "rb") as f:
        return f.read()


def sha_file(path, expect_size):
    """Stream-hash a file; refuse if its length differs from the pin (checked before any parsing)."""
    if os.path.getsize(path) != expect_size:
        raise ScanError("length %d != pinned %d" % (os.path.getsize(path), expect_size))
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return "sha256:" + h.hexdigest()


class Tap(io.RawIOBase):
    """Bounded, hashing view of the decompressed stream."""
    def __init__(self, raw, cap):
        self.raw, self.cap, self.n, self.h = raw, cap, 0, hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buf):
        data = self.raw.read(len(buf))
        self.n += len(data)
        if self.n > self.cap:
            raise ScanError("decompressed stream exceeds %d bytes (bomb bound)" % self.cap)
        self.h.update(data)
        buf[:len(data)] = data
        return len(data)


def norm(name):
    return name[2:] if name.startswith("./") else name


def footprint(kind, size, link):
    if kind == "reg":
        return -(-size // BLOCK) * BLOCK
    if kind == "dir":
        return BLOCK
    if kind == "sym":
        return 0 if len(link or "") < 60 else BLOCK
    return 0


def scan_layer(path, digest, size, diff_id, max_unc=MAX_UNCOMPRESSED, max_entries=MAX_ENTRIES):
    """Returns (stats, entries{path:(kind,size,fp)}, whiteout_paths, opaque_dirs). Raises ScanError on any anomaly in bounds/hash."""
    got = sha_file(path, size)
    if got != digest:
        raise ScanError("compressed sha256 %s != pinned %s" % (got, digest))
    entries, wh, opq = {}, [], []
    kinds, hazards = {}, {"absolute_name": 0, "dotdot_name": 0, "long_name": 0, "nul_or_surrogate_name": 0,
                          "setuid_setgid": 0, "device_or_fifo": 0, "abs_symlink": 0, "dotdot_link": 0}
    all_reg_bytes = n = 0
    top = []  # heap of (size, path)
    try:
        with open(path, "rb") as f:
            tap = Tap(gzip.GzipFile(fileobj=f, mode="rb"), max_unc)
            with tarfile.open(fileobj=io.BufferedReader(tap, 1 << 20), mode="r|") as tf:
                for ti in tf:
                    n += 1
                    if n > max_entries:
                        raise ScanError("more than %d entries" % max_entries)
                    name = norm(ti.name)
                    if len(name) > MAX_NAME:
                        hazards["long_name"] += 1
                    if name.startswith("/"):
                        hazards["absolute_name"] += 1
                    if ".." in name.split("/"):
                        hazards["dotdot_name"] += 1
                    if "\x00" in name or any("\udc80" <= ch <= "\udcff" for ch in name):
                        hazards["nul_or_surrogate_name"] += 1
                    name = name.strip("/")
                    if ti.mode & 0o6000:
                        hazards["setuid_setgid"] += 1
                    kind = ("reg" if ti.isreg() else "dir" if ti.isdir() else "sym" if ti.issym() else
                            "hard" if ti.islnk() else "dev" if (ti.ischr() or ti.isblk() or ti.isfifo()) else "other")
                    kinds[kind] = kinds.get(kind, 0) + 1
                    if kind == "dev":
                        hazards["device_or_fifo"] += 1
                    if kind in ("sym", "hard"):
                        tgt = ti.linkname or ""
                        if kind == "sym" and tgt.startswith("/"):
                            hazards["abs_symlink"] += 1
                        if ".." in tgt.split("/"):
                            hazards["dotdot_link"] += 1
                    base = name.rsplit("/", 1)[-1]
                    if base == ".wh..wh..opq":
                        opq.append(name.rsplit("/", 1)[0] if "/" in name else "")
                        continue
                    if base.startswith(".wh."):
                        wh.append((name.rsplit("/", 1)[0] + "/" if "/" in name else "") + base[4:])
                        continue
                    sz = ti.size if kind == "reg" else 0
                    if kind == "reg":
                        all_reg_bytes += sz
                        heapq.heappush(top, (sz, name))
                        if len(top) > 20:
                            heapq.heappop(top)
                    entries[name] = (kind, sz, footprint(kind, sz, ti.linkname))
            while tap.read(1 << 20):  # drain trailer so the diff_id covers the whole stream
                pass
    except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
        raise ScanError("%s: %s" % (type(e).__name__, e))
    if "sha256:" + tap.h.hexdigest() != diff_id:
        raise ScanError("uncompressed sha256 sha256:%s != pinned diff_id %s" % (tap.h.hexdigest(), diff_id))
    stats = {"digest": digest, "compressed_bytes": size, "diff_id": diff_id, "uncompressed_sha256": "sha256:" + tap.h.hexdigest(),
             "uncompressed_tar_bytes": tap.n, "tar_members": n, "kinds": dict(sorted(kinds.items())),
             "regular_file_bytes_all_members": all_reg_bytes,
             "block_footprint_bytes": sum(e[2] for e in entries.values()),
             "entries_after_whiteout_markers": len(entries), "whiteout_markers": len(wh), "opaque_markers": len(opq),
             "whiteout_targets_sample": sorted(wh)[:50], "opaque_dirs_sample": sorted(opq)[:50],
             "hazards": hazards, "largest_files": [[p, s] for s, p in sorted(top, key=lambda t: (-t[0], t[1]))]}
    return stats, entries, wh, opq


def boot_class(path):
    return next(((n, ls) for n, r, ls in BOOT_CLASSES if r.search(path)), None)


def merge(layers):
    """layers = [(entries, whiteouts, opaque_dirs)] bottom to top. Returns the final path map (OCI semantics)."""
    final, removed = {}, 0
    for entries, wh, opq in layers:
        wh, opq = set(wh), set(opq)
        if wh or opq:
            for p in list(final):
                parts = p.split("/")
                hit = any("/".join(parts[:i]) in wh for i in range(1, len(parts) + 1)) or \
                      any(("/".join(parts[:i]) in opq) for i in range(1, len(parts)))
                if hit:
                    removed += final[p][2]
                    del final[p]
        final.update(entries)
    return final, removed


def summarize(final):
    top, boot = {}, {"classes": {}}
    mods = {}
    for p, (k, s, fp) in sorted(final.items()):
        t = p.split("/", 1)[0]
        a = top.setdefault(t, {"entries": 0, "file_bytes": 0, "block_footprint_bytes": 0})
        a["entries"] += 1
        a["file_bytes"] += s
        a["block_footprint_bytes"] += fp
        bc = boot_class(p)
        if bc:
            c = boot["classes"].setdefault(bc[0], {"entries": 0, "bytes": 0, "paths": []})
            c["entries"] += 1
            c["bytes"] += s
            if bc[1] and k != "dir" and len(c["paths"]) < 40:
                c["paths"].append(p)
        m = re.match(r"^usr/lib/modules/([^/]+)(/|$)", p)
        if m:
            mods[m.group(1)] = mods.get(m.group(1), 0) + s
    return {"entries": len(final), "file_bytes": sum(e[1] for e in final.values()),
            "block_footprint_bytes": sum(e[2] for e in final.values()),
            "top_level": dict(sorted(top.items())), "boot_artifacts": boot, "module_dirs_file_bytes": dict(sorted(mods.items()))}


# ---- planning-cap arithmetic (same formula as fedora_min budget(); cross-checked in tests) -------------------
def fit(b, compressed, expanded, bib, target=TARGET_10GIB):
    staged = compressed + b["context"] + (b["bib_compressed"] if bib else 0)
    base = b["preserved_old"] + b["overlay"] + target
    total = base + staged + expanded
    return {"staged_compressed_bytes": staged, "total_with_staging_and_expanded": total, "deficit_bytes": total - b["cap"],
            "margin_bytes": b["cap"] - total, "fits": total <= b["cap"],
            "max_target_bytes": target - (total - b["cap"])}


def estimate(b, layers, merged):
    unit = sum(l["block_footprint_bytes"] + INODE * l["entries_after_whiteout_markers"] for l in layers)  # extracted-layer sum (upper of merged)
    comp = sum(l["compressed_bytes"] for l in layers)
    cons = FACTOR * unit
    margin0 = b["cap"] - (b["preserved_old"] + b["overlay"] + TARGET_10GIB + comp + b["context"])
    out = {"assumptions": {"block_bytes": BLOCK, "per_entry_overhead_bytes": INODE, "factor": FACTOR, "target_bytes": TARGET_10GIB,
                           "factor_meaning": "one extracted copy in the builder + one installed copy; ostree hardlink dedup not credited"},
           "expanded_1x_bytes": unit, "expanded_conservative_bytes": cons,
           "merged_1x_bytes": merged["block_footprint_bytes"] + INODE * merged["entries"],
           "fit_global_cap": {"with_bib": fit(b, comp, cons, True), "without_bib": fit(b, comp, cons, False),
                              "with_bib_1x_only": fit(b, comp, unit, True)},
           "breakeven_factor_milli_with_bib": (margin0 - b["bib_compressed"]) * 1000 // unit,
           "installed_1x_vs_10GiB_target": {"free_bytes": TARGET_10GIB - unit, "fits": unit <= TARGET_10GIB},
           "builder_1x_vs_overlay_5GiB": {"free_bytes": b["overlay"] - unit, "fits": unit <= b["overlay"],
                                         "basis": "fedora_min REPORT: measured expanded size must fit inside the overlay"}}
    return out


def build_report(blobs, pins, date):
    d = pins["dev_minimal"]
    stats, maps = [], []
    for i, (lay, diff) in enumerate(zip(d["layers"], d["diff_ids"])):
        fn = os.path.join(blobs, lay["digest"].replace(":", "_"))
        s, ent, wh, opq = scan_layer(fn, lay["digest"], lay["size"], diff)
        s["index"] = i
        stats.append(s)
        maps.append((ent, wh, opq))
    final, removed = merge(maps)
    merged = summarize(final)
    merged["block_footprint_removed_by_whiteouts_bytes"] = removed
    return {"schema_version": 1, "work": "fedora_measure: expanded size of candidate A (data only, inert scan)", "checked_on": date,
            "candidate": {"repo": d["repo"], "manifest": d["manifest"]["digest"], "candidate_json_sha256": "sha256:" + hashlib.sha256(
                read_small(PINS_PATH)).hexdigest(), "kernel_core_sbom": d["kernel_core"]},
            "fetch": FETCH, "layers": stats, "merged": merged, "estimate": estimate(pins["budget"], stats, merged),
            "trust_gap": TRUST_GAP}


def dumps(o):
    return json.dumps(o, indent=1, sort_keys=True) + "\n"


# ---- verification (offline) ---------------------------------------------------------------------------------
def verify(rep_obj, text, pins, rescan=None):
    r = Report()
    d, b = pins["dev_minimal"], pins["budget"]
    need = {"schema_version", "work", "checked_on", "candidate", "fetch", "layers", "merged", "estimate", "trust_gap"}
    if not r.check("report.keys", isinstance(rep_obj, dict) and set(rep_obj) == need, sorted(set(rep_obj) ^ need) if isinstance(rep_obj, dict) else "?"):
        return r
    r.check("report.sanitized", not re.search(r"[A-Za-z]:[\\/]|Users|ianmy|Bearer|token|password|@[A-Za-z0-9.-]+\.[a-z]{2,}|authorization", text, re.I),
            "no host paths, user names, tokens or addresses")
    r.check("pins.candidate_json_sha256", rep_obj["candidate"]["candidate_json_sha256"] == "sha256:" + hashlib.sha256(read_small(PINS_PATH)).hexdigest(),
            "frozen by hash (fedora_min is untracked in Git)")
    r.check("pins.manifest", rep_obj["candidate"]["manifest"] == d["manifest"]["digest"])
    L = rep_obj["layers"]
    r.check("layers.pinned", [(l["digest"], l["compressed_bytes"], l["diff_id"]) for l in L] ==
            [(x["digest"], x["size"], y) for x, y in zip(d["layers"], d["diff_ids"])] and len(L) == len(d["layers"]) == 2)
    r.check("layers.compressed_total", sum(l["compressed_bytes"] for l in L) == d["compressed_layer_bytes"])
    r.check("fetch.under_500MB", sum(l["compressed_bytes"] for l in L) <= 500 * 10**6)
    for l in L:
        i = l["index"]
        r.check("layer%d.diff_id_verified" % i, l["uncompressed_sha256"] == l["diff_id"] and DIG.match(l["uncompressed_sha256"]))
        r.check("layer%d.bounds" % i, 0 < l["uncompressed_tar_bytes"] <= MAX_UNCOMPRESSED and l["tar_members"] <= MAX_ENTRIES)
        r.check("layer%d.sizes_plausible" % i, l["regular_file_bytes_all_members"] <= l["uncompressed_tar_bytes"] and
                sum(l["kinds"].values()) == l["tar_members"] and l["entries_after_whiteout_markers"] + l["whiteout_markers"] + l["opaque_markers"] == l["tar_members"])
        hz = l["hazards"]
        r.check("layer%d.path_hazards_zero" % i, set(hz) == set(STRICT_ZERO) | set(INFO_ONLY) and all(hz[k] == 0 for k in STRICT_ZERO),
                "names/devices clean; setuid/abs-symlink/..-link counts are normal rootfs facts, counted never acted on: " +
                json.dumps({k: hz[k] for k in INFO_ONLY}, sort_keys=True))
    m = rep_obj["merged"]
    r.check("merged.consistent", m["entries"] <= sum(l["entries_after_whiteout_markers"] for l in L) and
            sum(t["entries"] for t in m["top_level"].values()) == m["entries"] and
            sum(t["file_bytes"] for t in m["top_level"].values()) == m["file_bytes"] and
            sum(t["block_footprint_bytes"] for t in m["top_level"].values()) == m["block_footprint_bytes"])
    r.check("merged.footprint_ge_file_bytes", m["block_footprint_bytes"] >= m["file_bytes"])
    e = estimate(b, L, m)
    r.check("estimate.recomputed", e == rep_obj["estimate"], "every figure re-derived from raw layer stats + pinned budget")
    r.check("estimate.conservative", rep_obj["estimate"]["assumptions"]["factor"] >= 2 and
            rep_obj["estimate"]["expanded_conservative_bytes"] >= 2 * sum(l["block_footprint_bytes"] for l in L) and
            rep_obj["estimate"]["expanded_1x_bytes"] >= rep_obj["estimate"]["merged_1x_bytes"])
    g = rep_obj["estimate"]["fit_global_cap"]
    r.check("estimate.fit_flags", all(v["fits"] == (v["margin_bytes"] >= 0) and v["deficit_bytes"] == -v["margin_bytes"] for v in g.values()))
    kv = [k for k in m["module_dirs_file_bytes"]]
    r.check("kernel.path_matches_sbom", len(kv) == 1 and kv[0].startswith(d["kernel_core"]), "paths: %s vs SBOM kernel-core %s" % (kv, d["kernel_core"]))
    bc = m["boot_artifacts"]["classes"]
    r.check("boot.kernel_and_efi_present", bc.get("kernel_initramfs", {}).get("entries", 0) >= 2 and bc.get("efi_binaries", {}).get("entries", 0) >= 1,
            "path classes only; nothing booted or parsed")
    r.add("boot.artifacts_listed", "INFO", "; ".join("%s=%d entries/%d B" % (k, v["entries"], v["bytes"]) for k, v in sorted(bc.items())))
    r.add("whiteouts", "INFO", "layer markers %s; merged footprint removed %d B" % ([l["whiteout_markers"] for l in L], m["block_footprint_removed_by_whiteouts_bytes"]))
    r.add("fit.global_cap_conservative", "INFO" if g["with_bib"]["fits"] else "BLOCKER",
          "with bib margin %d B (fits=%s); without bib margin %d B" % (g["with_bib"]["margin_bytes"], g["with_bib"]["fits"], g["without_bib"]["margin_bytes"]))
    for gap in rep_obj["trust_gap"]:
        r.add("trust_gap", "UNVERIFIED", gap[:140])
    r.check("trust_gap.complete", rep_obj["trust_gap"] == TRUST_GAP)
    if rescan is not None:
        r.check("rescan.equal", json.loads(dumps(rescan)) == {k: rep_obj[k] for k in rescan}, "fresh offline scan of the layer files equals the report")
    return r


def main(argv):
    a = lambda k: argv[argv.index(k) + 1] if k in argv else None
    pins = jload(read_small(PINS_PATH))
    if "--scan" in argv:
        rep = build_report(a("--blobs"), pins, a("--date"))
        with open(a("--out"), "w", newline="\n") as f:
            f.write(dumps(rep))
        return 0
    rp = a("--report") or os.path.join(HERE, "measurement.json")
    text = read_small(rp).decode("utf-8")
    rep_obj = jload(text.encode("utf-8"))
    rescan = None
    if "--rescan" in argv:
        full = build_report(a("--blobs"), pins, rep_obj["checked_on"])
        rescan = {k: full[k] for k in ("layers", "merged", "estimate")}
    r = verify(rep_obj, text, pins, rescan)
    for row in r.rows:
        print("%-10s %-34s %s" % (row["status"], row["id"], row["detail"][:140]))
    return 1 if r.failed else (2 if r.open_items else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
