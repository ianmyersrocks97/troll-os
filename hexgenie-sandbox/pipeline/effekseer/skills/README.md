# Effekseer VFX skill boundary

`effekseer-vfx-skill` may be used only from a **locally pinned** copy. This factory does not clone, download, or `pip install` Effekseer, OpenFX, or related skill repositories.

## License

Effekseer and EffekseerForWebGL are MIT-licensed. Recipe JSON and sidecar metadata in this tree are original HexGenie factory records. Do not vendor unpinned upstream skill code into `hexgenie-sandbox/`.

## Local pin requirements

A compile may run only when all of the following are true:

1. An owner-recorded pin exists (commit SHA or release digest) for the Effekseer CLI.
2. The CLI binary lives on a local path named by `HEXGENIE_EFFEKSEER_CLI` or `pipeline/effekseer/pin.json`.
3. Network is not used to fetch the tool at bake time.

If the pinned CLI is absent, `pipeline/effekseer/build_vfx.py` reports `BLOCKED` / `NOT_RUN` and writes honest sidecars with `"binary_status": "awaiting_pinned_effekseer_cli"`. It does **not** fabricate `.efkefc` binaries.

## Cross-model filmstrip rubric gate

When a compiled effect eventually exists, authoring and review stay split:

1. **Claude-author** writes or revises the recipe and a filmstrip capture plan.
2. **Codex `vfx-review`** independently scores the filmstrip against the rubric: silhouette read at 64–128 px, attach-bone alignment, duration match to `abilities.json`, no WebGL state leak after playback, and fallback color/`fallbackKind` parity.
3. A recipe ships only after the reviewer records pass/fail. The author does not self-approve.

Until the pinned CLI exists, filmstrip review is `NOT_RUN` and the runtime uses `EffekseerBridge` procedural fallbacks.
