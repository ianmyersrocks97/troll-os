ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=b84be37b2e26a135e1139d1f9b7e1a70cb4133cd

**C1 (pipeline and measurement): pass.**
- `file_character.py:158-216,310-340` runs one grammar, one Zira voice and one config-driven path for three actors.
- `_native` recognizes through `-File` on the pinned helper (`:260`) and checks engine identity, hashes and confidence ≥0.80 (`_choice`).
- `test_file_character.py:669-676` and `:627-632` check timing and samples against an independent decode.
- Silence (`:742-767`), the wrong-choice mutation (`:808-821`) and the nine distinct replies in before-test.log cover the changed-input and plausible-wrong-answer requirements.
- Weak spot: `end = last+2205` (`:460`) is a fixed 100 ms rule, not a measured end-of-turn.
- Recognition is limited to three phrases, and the report says so.

**C2 (binding and isolation): pass.**
- `_Binding` (`:396-436`) binds work ID, operation, destination, digest over the manifest, and expiry.
- A claim marker consumes each attempt, and `permit` goes through the W04 gateway.
- Environment and profile are private per child (`:244-251`), and STOP is checked at every boundary.
- Security tests cover grant swaps, missing or foreign grants, stale expiry, a denying gateway and revocation (`:869-891`).
- The code launches no microphone, speaker, OBS, network or memory path.

**C3 (failure handling): pass.**
- Timeout, STOP and revoke each kill and reap a child (28.5, 5.6 and 5.4 ms in before-security.log).
- Interrupt, malformed samples, a missing engine (`FileNotFoundError`), replay and restart denial are exercised.
- The retained-media fallback (`:828`) reproduces the same edit hash with no launch.
- Per-stage times are reported, with live latency, device sync and perceptual quality stated as unknown.

**Isolation:** scratch is removed, no WAVs are retained and nothing is published. The test-only `approve()` grants are synthetic, which the report states.

**Objections (minor):** the report's timing ranges come from the builder's runs and differ slightly from the before-*.log runs, with the same order of magnitude. Interrupt timing measures metadata delivery only, not audio.