# W22 | MOM TV channel maintenance

**EXTEND** W15's Textual Pilot and W11's `site.audit/styles` and `site.preview/package` workflow. The local site reference is `ship-haunt-v7`. The evidence binds exact bytes to the W21 and W22 observations. No site Git operation, browser visit, source execution, edit or release was required.

## What the operator learns

Both channels are active in the pinned local manifest. Start at the game's landing page and follow its play link. The TV selector is a separate manifest route. Neither route was visited.

| Channel | Landing to play | Direct CSS on play | Unique local JS and CSS | Bytes |
| --- | --- | ---: | ---: | ---: |
| Corgi / The School Hunt | `/games/corgi/` to `/play/corgi/` | 3 | 19 | 183125 |
| DJ Scratch / The Music Desk | `/games/djscratch/` to `/play/djscratch/` | 4 | 20 | 203943 |

The two play pages share 13 scripts. Review shared styles on both channels when updating either one. DJ Scratch adds `/tv/dj-booth.css`. Both play pages reference two scripts before declaring the `../../tv/` base. Ignoring the base misplaces 19 occurrences. Both have two TV links. Each landing page has 10 scripts, three local stylesheets and seven navigation links. Three fragment links and one external stylesheet on each landing page were excluded. No link was followed.

## Repeat on the assigned Windows integration branch

Run at the worktree root with Windows Python 3.11 and the existing W15 environment. Only headless keyboard testing is supported.

```powershell
python -IB scaffold/workspace/test_channel_report.py test
python -IB scaffold/workspace/test_channel_report.py contract
python -IB scaffold/workspace/test_channel_report.py security
```

1. **Make** offers 1 for Corgi and 2 for DJ Scratch. Tab and Enter also work. **P** shows the plan. **R** shows the local observations and limits.
2. **D** binds the choice. **A** audits the newly written report links and local report CSS. **H** holds at a step boundary. **U** releases the named hold. **C** cancels unfinished work.
3. **Z** creates `preview.zip`. **O** reads back the index, landing and play inventories, asset checksums, audit hashes, result and permission receipts. Page Down reaches the verdict. **T** shows HIVE usage. **S**, **G** and **B** change the view without granting authority. **Q** closes the view.
4. The trusted parent independently reopens each ZIP before disposing of the private profile. The five members are an original static index, a local report stylesheet and three channel-specific text files. No customer files, ZIPs, transcripts or Store databases survive cleanup.

## Evidence boundary

The parent checks W15 source and environment pins, W21 page and active-route records, the W22 projection, and the 16 overlapping W21 asset records. The public input set is fixed to the manifest, four HTML files and 20 opaque JS/CSS files. Reads check ordinary components, bounded sizes, file identity and hashes. The parser extracts five channel fields and ordered local HTML references. It preserves duplicates and query presence while discarding parameter values. The separate pinned projection checks paths and a reviewed sequence checks ordering and query flags. No page chooses a file to open.

The child receives sanitized observations. Only report files reach the site tools. The W15 readiness boundary, scoped W04 grants, DecisionGateway, HIVE tool projection, Pantheon binding, policy and verifier receipts, Store events, journals and accepted attempt evidence are checked. A host witness covers the closed tree between interpreters. HIVE owns all task and result state. The independent parent reads the audit files and checks ZIP order, sizes, contents, local paths, counts, queries, hashes and the actual report text.

The R1 fixture allows one attempt per stage, 20 active seconds and a 20 MiB estimate. Each child gets an isolated test home, a 55-second exercise limit and a 70-second parent deadline with kill and reap on interruption. The Windows asyncio self-pipe precedes the W15 Python audit hook. Later sockets, processes and out-of-profile writes are denied. These checks assume exclusive trusted local execution. They cannot contain malicious native code, a hostile concurrent writer or forced parent death. Hardware limits and grants are synthetic. No ordinary terminal or human trial was exercised.

## Builder results

The three groups ran concurrently in separate disposable directories. Logs reside under `ledger/overseer/packets/W22-CHANNELS/a1`. Wall time includes preflight, readback and teardown. Closed bytes cover a whole scratch profile at a checkpoint.

| Log | Exit | Children | Wall seconds | Largest closed bytes |
| --- | ---: | ---: | ---: | ---: |
| builder-test.log | 0 | 4 | 79.281 | 187469 |
| builder-contract.log | 0 | 3 | 69.125 | 257648 |
| builder-security.log | 0 | 3 | 53.328 | 173228 |

| Route | Channel | Job | Active seconds | ZIP bytes | ZIP SHA-256 |
| --- | --- | --- | ---: | ---: | --- |
| resume | corgi | wo-2e5f98d03f3c0983 | 0.641 | 3097 | 164a5d0b5e64732afca36c7582282b6ea649e046d080800bc91f71118dd6d8b6 |
| dj | djscratch | wo-1356a1b77ca7ff15 | 0.517 | 3216 | 271d7d36d59109c8a99665fd587fc3023808fa00bd4fff8c24dde8da69fbfc9d |
| transfer | corgi | wo-007509bfd37901ab | 0.687 | 3097 | 6c86ccaa9137eec6b4dc864c5bfba51ee6540615a11add1e9f94afad965d958b |
| transfer | djscratch | wo-66c0967866451148 | 0.469 | 3216 | 9aae341fc90d21da4cf0c1a69ec2d8aa4e24a46910ed6883120371310eed1942 |

- Pilot checked 62 frames through both channel journeys, including focus traversal, the narrow view and scrolling to the verdict. Repeated Do and Pack produced no duplicate work. Corgi held after one attempt, resumed in another interpreter and reopened completed in a third. The final tree and ticket matched on reopen.
- The direct Pantheon fallback replayed its completed Corgi result with zero added steps or receipts. The independent transfer used `compile_recipe` then `submit_recipe` on DJ Scratch in the same Store. Six typed stages completed. The two jobs produced four unique operations, four usage rows and two terminal rows. The transfer carries a work-order recipe binding. The keyboard jobs each have a Pantheon binding, two Make receipts, one verifier verdict and one stored result. ZIP times vary across sessions.
- The unchanged W15 Glass journey completed. DJ Scratch cancellation after the audit held at one attempt. Revocation, out-of-scope authority, STOP, stale controls, a same-length swap between real script paths, channel, base, dependency, query and policy drift all withheld acceptance. Denying the verifier configuration produced executor state VERIFIED with a verification error, no trusted result and no archive access.
- Each completed job used two attempts with zero measured model calls and zero input, cached and output tokens. Builder subscription tokens, per-call cost and peak RAM and VRAM are unknown. No paid API was used.

**NOT_RUN** covers browser behavior, dynamic fetches, game correctness, media, a human trial, hardware, pairing, Android, signing, deployment and release. The website's Corgi identifier refers to The School Hunt. It does not establish the source of the distinct Endless Corgi Android project. Cross-family review remains separate.
