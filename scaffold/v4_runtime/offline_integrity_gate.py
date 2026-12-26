"""Static bundle and source offline integrity auditor for HexGenieOS.

Charter references:
- v4 §6.2 / 3B (Offline Integrity Gate: scans HexGenieOS.html and JS/MJS/HTML sources
  under scaffold/interface/genesis/ and fails if any runtime fetch/src/href/import
  references storage.googleapis.com, cdn.jsdelivr.net, unpkg.com, or any unapproved
  external http(s):// URL in executable JS/HTML contexts).
- §5.1 (Data classes): Static source audit stays local/P1-max; declared DATA_CLASS_MAX = "P1".
- §12 (Module metadata): HANDSFREE_LEVEL = "H0", DATA_CLASS_MAX = "P1".
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable, Optional
from urllib.parse import urlparse

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

FORBIDDEN_CDN_HOSTS: frozenset[str] = frozenset(
    {
        "storage.googleapis.com",
        "cdn.jsdelivr.net",
        "unpkg.com",
        "esm.sh",
        "cdnjs.cloudflare.com",
        "cdn.skypack.dev",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "ajax.googleapis.com",
    }
)

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

ALLOWED_XMLNS_URIS: frozenset[str] = frozenset(
    {
        "http://www.w3.org/2000/svg",
        "http://www.w3.org/1999/xhtml",
        "http://www.w3.org/1999/xlink",
    }
)

ALLOWED_SCHEMA_URIS: frozenset[str] = frozenset(
    {
        "https://json-schema.org/draft/2020-12/schema",
        "http://json-schema.org/draft-07/schema#",
    }
)

# Exact SHA-256 hashes (LF-normalized) of the bundled static license <template> elements:
# - JetBrains Mono SIL OFL 1.1 (<template id="license"> in HexGenieOS.html & Pantheon.local.html)
# - three.js MIT License (<template id="three-license"> in Pantheon.local.html & Arena.local.html)
# - JetBrains Mono SIL OFL 1.1 (<template id="font-license"> in Arena.local.html)
# - MediaPipe Apache 2.0 (<template id="mp-license"> in Arena.local.html)
PINNED_LICENSE_TEMPLATE_SHA256: frozenset[str] = frozenset(
    {
        "9dba9f45587f10559722865381a24a2dfa1404cff33e9ae41e012d845b62c367",
        "045a3480f88de950b25ab428edff436abbc64a135f8c787e75452b995231e14e",
        "6215d143730998718dc252ebcc3cd7b0b42b4684376806e37092af6718465c8e",
        "8708477965f28419cda2a20849c0cbb29fbd6554fd94e238f63e3a79e1036638",
    }
)

# Exact SHA-256 hashes (LF-normalized) of the 93 bundled Three.js comments in
# Pantheon.local.html that mention reference documentation URLs (zero HTML resource-loading tags).
PINNED_COMMENT_SHA256: frozenset[str] = frozenset(
    {
        "03c590a204c728991124939de86446747fcdf000cb8c89fceb64c3e8871dcbc2",
        "05674ec1454394136d1f34c4b640ca5ce7c200a8d1134cea0303c8a290be9d6d",
        "0cd3d488aa57c2cd2fe9b1fde1c8afc0097d1ef54abaab6587dbe3e565d8741e",
        "0f46aa46594ece1407156442a780d580e515a354dfaa27ec6ff94386efd520e4",
        "10177396066ed519d0fce950c9fc398f3d227f606c9264ed1ad742343bf9219d",
        "10eea69096ec1fdbf93b291c5821ba1ec8a09f28f52aa16655f0e13f328c5b2a",
        "1291fd6b4299e8efd052bd69a839f47df6a1a638c4d475ad84e93ee860c34870",
        "1327ca7467adabe466b54d567430ac803c6159d65da328b0766be810ed73c255",
        "13c058fc4532ccea9d87ceaa9cbd9e06441d689e361b3a8e0b898f4a84a78716",
        "14493779163a3db253364c851144006541ee01b8a823d1d27883f6f9e508a916",
        "1639367f9dbb1fb87fd819c9a1e7233a078a190dcdfb8bcfd8ad99b5a9962a7b",
        "17f994cc5af0d369f1eec4e96a886b58569dce083d1e4d108cd2f33eea3e0bb9",
        "188a225bf4e7124c4e361a7be0119218525c3c143770408524e292d6c1a05169",
        "2141dadc8c4a759ee9d85b729ceea6dda1a6437da06d7c9164d7be68fd7c1c4e",
        "22519a01007cb1ddc225ef2e4099b166ac4d50a56bb0b60c292efeff503d7cbe",
        "228e000c68020ae8762e7562319d6ca3df84f4cde6464c79a4bb6db3a8c6eecc",
        "2540277c0035c2a28b7e2fa4c718ef98f259ba14363e55d93c6d6f0203dce1b4",
        "270d91a8fa618188d039c0d63de2a6ca71515148525478015d341a55ed88ade3",
        "2ad2089f2217f25e3d3d4ddb7d8a8533e5a61edf039877061de98b64a48b0702",
        "3627f60358fdd6943aeaddeed6cc1d71ede7da263a9b4671bd4055fe5ff8966c",
        "36eeafb2ddc603a3ccb20e05b050e4b04d318ec904ed14fdca4cc440cad33350",
        "38cd0e52684f09b21d4e433f70e4f47dde1109a9671bd03d8fdcecc79f50a06f",
        "3b14dfd707b63324cb6ef03716746f1d9c207500ba850ea212556e5be85f9076",
        "3bd7341d68db5be2fbccc3c26c641ba63b4a258c88276f1e525dcc59937ee62d",
        "3d0c030bf02a9289e0014cfa1375a3249367c832ee3adf495ea60b3e30207738",
        "3e62120f2fa917bcb14d0172ced227ba3242827d98301617d42a2272fa74cb5a",
        "44a223bc656ba85ea8afec9f04740bc81466556f184dbbb18b38f1591caf6a84",
        "45f102742c51e3c57f9a81c1c9291a6528ab8da2ce23550a83b2689e0ccd7f37",
        "4635c01112b41b3f20ce3fe08c3e0730ab63717b9e0acc074e76898138f00174",
        "4fd450a4c633517c43ba93a2ac294b275c6db64161cc16232b6ec43b926162e2",
        "5096820d1be1c506e83959bacff37616d1d2b5df9fb130fc10584241d4f5db03",
        "51ceb2291519006c8f67554b55b6c160f24e2c5bb1df368169ea1789da3d3c8a",
        "52ee0635b4abc3cdb2c5d0bd676333f859ebb4ad33f312f49ad66b1830ce9c9d",
        "559eb2ddb07857f7fa87014d1adf3d355e2a7ab2e3b14a257bc68d5e292e3132",
        "5aaf6d1b8b2f51cdf43ed06e3905dd620008adbed977504eabb7018179339352",
        "5d1353999babf667b931268d3f2f496008189d90939d66e24963167b26498f82",
        "5e68853f212127cd14cbe42e4a4acfe82779b334b4d3bb5a2a450262f7d247dd",
        "602605e71df848c14069c48c9bac3e18262181d0139a3fda3099f896f5c14a54",
        "644eb4e109a0dcf466316a8ba26705a490db3d02a3d845815fe9728699ae8d94",
        "738726af7ecdcad71d66c483e4ac92a1d1a2c8b280911b9bf5aba4f9c3c59a02",
        "73ff8bc75d5a3691d4ba9d1367a5e7ed27299ec110428fdd6e5857376caf8653",
        "75851e0731fd56acfbee89afb53f481e2334d7e4e02fdc0231a40a79fc7e36f4",
        "779d0323f843d4041380a0f2f3d52e8e7adf18d836372e197610540904bb449c",
        "78af6d4db2b79e498a06d1fdaa1e15a97561d675a9f507b51df763c0eedb5bb8",
        "82ff06fb926e5e0724eac31a95997eb1448959e204923e3e2570c8b9a1196644",
        "83eb0e8119d0fcd9c0305c3e49f4126fbd113ad4465e11cc74017ab0669752ec",
        "85f7070f9691e4f449a9a80787520cd1cc58f3548b83ff3cecd6184d86347715",
        "862f59591d0b0a639921ab0179c78c9c2be6585e48b467b9ac651b9e2d93db76",
        "8caeabbf4447c724fd3c17900c9145b6315870ece28c3f9ae3365fd08764556b",
        "8decf5df546734e609d811245b7ff60123cc0a2f452628998b32a6a27d7a968f",
        "8e5ccd3a52d37d447d83297a93293029a3ed15afdf2127b41ca2572bfe175d68",
        "8e9bb9db6c0e12285de588ad34eb3fc101dd978b962d29776d31ada11b4b8fc7",
        "96acdb15cf0e4184f96a717bc1dae378eefcf617104d5dbcde562b9ab2650087",
        "97e97bd16340468c5e8f640fcde2478d85231d022581b0feda470ba56b1752da",
        "9b49597635896ea16d0cde58472ff7139a8cf8c04a54a393b12df036b0ccf85e",
        "9b9f18f9bec653d4a450b96c0dd64ec2539289c4b1ebc28f9b7d0603474cdfe3",
        "9bc3427574febfc45112c96a0bd9076087a00978cb6a3859e479b306ceb4af8e",
        "9be55e53f6ca1d6c4855b48d3449de9a6a768f337894f0bfeda9e938a4a3b5ba",
        "9c73fa85298d447b4fdccefb007e2a00a85a3f9e087f9dfe416067bd03357aa7",
        "9ec6aafae8ba78e767b5522ec23e153de30cf39f393868b75657403c27799f26",
        "a19192b5c9a89ba656622177204f67317de81eef4f25e92549e0698cb66ec271",
        "a19269461964a1fdc9b1957d28001a3635384db6f635ab9bb7d1914266ab4f8e",
        "a5585439fb72e82ba9aa8042d36a15b46b1f73e1f0169aab478aa4db4626862b",
        "a650bdcb74db332d6e34cc1898873a6d35864731017409e36610f51a8c7ca6eb",
        "aa0438857e1c140daa614f442be94fe611a8f67060d2fc2fbae7d07cc88596da",
        "aa4b2a75e67b4d9bc7674f51c67c3dfa056bbfbccee5dbb06424be11246ea619",
        "abc7d2f7b14f22b44a07295e1b4dda67828b14ed4eef0ecc4ffc50e692142ec5",
        "af9e08faca35ff0d06d48f7dbf1e7e80e472e5614dbcca20a1aacd6320c8e663",
        "b1be1c786594e49d8d21d7a04b621049d835a7590d87240a6cde0a0557496437",
        "b8c16ad358078857f619e2c6be8a16b1fa4c5be0d07541ae3ca028c25a1b4ea9",
        "b9d58aee4d55395858484beb15f8daf4dcd374151adf919268d102ac9e478559",
        "be11be1840dad5379380617be78e5b7c231dfe60c1f0d72caae54b4386ff801a",
        "bfaa43dc7ec7b0db2408ecd3e9c2a4fcb381caae02dfe92be7f11379da5bd4ee",
        "c06b88a4b37c774bd81f8fea1318733be1ebe9fa5b3a89cb12713cdaa6faeca5",
        "c3780d410cf228882a04983d05f282788bd299993398fdefaa9abc533836636f",
        "c6cb5cd05100332ff57116bf622cc2c3cc5f817bfd17dd15d38b774c9add7ead",
        "cc4f834b9b8d27e2cf2561067994736af13f220f8196c006c8582944eb58b8cf",
        "cd67576a7c764757a46ba24d2402acfc2bcf2fce279877dc3fce624655f1d86b",
        "cffbd3e0408a83b98eb48eae474b22572502bc18493103a1ceb27f61f79aa880",
        "d145deac92a9b6fff2ff677e285305a025a76ed8a8663444bb302ca06ea74c3c",
        "dab86fea3873f8698dec9383286215eb63eab0e03731f172fba7ef51dc4e0578",
        "e091bc15663a0bd73d28590a518d6bf3b7ba2daa07a703aa2f7b5a1420d75bfc",
        "e3402f6002815b852a7c2adf47b23dd7df2e4455f9eb3103bfd32dd9f923d260",
        "e66999b5b20ba9547df625caf9cddeadeea61a032e49c3640774de64d421d4f8",
        "e8573c6a3f8ff48d4d7500b5b51dc0e5cc7d5696fe07bd43adc4a60263efec78",
        "e961a9148aa29c2a11a7c2c015a66fb40407a76715267718bae45be7d2599875",
        "ebca36c43526f6963bdc583f325425280ba4e07c606ebe69ad783c663614badf",
        "f06e0bf0df7d9daae76d662d24a93df16b64c273b18b9da174f03cc820ba630d",
        "f3578281efe5b52cd72d5040c9f98123ca995a87a7d998871cb3d38bf0e2d462",
        "f5e095dc260c10e362ea6e534c2025e30e6d2f3c23a7157c2263dad8a93b1abe",
        "f6d8bd6d7c897889edb47f6b071e4dc4bdef18db0792286bce475fa57595f1c9",
        "fadfa4cd58fc0bd11b5e2069fd69607c748a8d0acfee665288547a3f86fc6991",
        "fdb29d9d529bf03869fffafa21222a9b5797fe61e8489e1cfe4f7dfd8f4e5d92",
    }
)

SCANNABLE_EXTENSIONS: frozenset[str] = frozenset({".html", ".htm", ".js", ".mjs"})
DEFAULT_SKIP_DIRS: frozenset[str] = frozenset(
    {"vendor", "fixtures", "recordings", "snapshots", "node_modules", ".git", "__pycache__"}
)

# Match http(s)://... URLs in text
_HTTP_URL_RE = re.compile(
    r"""(?:https?|wss?)://(?:\[[0-9A-Fa-f:.]+\])?[^\s"'`<>()\\{}\[\]]*""", re.IGNORECASE
)
# Shared protocol-relative authority fragment: optional userinfo, domain/IPv4/IPv6 host, optional port.
_PROTO_REL_AUTHORITY = (
    r"""(?:[^\s"'`<>()\\{}\[\]/@]++@)?"""
    r"""(?:[A-Za-z0-9.-]+\.[A-Za-z]{2,}|(?:\d{1,3}\.){3}\d{1,3}|\[[0-9A-Fa-f:.]+\])"""
    r"""(?::\d+)?"""
)
# Match protocol-relative URLs inside quotes, url(...), comma-separated srcset, or src=/srcset=/href= attributes.
_PROTO_REL_RE = re.compile(
    r"""(?P<prefix>(?:src|srcset|href|action|poster|data)\s*+=\s*+["']?\s*+|url\(\s*+["']?\s*+|["'`]\s*+|,\s*+)(?P<url>//"""
    + _PROTO_REL_AUTHORITY
    + r"""(?:/[^\s"'`<>()\\{}\[\]]*+)?)""",
    re.IGNORECASE,
)
_ANY_PROTO_REL_RE = re.compile(r"//" + _PROTO_REL_AUTHORITY, re.IGNORECASE)
_XMLNS_PREFIX_RE = re.compile(
    r"""(?:<[A-Za-z][A-Za-z0-9:_-]*(?:\s+[^<>]*)?\s+xmlns(?::[A-Za-z0-9_-]+)?\s*=\s*["']?|\.\s*(?:createElementNS|setAttributeNS)\s*\(\s*(?P<nq>["'`]))$""",
    re.IGNORECASE,
)
_SCHEMA_PREFIX_RE = re.compile(r"""^\s*["']?\$schema["']?\s*:\s*(?P<sq>["'])$""")
# Possessive tag-interior fragment + hoisted '<': O(n) scanning on unclosed quotes, tags, and end tags.
_HTML_TAG_ATTRS = r"""(?:[^>"']++|"[^"]*+"|'[^']*+'|["'])*+"""
_HTML_TOKEN_RE = re.compile(
    r"<(?:"
    r"(?P<rawtext>(?i:(?P<rtag>title|textarea|xmp|iframe|noembed|noframes|noscript|style|plaintext))(?=\s|/|>|\Z)"
    + _HTML_TAG_ATTRS
    + r"(?:>[\s\S]*?(?:(?i:</(?P=rtag)(?=\s|/|>|\Z)[^>]*+(?:>|\Z))|\Z)|\Z))"
    r"|(?P<script>(?P<sopen>(?i:script)(?=\s|/|>|\Z)"
    + _HTML_TAG_ATTRS
    + r"(?:>|\Z))(?P<sbody>[\s\S]*?)(?P<sclose>(?i:</script(?=\s|/|>|\Z)[^>]*+(?:>|\Z))|\Z))"
    r"|(?P<lic_tpl>template\s+id=(?P<q>[\"'])(?:[a-z0-9_-]+-)?license(?P=q)>[^<]*+</template>)"
    r"|(?P<tag>[A-Za-z]"
    + _HTML_TAG_ATTRS
    + r"(?:>|\Z))"
    r")"
)


_LINE_BREAK_KEEP_RE = re.compile(r"[^\n\r\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")


def _blank_preserving_newlines(text: str) -> str:
    return _LINE_BREAK_KEEP_RE.sub(" ", text)


# Unrolled-loop string patterns: linear time, no nested quantifiers (no catastrophic backtracking).
# Quoted strings cannot span raw newlines (an unclosed quote fails fast at EOL); template literals may.
# An unterminated block comment runs to end of input (a JS syntax error, so nothing executes).
_JS_TOKEN_RE = re.compile(
    r"""'[^'\\\n]*(?:\\[\s\S][^'\\\n]*)*'"""
    r"""|"[^"\\\n]*(?:\\[\s\S][^"\\\n]*)*\""""
    r"""|`[^`\\]*(?:\\[\s\S][^`\\]*)*`"""
    r"""|//[^\n\r\u2028\u2029]*"""
    r"""|/\*[\s\S]*?(?:\*/|\Z)"""
)


def _strip_js_comments_preserving_lines(source: str) -> str:
    """Replace JS comments with spaces while keeping line numbers exact.

    Fail-closed: never blanks any comment containing an http(s)/ws(s) URL, a ':'-preceded '//',
    or a protocol-relative URL (looking back to start of line), unless the comment's exact
    LF-normalized SHA-256 is in PINNED_COMMENT_SHA256.
    """
    if "//" not in source and "/*" not in source:
        return source

    def _repl(match: re.Match[str]) -> str:
        tok = match.group(0)
        if not (tok.startswith("//") or tok.startswith("/*")):
            return tok
        has_url = (
            (match.start() > 0 and source[match.start() - 1] == ":")
            or ("://" in tok and _HTTP_URL_RE.search(tok) is not None)
            or ("//" in tok and _ANY_PROTO_REL_RE.search(tok) is not None)
            or (
                tok.startswith("//")
                and _PROTO_REL_RE.search(source, source.rfind("\n", 0, match.start()) + 1, match.end()) is not None
            )
        )
        if has_url:
            digest = hashlib.sha256(tok.replace("\r\n", "\n").encode("utf-8")).hexdigest()
            if digest not in PINNED_COMMENT_SHA256:
                return tok
        return _blank_preserving_newlines(tok)

    return _JS_TOKEN_RE.sub(_repl, source)


def _prepare_html_executable_view(source: str) -> str:
    """Mask SHA-256-pinned license templates and safe JS comments inside closed <script> blocks while keeping line numbers exact."""
    def _repl(match: re.Match[str]) -> str:
        if match.group("lic_tpl") is not None:
            raw_tpl = match.group(0)
            digest = hashlib.sha256(raw_tpl.replace("\r\n", "\n").encode("utf-8")).hexdigest()
            return _blank_preserving_newlines(raw_tpl) if digest in PINNED_LICENSE_TEMPLATE_SHA256 else raw_tpl
        if match.group("script") is not None:
            sopen = "<" + match.group("sopen")
            sclose = match.group("sclose")
            if sopen.endswith(">") and not sopen[:-1].rstrip().endswith("/") and sclose.endswith(">"):
                return sopen + _strip_js_comments_preserving_lines(match.group("sbody")) + sclose
            return match.group(0)
        return match.group(0)

    return _HTML_TOKEN_RE.sub(_repl, source)


def _extract_host(url: str) -> str:
    normalized = f"https:{url}" if url.startswith("//") else url
    try:
        parsed = urlparse(normalized)
        return (parsed.hostname or "").lower()
    except ValueError:
        return ""


def _is_forbidden_cdn(host: str, forbidden_hosts: frozenset[str]) -> bool:
    if not host:
        return False
    return any(host == f or host.endswith("." + f) for f in forbidden_hosts)


def scan_file(
    file_path: str | Path,
    *,
    forbidden_hosts: frozenset[str] = FORBIDDEN_CDN_HOSTS,
    allowed_hosts: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Scan a single HTML/JS/MJS file for forbidden CDN or unapproved external URLs."""
    path = Path(file_path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    suffix = path.suffix.lower()

    if suffix in (".html", ".htm"):
        view = _prepare_html_executable_view(raw)
    else:
        view = _strip_js_comments_preserving_lines(raw)

    allowed_set = {h.lower() for h in allowed_hosts} | LOOPBACK_HOSTS
    violations: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, str]] = set()
    raw_lines = raw.splitlines()

    for line_no, line in enumerate(view.splitlines(), start=1):
        snippet = raw_lines[line_no - 1].strip()[:160] if line_no - 1 < len(raw_lines) else ""

        # 1. Explicit http:// or https:// URLs
        if "://" in line:
            for m in _HTTP_URL_RE.finditer(line):
                url = m.group(0).rstrip(".,;:")
                host = _extract_host(url)
                prefix = line[: m.start()]

                # Permit standard XML namespaces strictly in xmlns="..." attributes or createElementNS/setAttributeNS calls
                if url in ALLOWED_XMLNS_URIS:
                    xm = _XMLNS_PREFIX_RE.search(prefix)
                    if xm is not None:
                        nq = xm.group("nq")
                        if nq is None or line[m.end() : m.end() + 1] == nq:
                            continue

                # Permit JSON Schema identifiers strictly as standalone $schema metadata lines
                if url in ALLOWED_SCHEMA_URIS:
                    sm = _SCHEMA_PREFIX_RE.search(prefix)
                    if sm is not None:
                        tail = line[m.end() :]
                        if re.fullmatch(re.escape(sm.group("sq")) + r"\s*,?\s*", tail):
                            continue

                if _is_forbidden_cdn(host, forbidden_hosts):
                    reason = "forbidden_cdn"
                elif host in allowed_set:
                    continue
                else:
                    reason = "unapproved_external_url"

                key = (line_no, url)
                if key not in seen_keys:
                    seen_keys.add(key)
                    violations.append(
                        {
                            "file": str(path),
                            "line": line_no,
                            "url": url,
                            "host": host,
                            "reason": reason,
                            "snippet": snippet,
                        }
                    )

        # 2. Protocol-relative URLs (e.g. "//cdn.jsdelivr.net/..." or "//unpkg.com/...")
        if "//" in line:
            for m in _PROTO_REL_RE.finditer(line):
                url = m.group("url").rstrip(".,;:")
                host = _extract_host(url)
                if not host or host in allowed_set:
                    continue
                reason = "forbidden_cdn" if _is_forbidden_cdn(host, forbidden_hosts) else "unapproved_external_url"
                key = (line_no, url)
                if key not in seen_keys:
                    seen_keys.add(key)
                    violations.append(
                        {
                            "file": str(path),
                            "line": line_no,
                            "url": url,
                            "host": host,
                            "reason": reason,
                            "snippet": snippet,
                        }
                    )

    return violations


def _is_test_filename(name: str) -> bool:
    low = name.lower()
    return (
        low.endswith(".test.mjs")
        or low.endswith(".test.js")
        or low.endswith(".spec.mjs")
        or low.endswith(".spec.js")
    )


def audit_offline_integrity(
    target: str | Path,
    *,
    include_tests: bool = False,
    include_vendor: bool = False,
    forbidden_hosts: frozenset[str] = FORBIDDEN_CDN_HOSTS,
    allowed_hosts: Iterable[str] = (),
) -> dict[str, Any]:
    """Audit a file or directory for offline integrity compliance (v4 §6.2).

    Returns a structured report with ``passed``, ``scanned_files``, ``skipped_files``,
    ``violation_count``, and ``violations``.
    """
    root = Path(target)
    if not root.exists():
        raise FileNotFoundError(f"Offline integrity audit target does not exist: {root}")

    scanned: list[str] = []
    skipped: list[dict[str, str]] = []
    violations: list[dict[str, Any]] = []

    if root.is_file():
        scanned.append(str(root))
        violations.extend(
            scan_file(root, forbidden_hosts=forbidden_hosts, allowed_hosts=allowed_hosts)
        )
    else:
        skip_dirs = set(DEFAULT_SKIP_DIRS)
        if include_vendor:
            skip_dirs.discard("vendor")

        for path in sorted(root.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(root)
            rel_parts = set(rel.parts[:-1])
            if rel_parts & skip_dirs:
                skipped.append({"file": str(rel.as_posix()), "reason": "excluded_dir"})
                continue
            if path.suffix.lower() not in SCANNABLE_EXTENSIONS:
                skipped.append({"file": str(rel.as_posix()), "reason": "non_executable_ext"})
                continue
            if not include_tests and _is_test_filename(path.name):
                skipped.append({"file": str(rel.as_posix()), "reason": "test_file"})
                continue

            scanned.append(str(rel.as_posix()))
            violations.extend(
                scan_file(path, forbidden_hosts=forbidden_hosts, allowed_hosts=allowed_hosts)
            )

    return {
        "passed": len(violations) == 0,
        "target": str(root),
        "scanned_count": len(scanned),
        "skipped_count": len(skipped),
        "scanned_files": scanned,
        "skipped_files": skipped,
        "violation_count": len(violations),
        "violations": violations,
    }


def _main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else Path("scaffold/interface/genesis")
    report = audit_offline_integrity(target)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "FORBIDDEN_CDN_HOSTS",
    "LOOPBACK_HOSTS",
    "PINNED_COMMENT_SHA256",
    "PINNED_LICENSE_TEMPLATE_SHA256",
    "SCANNABLE_EXTENSIONS",
    "scan_file",
    "audit_offline_integrity",
]
