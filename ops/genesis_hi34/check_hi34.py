"""HI-03 (Ruflo) / HI-04 (Gas City) offline integrity, lock and provenance checks.

python -IB ops/genesis_hi34/check_hi34.py contract   # all checks on the real files; exit 0 only if every check passes
python -IB ops/genesis_hi34/check_hi34.py report     # same, prints PASS/FAIL per check (no exit-code change)

Reads only: this folder and the evidence files named in hi34.lock.json, each hash-pinned, bounded and
symlink-refused. No network, subprocess, Git, package or source execution, and no writes.
Pass means "recorded evidence is consistent". It never means admitted, licensed or safe to run.
"""
import base64, hashlib, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAX_BYTES = 8 << 20
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)
assert (G[1] ** 2 - G[0] ** 3 + 3 * G[0] - B) % P == 0


def read_bytes(rel, root=ROOT):
    """Bounded read of a regular file strictly inside root; refuses escapes, symlinks and oversize."""
    p = (root / rel)
    if Path(rel).is_absolute() or ".." in Path(rel).parts or p.is_symlink() or not p.is_file():
        raise ValueError(f"unsafe or missing path: {rel}")
    if p.resolve().relative_to(root.resolve()) is None or p.stat().st_size > MAX_BYTES:
        raise ValueError(f"oversize or outside root: {rel}")
    return p.read_bytes()


def load(lock):
    """Load every locked file; any hash mismatch is a failure, not a skip."""
    ev, bad = {}, []
    for rel, want in sorted(lock["files"].items()):
        try:
            raw = read_bytes(rel)
        except (ValueError, OSError) as e:
            bad.append(f"{rel}: {e}"); continue
        if hashlib.sha256(raw).hexdigest() != want:
            bad.append(f"{rel}: sha256 drift"); continue
        ev[rel] = json.loads(raw) if rel.endswith(".json") else raw.decode("utf-8")
    return ev, bad


# ---- ECDSA P-256 verify (stdlib) for npm registry signatures ----
def _add(a, b):
    if a is None: return b
    if b is None: return a
    if a[0] == b[0] and (a[1] + b[1]) % P == 0: return None
    m = (3 * a[0] ** 2 - 3) * pow(2 * a[1], -1, P) if a == b else (b[1] - a[1]) * pow(b[0] - a[0], -1, P)
    m %= P; x = (m * m - a[0] - b[0]) % P
    return x, (m * (a[0] - x) - a[1]) % P


def _mul(k, pt):
    r = None
    while k:
        if k & 1: r = _add(r, pt)
        pt = _add(pt, pt); k >>= 1
    return r


def ecdsa_ok(spki_b64, msg, sig_b64):
    try:
        key = base64.b64decode(spki_b64)[-65:]
        if key[0] != 4: return False
        q = (int.from_bytes(key[1:33], "big"), int.from_bytes(key[33:], "big"))
        if (q[1] ** 2 - q[0] ** 3 + 3 * q[0] - B) % P: return False
        d = base64.b64decode(sig_b64)
        if d[0] != 0x30 or d[2] != 2: return False
        rl = d[3]; r = int.from_bytes(d[4:4 + rl], "big")
        if d[4 + rl] != 2: return False
        s = int.from_bytes(d[6 + rl:6 + rl + d[5 + rl]], "big")
        if not (0 < r < N and 0 < s < N): return False
        e = int.from_bytes(hashlib.sha256(msg.encode()).digest(), "big")
        w = pow(s, -1, N)
        pt = _add(_mul(e * w % N, G), _mul(r * w % N, q))
        return pt is not None and pt[0] % N == r
    except (IndexError, ValueError, TypeError):
        return False


# ---- checks: pure function of (evidence, snapshot, lock) so tests can mutate inputs ----
def checks(ev, snap, lock):
    out = []
    def chk(name, cond): out.append((name, bool(cond)))
    def g(*path):  # tolerant lookup so a corrupted shape fails the check instead of raising
        cur = path[0]
        for k in path[1:]:
            try: cur = cur[k]
            except (KeyError, IndexError, TypeError): return None
        return cur
    E = lambda rel: ev.get(rel)
    eq = lambda x, n: type(x) is type(n) and x == n  # strict JSON typing: False is not 0
    pkt = "ledger/overseer/packets/"
    r02, r09 = E("receipts/targets/TGT-02.json"), E("receipts/targets/TGT-09.json")
    hl = g(E(pkt + "W28/a1/hi-locks.json"), "rows", "TGT-09")
    pre, s8 = E(pkt + "HX-NEXT-06/a1/ruflo-3.88-preflight.json"), E(pkt + "HX-NEXT-06/a1/ruflo-3.88-reconciliation-s8.json")
    peers, adv = E(pkt + "HX-NEXT-06/a1/s9-optional-peers.json"), E(pkt + "HX-NEXT-06/a1/s9-windows-advisories.json")
    rf, gc = snap.get("ruflo") or {}, snap.get("gascity") or {}
    npm, att, keys = rf.get("npm") or {}, rf.get("attestations") or {}, rf.get("registry_keys") or {}
    exp = lock["expected"]

    chk("lock.snapshot_sha256", hashlib.sha256(json.dumps(snap, indent=1, sort_keys=True).encode() + b"\n").hexdigest() == lock["snapshot_sha256"])
    chk("lock.no_activation_in_receipts", all(r and r.get("eligible") is False and r.get("runtime") == "NOT_RUN" and r.get("tested_fallback") is False
                                              and r.get("admission") == "No new runtime admission" and r.get("disposition") == "BLOCKED"
                                              and r.get("incumbent_decision") == "KEEP_INCUMBENT" for r in (r02, r09)))
    # ---- Ruflo (HI-03): version drift ----
    t87, t88 = g(rf, "tags", "v3.87.0"), g(rf, "tags", "v3.88.0")
    chk("ruflo.receipt_pin_is_tag_v3.87.0", t87 and g(r02, "pin") == t87 and g(r02, "ref") == "v3.87.0")
    chk("ruflo.tags_differ", t87 and t88 and t87 != t88)
    pk = [("ruflo@3.87.0", t87), ("@claude-flow/cli@3.87.0", t87), ("ruflo@3.88.0", t88), ("@claude-flow/cli@3.88.0", t88)]
    chk("ruflo.provenance_commit_matches_tag", all(g(att, k, "git_commit") == t and g(att, k, "repository") == "https://github.com/ruvnet/ruflo" for k, t in pk))
    chk("ruflo.integrity_equals_attested_digest", all(
        g(npm, k, "integrity") and base64.b64decode(npm[k]["integrity"][7:]).hex() == g(att, k, "sha512_hex") for k, _ in pk))
    sigs = [(k, s) for k, _ in pk for s in (g(npm, k, "signatures") or [])]
    chk("ruflo.registry_signatures_verify", len(sigs) == 8 and all(
        s.get("keyid") in keys and ecdsa_ok(g(keys, s["keyid"], "spki_b64"), f'{k}:{npm[k]["integrity"]}', s.get("sig")) for k, s in sigs))
    a, b = (npm.get("@claude-flow/cli@3.87.0") or {}), (npm.get("@claude-flow/cli@3.88.0") or {})
    same = ("license", "dependencies", "optionalDependencies", "bundled", "scripts", "engines", "fileCount")
    chk("ruflo.manifest_drift_3.87_to_3.88_is_size_only", a and all(a.get(k) == b.get(k) for k in same) and b.get("unpackedSize", 0) - a.get("unpackedSize", 0) == exp["cli_unpacked_delta"])
    chk("ruflo.install_script_declared_postinstall", "postinstall" in (b.get("scripts") or []) and g(rf, "better_sqlite3", "install_script") == "prebuild-install || node-gyp rebuild --release")
    # local 3.88.0 evidence is internally consistent
    c = g(pre, "counts") or {}
    chk("ruflo.local_counts", g(pre, "version") == "3.88.0" and c.get("manifest") == c.get("match", 0) + c.get("uncorroborated", 0) + c.get("bundled", 0) == g(s8, "locked_paths") == 621
        and eq(g(pre, "archive_mismatches"), 0) and g(s8, "standalone") == 616 and g(s8, "bundled") and len(s8["bundled"]) == 5)
    sm = g(s8, "summary") or {}
    chk("ruflo.archive_check_totals", sm.get("unique_verified") == 542 == sum((sm.get("sources") or {}).values()) and eq(sm.get("changed"), 0) and eq(sm.get("missing"), 0) and eq(sm.get("manifest_match"), 621))
    shas = {g(pre, "lock_sha256"), g(s8, "lock_sha256"), g(peers, "lock"), g(adv, "current_ruflo", "lock_sha256")}
    chk("ruflo.one_lock_across_records", len(shas) == 1 and None not in shas)
    chk("ruflo.one_probe_across_records", len({g(pre, "raw_sha256"), g(s8, "source_probe_sha256"), g(peers, "manifest_probe")}) == 1)
    chk("ruflo.runtime_not_run_everywhere", all(g(x, "runtime") == "NOT_RUN" for x in (pre, s8, peers, g(adv, "current_ruflo"))))
    # three native builds, five terms
    nat = g(s8, "native") or []
    chk("ruflo.three_native_build_dirs", len({n.get("key") for n in nat}) == 3 and len(nat) == 4)
    flags = set(g(s8, "lock_install_flags") or [])
    chk("ruflo.native_builds_declare_install", {n.get("key") for n in nat} <= flags and len(flags) == 10)
    lp = g(s8, "local_prebuild") or {}
    bs = rf.get("better_sqlite3") or {}
    chk("ruflo.better_sqlite3_prebuild_matches_upstream_asset", lp.get("sha256") and lp.get("sha256") == bs.get("asset_sha256")
        and (lp.get("name") or "").endswith(g(bs, "asset") or "?") and lp.get("matches") in [n.get("sha256") for n in nat if n.get("key") == "node_modules/better-sqlite3"])
    nt = g(s8, "no_terms") or []
    chk("ruflo.five_entries_without_terms", len(nt) == len(set(nt)) == g(pre, "counts", "missing terms") == 5)
    chk("ruflo.upstream_latest_also_declares_no_license", len(rf.get("no_license_field_latest") or {}) == 4 and all(v.get("license") is None for v in rf["no_license_field_latest"].values()) and rf.get("repo_license_spdx") == "MIT")
    chk("ruflo.cross_spawn_fixed_version_installed", g(adv, "current_ruflo", "resolved", "node_modules/cross-spawn", "version") == "7.1.2" and g(adv, "current_ruflo", "matching_advisories") == [])
    # ---- Gas City (HI-04) ----
    files = gc.get("files") or {}
    t152 = gc.get("tag_v1.5.2_commit")
    chk("gascity.pin_is_tag_commit_everywhere", t152 and t152 == g(r09, "pin") == g(hl, "pin") == g(E(pkt + "HX-NEXT-06/a1/s9-manifest-reconciliation.json"), "targets", "09", "pin") and g(r09, "ref") == "v1.5.2")
    chk("gascity.signature_status_recorded", gc.get("commit_v1.5.2_verified") is True and gc.get("tag_v1.5.2_verified") is False and gc.get("tag_v1.5.2_reason") == "unsigned")
    want = {**(g(hl, "manifests") or {}), **{p: v.get("sha256") for p, v in (g(hl, "notices") or {}).items()}}
    chk("gascity.lock_set_covers_receipt", len(g(hl, "manifests") or {}) == g(r09, "manifests") == 10 and sorted(g(hl, "notices") or {}) == sorted(g(r09, "term_files") or ["?"]) and len(want) == 15)
    chk("gascity.files_match_repo_sha256_and_upstream_blob", set(files) == set(want) and all(
        v.get("sha256") == v.get("repo_sha256") == want[p] and re.fullmatch(r"[0-9a-f]{40}", v.get("blob_v152") or "") for p, v in files.items()))
    ls = g(hl, "lock_summary") or {}
    scripts = sum(v.get("requires_install_script", 0) for v in ls.values())
    chk("gascity.seven_install_script_entries", scripts == 7 and all(v.get("remote_without_integrity", 0) == 0 for v in ls.values()) and ls.get("go.sum", {}).get("lines") == ls.get("go.sum", {}).get("h1") == 1782)
    terms = {}
    for v in ls.values():
        for t, k in (v.get("terms") or {}).items(): terms[t] = terms.get(t, 0) + k
    chk("gascity.no_agpl_and_open_terms_pinned", not any("AGPL" in t.upper() for t in terms) and sum(k for t, k in terms.items() if "LGPL" in t) == 9
        and terms.get("UNSPECIFIED") == 4 and sum(terms.values()) == 1009 and "(MIT OR GPL-3.0-or-later)" in terms)
    chk("gascity.notice_markers_only_license_file", [p for p, v in (g(hl, "notices") or {}).items() if v.get("markers")] == ["LICENSE"])
    drift = sorted(p for p, v in files.items() if v.get("blob_v152") != v.get("blob_v153"))
    chk("gascity.v1.5.3_drift_is_go_mod_and_sum_only", drift == ["go.mod", "go.sum"] and gc.get("tag_v1.5.3_commit") != t152
        and g(gc, "releases", "v1.5.3", "published_at") > g(gc, "releases", "v1.5.2", "published_at"))
    chk("gascity.cross_spawn_still_affected", g(r09, "cross_spawn_affected") is True and g(r09, "advisory_matches") == 238 and g(r09, "manifests") == 10)
    chk("gascity.upstream_license_mit", gc.get("repo_license_spdx") == "MIT" and g(r09, "source_terms") == "MIT" and g(r09, "terms_status") == "REVIEW_REQUIRED")
    # the two open owner rows still say what this folder claims to resolve
    q = ev.get("ledger/overseer/OWNER_QUEUE.md") or ""
    chk("queue.rows_unchanged", "three native builds unverified, five terms unresolved, isolation unproven" in q.lower() and "Gas City lacks an admitted dependency set and disjoint disposable worktrees" in q)
    return out


def main(mode):
    lock = json.loads((HERE / "hi34.lock.json").read_text(encoding="utf-8"))
    snap = json.loads(read_bytes("ops/genesis_hi34/upstream_snapshot.json"))
    ev, bad = load(lock)
    res = [(f"load.{b}", False) for b in bad] + checks(ev, snap, lock)
    for n, ok in res:
        if mode == "report" or not ok: print(("PASS " if ok else "FAIL ") + n)
    failed = [n for n, ok in res if not ok]
    print(f"{len(res) - len(failed)}/{len(res)} checks passed" + (f"; FAILED: {len(failed)}" if failed else ""))
    return 1 if failed and mode == "contract" else 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("contract", "report"):
        sys.exit("usage: check_hi34.py contract|report")
    sys.exit(main(sys.argv[1]))
