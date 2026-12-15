# W34-ROLLBACK a1 builder handoff

Codex, EXTEND. Awaiting independent review. Commit `ce05b5a9e177d0301a88aed0c43caf1de286be75` on `hive/W34-ROLLBACK-a1`, parent `11f59b11e2263737c4042302efe6469f22ded794`. Only the three named files changed.

The synthetic SSH 255 control fooled the historical predicate. Replay rejected it at `switch-unsigned`. A match requires seven events tied to the caller's run challenge and three independently supplied image digests. See [report](../../../../../reports/W34_ROLLBACK.md) and [post-commit checks](builder-tests.log).

Pinned Windows Python 3.11.9 -IB. W34 test 0, contract 0, security 0. W20 contract 0, 75 inputs read twice, SHA-256 `8fddf103d1afdce98e113a103309cddd5451fc7ab86c5fa2950d129610a2285d`. Git diff check 0. Initial CLI contract exit 1 exposed CRLF output. Explicit LF fixed it before commit.

VM and signature verification NOT_RUN. Release BLOCKED. This offline profile cannot authenticate the observer or prevent challenge reuse. No guest, network, service, installation, signing, model, publication or release actions.
