# Local input clarification

The builder asked for the two actual import locations. The coordinator confirmed the continuation adapter lives under scaffold/runner and the telemetry adapter under tools. The approved import and hash checks cover scaffold/runner/continuation.py, scaffold/durable/local_query.py, tools/telemetry.py and tools/ledger_rollup.py through the existing HI-01 and HI-02-BASE tests. No live query or additional owner access was authorized.

The independent pre-publication check first looked for c5.json. Invocation five was interrupted. The fifth successful checkpoint is c6.json. The first log is preserved. The corrected test verifies the invocation count, checkpoint roster and previous four hashes before checking receipt replay.
