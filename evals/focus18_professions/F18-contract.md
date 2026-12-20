# Focus 18 · Profession studios

Two first-party routes use the existing user token and origin checks. No third-party model, no storage of inputs, no changes outside this request. M3 role installation remains opt-in through the existing roles load-pack route. These 16 local coaches give draft artifacts only. Sending, paying, restoring, publishing, prescribing, legal judgments, printer control, shell execution and live edits are unavailable.

GET /api/f18/professions returns ok true, pack "professions", modes ["do","show","teach"], studios in the order below. Each descriptor includes id, name, goal, privacy, fields (array of name, label, example and optional choices). All field values and examples are strings. POST /api/f18/professions/run accepts exactly studio (id), mode and inputs (object of exactly the named string fields). Extra fields, unknown studio or mode, malformed JSON or invalid format cause 400. An unsupported input to legal, health or bookkeeping returns 400 with detail "out_of_lane". No automatic role installation or file access. Body cap 64 KiB. A stopped session returns 423 on POST, a guest or worker 403. Session/profile switches invalidate in-flight work.

Successful runs return 200 JSON with ok true, studio, mode, privacy, tier 1, local_only true, paid_usd 0, effects [], summary (string), checks (nonempty list of strings), artifact (object), steps (list of at least two explanations for show and teach, empty for do), and lesson (question and answer strings for teach, null otherwise). Mode changes presentation. Artifact values stay the same. Sample inputs from GET should work without modification. No generated code is run.

| id | privacy | inputs | required artifact keys |
|---|---|---|---|
| brand | P1 | name, color (hex with #) | svg, foreground, contrast |
| video | P1 | source (64 lowercase hex), cuts (in and out in ms per line, comma-separated) | source_sha256, cuts, duration_ms |
| audio | P1 | source (same), measured (LUFS), peak (dBTP) | source_sha256, gain_db, target_lufs |
| game | P1 | seed (int), difficulty (easy, normal or hard) | project, playtest |
| tutor | P1 | seed (int) | problem, answer, verified |
| research | P0 | source (text), quote (literal) | quote, sha256, offset, length |
| executive | P0 | start (HH:MM), agenda (label,minutes per line) | schedule, finish |
| bookkeeping | P0 | opening, entries (signed decimal amount per line), closing | expected_cents, difference_cents, balanced |
| data | P0 | values (one decimal per line) | count, minimum, maximum, mean |
| marketing | P1 | product, audience, benefit, action | draft, word_count |
| project | P1 | tasks (name,days[,prerequisite...] per line) | order, days, critical_path |
| software | P1 | source, find, replacement (literal, one exact match) | patch, before_sha256, after_sha256 |
| it | P0 | log (one ISO UTC date-time,space,selected event per line) | timeline, backup_verified |
| cad | P1 | width, depth, height (mm), tolerance (mm) | volume_mm3, watertight, vertices, faces |
| legal | P0 | topic (notice, renewal, payment), original, revised (YYYY-MM-DD) | change_days, questions |
| health | P0 | topic (symptoms, medication, follow-up), first, visit (YYYY-MM-DD) | timeline, questions |

Research uses zero-based UTF-8 byte offset and byte length for a quote with a single match. Dates are valid canonical calendar dates. Finance uses exact cents, difference means closing minus computed balance. Legal and health enforce closed vocabularies in both directions. Questions prepare a human conversation only. An independent evaluator should replay real routes via the existing coordinator test harness and include separate malformed, mutation, negative and false-success controls. Scoring and holdouts belong to independent verification. Human episodes and physical trials stay separate.
