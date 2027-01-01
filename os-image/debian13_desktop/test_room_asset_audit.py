"""A reviewed encoding collision cannot exempt a second occurrence or edited input."""
from pathlib import Path
import base64
import hashlib
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import image_audit as audit


def test_only_current_bridge_guard_reports_policy():
    source = (audit.SCAFFOLD / "v4_forge/app_bridge.py").read_bytes()
    policy = []
    assert audit.scan_agpl(audit.BRIDGE_POLICY, source, policy) == []
    assert [r["match"] for r in policy] == ["AGPL"] * 3
    assert audit.scan_agpl(audit.BRIDGE_POLICY, source + b"# Never bundled\n", [])
    assert audit.scan_agpl("unrelated.py", source, [])
    assert audit.scan_agpl(audit.BRIDGE_POLICY, source)  # No policy reporting, no exemption.


def test_only_current_scout_guard_reports_policy():
    source = (audit.SCAFFOLD / "scout/screen.py").read_bytes()
    policy = []
    assert audit.scan_agpl(audit.SCOUT_POLICY, source, policy) == []
    assert [r["match"] for r in policy] == ["agpl", "AGPL"]
    assert audit.scan_agpl(audit.SCOUT_POLICY, source + b"# Never bundled\n", [])
    assert audit.scan_agpl("unrelated.py", source, [])
    assert audit.scan_agpl(audit.SCOUT_POLICY, source)  # No policy reporting, no exemption.


def test_vendor_license_mpl_secondary_only():
    mpl = (
        b'"Secondary License" means either the GNU General Public License, '
        b'Version 2.0, the GNU Lesser General Public License, Version 2.1, '
        b'the GNU Affero General Public License, Version 3.0, or any later '
        b'versions of those licenses.'
    )
    assert audit.audit_files({"usr/lib/hexgenie/vendor/pkg/LICENSE.eigen": mpl}, [], {})[:2] == ([], [])
    assert audit.audit_files({"usr/lib/hexgenie/vendor/pkg/LICENSE.eigen": mpl + b"\nLicense: AGPL-3.0-only"}, [], {})[0]
    assert audit.audit_files({"usr/lib/hexgenie/vendor/pkg/LICENSE.eigen": b"x" + mpl + b"AGPL-3.0-only"}, [], {})[0]
    assert audit.audit_files({"usr/lib/hexgenie/vendor/pkg/code.py": mpl}, [], {})[0]


def _asset(monkeypatch, extra=b""):
    # This small valid base64 value also spells a licence token.
    data = base64.b64decode(b"AAA/AGpl/AAA") + extra
    encoded = base64.b64encode(data)
    monkeypatch.setattr(audit, "_ROOM_ASSETS", {"model": (
        len(data), hashlib.sha256(data).hexdigest(), b"AGpl")})
    return b'<template id="model">' + encoded + b"</template>"


def test_only_the_reviewed_encoded_occurrence(monkeypatch):
    block = _asset(monkeypatch)
    monkeypatch.setattr(audit, "CHUNK", 80)
    monkeypatch.setattr(audit, "OVERLAP", 70)
    html = b"x" * 55 + block
    stats = {}
    assert audit.audit_files({audit.ROOM_INSTALL: html}, [], stats)[:2] == ([], [])
    assert [r["offset"] for r in stats["room_encoding_matches"]] == [html.index(b"AGpl")]
    # The same bytes in a second location, including identical surrounding
    # context, must never be suppressed by chunk overlap deduplication.
    copy = html + b" " * 100 + html + b" " * 100
    assert len(audit.audit_files({audit.ROOM_INSTALL: copy}, [], {})[0]) == 2
    for name, sample in [
        ("unrelated.html", html), (audit.ROOM_INSTALL, html.replace(b"/AAA", b"/ABA")),
        (audit.ROOM_INSTALL, html.replace(b"/AAA", b"/!AA")),
        (audit.ROOM_INSTALL, html.replace(b"model", b"other")),
        (audit.ROOM_INSTALL, html + b" SPDX-License-Identifier: AGPL-3.0-only"),
        (audit.ROOM_INSTALL, html + b" <!-- mellow -->"),
    ]:
        assert audit.audit_files({name: sample}, [], {})[0]
    assert audit.scan_chunked(audit.ROOM_INSTALL, html)[0]
    assert audit.audit_files({audit.ROOM_INSTALL: html + b" -----BEGIN PRIVATE KEY-----"}, [], {})[1]


@pytest.mark.parametrize("extra", [b"License: AGPL-3.0-only", b"-----BEGIN PRIVATE KEY-----"])
def test_even_pinned_data_is_checked_after_decoding(monkeypatch, extra):
    html = _asset(monkeypatch, extra)
    assert not audit._room_collisions(html)
    assert audit.scan_chunked(audit.ROOM_INSTALL, html, [], stats={})[0]


def test_built_room_reports_known_asset_hashes():
    room = audit.SCAFFOLD / "interface/genesis/Pantheon.local.html"
    if not room.exists():
        pytest.skip("Build the optional Home Room to check its full encoded assets")
    blob = room.read_bytes()
    assert audit.room_matches_pin({audit.ROOM_INSTALL: blob})
    stats = {}
    assert audit.audit_files({audit.ROOM_INSTALL: blob}, [], stats)[:2] == ([], [])
    assert {r["asset"]: r["sha256"] for r in stats["room_encoding_matches"]} == {
        key: item[1] for key, item in audit._ROOM_ASSETS.items()}
