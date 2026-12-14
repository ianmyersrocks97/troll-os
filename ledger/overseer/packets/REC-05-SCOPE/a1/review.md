ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=7eaf219a1c9e029b020c47510f8505ce0bfd0a8b

Static review only. Root D:/hive-work/hx-resume-20261213/integration, branch hx/next03-20261213, owner decision file present. No candidate code was run.

## Criteria
1. **Scoped port, context-local, reversible.** `collector_scope` uses a ContextVar (default ENDPOINT) and resets the token in `finally`. Port check is `type(port) is int` and 49152..65535, which rejects bool, int subclasses, strings and floats. The scoped value feeds `collector_config` (receiver only), `environment()` (OTLP endpoint) and all three Codex exporters (logs, traces, metrics) in `codex_config_args`. Redaction, allowlists, span attributes, identity and the 4318 default are untouched. The diff changes only those four sites. `test_receiver_only_change` asserts that the scoped config equals the default config apart from the receiver.
2. **Real runner path and offline regressions.** `test_runner_arguments_both_roles` drives `runner.execute` with both role orders and checks the real `child_env` and `codex_config_args` output. It covers nesting, exception unwind, concurrent threads, a copied context and a plain thread falling back to the default. It also covers invalid port types, hostile endpoint strings and `start_collector` being refused inside a scope before verification. Sockets and Popen are patched to raise, so the tests are offline. Callers (`run_workorder.py:94,406`, `gwenv.py:46`) go through these functions, so the same-process scope reaches all of them.
3. **No env or CLI override, real synthetic evidence.** The environment is rebuilt from an allowlist, and `test_untrusted_environment` shows that injected OTEL, HIVE_COLLECTOR_PORT and proxy variables are ignored. The probe-3ce9a63ecb1adf18 config contains only 127.0.0.1:51439. `before-real-collector.log` records: pinned binary, server_status 200, flushed_before_termination true, ledger_unchanged_after_termination true, canary_absent true, owner_listener_unchanged true, process_ended true. `redacted.jsonl` has one span with 17 input and 9 output tokens, which matches the usage block. It contains only allowlisted attributes and no content. The collector.log shows only batch-processor deprecation warnings.

## Blocking findings
None.

## Optional caveats
- Port ownership and listener checks are left to the trusted coordinator (documented). The code only validates the range.
- The probe exercised OTLP traces from a synthetic emitter, not the Codex exporter against a live process. Live S0-07 and S0-08 stay separate, as stated.
- The scope propagates to copied contexts and asyncio tasks, so teardown must wait for them. The docs say this.
- The previous-suite logs were not re-run, only read.
