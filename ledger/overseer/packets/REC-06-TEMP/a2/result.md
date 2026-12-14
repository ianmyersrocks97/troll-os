# REC-06-TEMP a2 result
Status: BUILT
Branch hive/REC-06-TEMP-a2, commit 51315de5066b664b5ce5dd24986527eb26dc2da0 (parent 1bce9b6)
Files: os-image/scripts/image_gates.sh (100755, LF), os-image/tests/test_image_gate_temp.py, os-image/.gitattributes
Command: python -IB os-image/tests/test_image_gate_temp.py (Git Bash, fakes only) -> exit 0, 16/16 PASS; log builder-test.log
Criteria:
1. Per-invocation scratch/report dirs, cleanup on success/error/TERM (test_interrupt_cleans_owned_only, sentinels, parallel/repeat).
2. Precedence line, 3 licence gates, secret scan kept (precedence matrix). Create/export/removal failures keep tool code and print no success line. cid is set only after successful create and exact 64-lowercase-hex check (test_failed_create_stdout_never_owned, test_malformed_success_id_refused). Removal failure fails the run with one bounded retry and exact id (test_persistent_removal_error_fails_closed).
3. Fakes chmod 755, script copy 755; every launch first checks that syft/python3/podman resolve to the fixture path (security_misrouting_detected shows refusal before launch). Newline test asserts rc 64 + "unsafe release id".
Not done: no real tools, no real image gate run, POSIX-host run not performed (Windows only).
Failure class: none. Tokens/RAM: unknown.
