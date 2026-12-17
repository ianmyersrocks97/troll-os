"""One-shot bounded fetch of candidate A's two pinned layer blobs (stdlib only). NOT part of the offline verifier.

Run: python -I -B fetch_layers.py --out DIR [--probe]
Anonymous only: a public pull token from quay.io, sent to quay.io only (never to the CDN). HTTPS only.
Pinned digests and sizes come from ../fedora_min/candidate.json. Each blob is streamed to a .part file,
hashed while streaming, refused if it exceeds the pinned size, and renamed only when length and sha256
both equal the pin. Nothing is extracted or executed. 500 MB combined cap.
"""
import hashlib, http.client, json, os, ssl, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = os.path.join(HERE, "..", "fedora_min", "candidate.json")
TOTAL_CAP = 500 * 10**6
CDN_SUFFIXES = (".quay.io", ".cloudfront.net")  # recorded hosts are checked again in the report
REPO = "bootc-devel/fedora-bootc-44-minimal"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def open_once(url, headers):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https":
        raise SystemExit("refusing non-https URL")
    op = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        return op.open(urllib.request.Request(url, headers=headers), timeout=60), None
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return None, urllib.parse.urljoin(url, e.headers["Location"])
        raise


def token():
    q = urllib.parse.urlencode({"service": "quay.io", "scope": "repository:%s:pull" % REPO})
    r, loc = open_once("https://quay.io/v2/auth?" + q, {"User-Agent": "generic-client"})
    assert r is not None and loc is None
    return json.loads(r.read(65536))["token"]


def fetch(layer, out, tok, probe):
    dg, size = layer["digest"], layer["size"]
    final = os.path.join(out, dg.replace(":", "_"))
    if os.path.exists(final):
        return {"digest": dg, "status": "already_present"}
    url = "https://quay.io/v2/%s/blobs/%s" % (REPO, dg)
    r, loc = open_once(url, {"Authorization": "Bearer " + tok, "User-Agent": "generic-client"})
    host = urllib.parse.urlsplit(loc).hostname if loc else "quay.io"
    info = {"digest": dg, "pinned_size": size, "redirect_host": host}
    if loc:
        if not (host and host.endswith(CDN_SUFFIXES)):
            raise SystemExit("redirect host not allowed: %s" % host)
        if probe:
            info["status"] = "probe_only"
            return info
        r, again = open_once(loc, {"User-Agent": "generic-client"})  # no Authorization to the CDN
        assert r is not None and again is None, "unexpected second redirect"
    elif probe:
        info["status"] = "probe_only"
        return info
    h, n, part = hashlib.sha256(), 0, final + ".part"
    with open(part, "wb") as f:
        while True:
            c = r.read(1 << 20)
            if not c:
                break
            n += len(c)
            if n > size:
                raise SystemExit("blob longer than pinned size; aborting")
            h.update(c)
            f.write(c)
    if n != size or "sha256:" + h.hexdigest() != dg:
        raise SystemExit("length/hash mismatch for %s (%d bytes)" % (dg, n))
    os.replace(part, final)
    info.update(status="fetched", bytes=n)
    return info


def main(argv):
    out = argv[argv.index("--out") + 1]
    layers = json.load(open(PINS))["dev_minimal"]["layers"]
    assert sum(l["size"] for l in layers) <= TOTAL_CAP
    os.makedirs(out, exist_ok=True)
    tok = token()
    print(json.dumps([fetch(l, out, tok, "--probe" in argv) for l in layers], indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
