ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=90a1a8ec8af8c4747bd192d8ab5fbb1514252a71

**C1 (shared path, isolation, read-only stats).** Met. The Role and Recorder bind per-role nonce, work and previous digest (character_recording.py:331-352). Fern 0, Rami 0 and Wisp 0 have distinct audio, GLB and AVI hashes, and Fern 1 is a fourth distinct clip (before-test.log:6,12,18,24). The GetStats counters are read-only (delta output 0, before-test.log:25). The report's totals reconcile with the logs: 478 index entries, 522 chunk visits and 243 keys.

**C2 (independent readback).** Met. read_avi (test:581-630) walks exact RIFF, index and PCM bounds without trusting the producer. geometry (test:686-750) checks each frame's pose, aperture and firefly. Contract log lines 11-34 reject swapped, stale, foreign-actor, foreign-audio, last-sample and 100 ms mouth-only edits, including seven with intact layout. Oversize input is bounded (10 MiB, 63 frames).

**C3 (consent, interruption, fallback).** Met. Interrupt, revoke, STOP, expiry, render-error and revoke-on-release were all denied with 0 bytes released and state cleared (security log:10-15). Recording fails closed with no silent audio fallback (new launches 0, security log:16,19). The fresh grant re-recorded Wisp with the identical hash (security log:18).

**Objections and limits**
- The geometry background is rebuilt from the clip's own frames (test:691-697). That covers the static sky only, so it is a weak self-reference.
- A single private driver is trusted, and the report concedes this.
- No device sync, phoneme, OBS or live claims are supported.
- Not viewed: before-fallback.log and other non-listed logs.