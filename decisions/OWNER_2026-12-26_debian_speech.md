# Debian English speech pack for the private test image

On 2026-12-26, the owner was asked

> Can I add Debian’s signed 24 MB PocketSphinx English pack to the private test image for offline dictation? HIVE’s AGENTS.md requires your exception for its model format. Windows dictation and taught Linux phrases already work. This would cover only version 0.8+5prealpha+1-15 on the isolated D: test image, with no public distribution.

Ian replied

> I aprove all additions

This grants the format exception only for Debian's signed `pocketsphinx-en-us` version `0.8+5prealpha+1-15` in the isolated private D: test image with `HX_LOCAL_TOOLS=resources-speech`. Its SHA-256 is `6bf9ef84f7dd96f497ff29a725e2a15500e9b8f73869f6854293aab7310ee28c`. Verify the signed index, archive and installed data. Preserve Debian's notices.

Speech supplies an editable transcript. Running a task still requires the normal independent approval. This exception permits no other pack, format, version, shared cache or stock image changes, public distribution or continuous microphone access. Existing STOP, profile, guest and data boundaries remain in force.
