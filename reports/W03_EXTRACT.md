# W03 extraction check

**EXTEND** the durable verification step at its data boundary. The host reuses
the Inspect task's deterministic HIVE-429 scorer for V2 exact span semantics.
This development adapter has no DBOS registration, receipt writer or Store
authority. The existing runtime verifier and Pantheon binding remain owners.

## Host contract

In a trusted Python 3.11 host with isolated imports, call
`verify(job, {"completion": out["completion"]}, expected, binding_key=key)`
from [extract_verifier.py](../scaffold/durable/extract_verifier.py).
Use detached, stable inputs. Only the completion string comes from the worker.
Reject extra keys at the adapter boundary. Keep routing and usage metadata
outside that projection.

* The job has exactly `work_id` (1–128 characters), `route` (`HIVE-429`),
  `version` (string `1`, local contract version) and `document`. Document
  and completion each accept 1–50,000 Unicode characters, matching the
  scorer's completion ceiling. Text must encode as UTF-8 and contain nonspace
  characters.
* The trusted target and candidate JSON each contain exactly `name`, `city`
  and `code`. Use null for missing facts, status `value` with one span or
  `conflict` with two distinct normalized values. Each span has `value`,
  verbatim `quote`, integer `start` and exclusive `end` in Python characters.
  The pinned normalizer checks support. The scorer parses original completion
  text, including duplicate keys, and decides exact agreement.
* The host reads the fixed scorer once per call and compiles those same bytes
  only after CRLF normalization and LF SHA-256 verification against
  `cbd535e44e7f1d07295e6ad7ca6d2986c54b7dbd7fd4d98db586033baded5530`.
  It skips module lookup and bytecode caches for the scorer.
* Supply a secret random 32-byte host key. The host-only verdict binds policy
  `extract-exact-spans-v1`, scorer pin, whole job, expected facts, exact
  completion and decision with HMAC-SHA256. For replay rerun with the same key,
  require a fresh pass and compare both decision and non-null tag with the
  original (use `hmac.compare_digest` for tags). A plain digest cannot
  authenticate evidence. A null binding always fails. Keep the key, verdict,
  expected data and scorer inaccessible to the worker.

## Synthetic evidence

From the checkout root, all four commands exited 0 on Python 3.11.9.

```text
python -IB scaffold/durable/test_extract_verifier.py test
python -IB scaffold/durable/test_extract_verifier.py contract
python -IB scaffold/durable/test_extract_verifier.py security
python -IB scaffold/durable/test_extract_verifier.py demo
```

Three scoring tests trace both calls through the real check. The wrong result
quotes another value verbatim at valid offsets and reaches fact/span mismatch.
Tests also cover normalized values, reversed conflict spans, missing facts,
duplicates and invalid JSON. Four contract tests check limits, version,
schema, Boolean offsets and replay changes. Three security tests cover
injected fields, shadow imports, pin and source changes, unavailable code,
scoring failures and redaction. Faults use in-memory substitutions.

Captured demo output (fresh ephemeral key per invocation)

```json
{"right": {"passed": true, "binding": "1ae2f154e36b2fc54475093bb4b581980299d3e0fb8680b8a620203fc2aadd6f"}, "wrong": {"passed": false, "binding": "34f3920f56fc275f1ff16112eea8c49864a277d7658d447324fb03eee3bd9703"}}
```

Live inference and sealed holdout evaluation remain **NOT_RUN**. The host
interpreter, standard library, adapter and key custody are trusted. Process
and ACL separation, production admission and W03 completion remain open.
