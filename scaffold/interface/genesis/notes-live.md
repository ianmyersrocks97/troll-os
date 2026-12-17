# Pantheon Notes in Work

## Integration

Use `liveNotes({send,insert,signal})` only on the Notes tab of the verified desktop host. It returns a DOM section with ID `workNotesLive`. Include `notes-live.css` after the Work styles. A missing sender or editor callback produces a hidden, empty section. Mounting the view sends nothing.

```js
import {liveNotes} from './notes-live.mjs'

// Within the existing Work renderer, after creating desk.
if(notes&&typeof send==='function'){
  const insert=text=>run('Add checked sample to draft',before=>({
    next:before+(before?'\n\n':'')+text,
    action:'Added an editable copy of the checked sample'
  }),'explain')
  desk.append(liveNotes({send,insert,signal}))
}
```

The desktop host supplies `send` as a private function argument. The module never discovers a transport or exposes a native object. Keep that function out of ordinary browser, terminal and mobile builds. The host owns trusted-origin, consent, packet, byte-limit, launcher, deadline and current-source checks. The browser context must support Web Crypto SHA-256. A missing digest implementation closes report access.

- `send(request)` returns a promise of one parsed `typed-bridge-v1` response. Both success and refusal are objects. The host must reject duplicate JSON keys before returning the parsed object. A rejected promise produces a generic local message. No raw diagnostic appears in the UI.
- `insert(text)` receives the exact checked LF Markdown, including the original fixture notice, job line and cited passages. Append it as a **single undoable edit** to the current Notes draft. Preserve existing contents, allow the editor to enforce its limit and return `false` or throw on failure. An accepted insertion can return `true` or no value. Work owns the resulting editable copy. The component has no draft reader, persistence or write-back operation.
- `signal(type,text)` is the existing optional Work signal. Types are `think`, `compare`, `explain` and `failure`. Labels describe the current action or an observed result. The section has its own polite status region and requires no animation.

## Interaction and trust boundary

The two comparison buttons submit only `harbor` or `orchard`. Status lists up to eight distinct saved jobs and exposes Open only for completed, checked entries. Restart is a separate disclosure and button. It asks the host to retry unfinished sample work and recheck both samples. A timeout leaves the work state unknown. Check status before another attempt.

Each change offers only its actual before or after sources. The source button sends `cite` with the checked job, change ID and side. Two checkboxes enable Create checklist. Clearing one enables a different selection. The controller sorts IDs. A newly returned checklist must match the originating comparison, sample and exact choices. Opening a saved checklist requires both an accepted comparison in the same inventory and a second successful open of that comparison. Add to draft reopens the report and its parent when present, checking their identities and fingerprints against the versions on screen.

Only one action is active per view. A detached section cannot post a second request, display a late result or insert a stale copy. Requests have a 195-second local wait limit per host call. Timeout never cancels or resubmits a job. A failed verification removes the prior result and its edit controls. The original report appears as inert text in a disclosure. Native buttons, checkboxes and disclosures work by keyboard. Layout follows container width, uses 44-pixel targets and inherits Work's contrast and reading-size palette.

## Checks and evidence

The renderer snapshots a bounded, plain-data reply before awaiting a hash. It checks the fixed safety values, strict keys, action, job format, state, selection, exact source sides, line and byte limits, and the full 8 KiB Markdown grammar. It recomputes the SHA-256 of the raw report with its final LF. The host alone receives the receipt file. The renderer checks the receipt digest format and equality on reopen. The host remains responsible for hashing the actual receipt and original files.

Each allowed source has a separate SHA-256 pin over the UTF-8 encoding of `JSON.stringify([file,sha256,line,offset,length,text])`. The eight pins come from the two approved comparison records in `receipts/g1-notes-view.json` with LF-normalized SHA-256 `a740eae5a24bba9428e26755d5b9aab37fa72a9a4d2409af7020eac45e5b8abb`. No canned passage is used if the worker fails. Changing the sample set requires review of both the source and the renderer pins.

Run `node --test notes-live.test.mjs` from this directory. Sixteen tests cover all eight reports, available and missing sides, incorrect sources and recomputed hashes, parent substitution, altered receipts, oversized fields, late mutation, detached views, busy responses, draft limits and the exact outbound requests. They use synthetic responses and lightweight DOM doubles. A separate in-memory check against the project's Python `test_contract.Projection` and `contract.report` accepted all eight reports and all 24 available citation projections. No worker, desktop profile or native app was started by these tests. The host integration and rendered layout require their own checks.
