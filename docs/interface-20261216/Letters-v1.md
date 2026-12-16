# Missing Letters v1

The original design remains unavailable. The [reconstruction](Letters-reconstructed.md)
links the phase 7 design, availability audit and interface cadence. The baseline
at 54b9cf1 supplies the CPU pairing algorithm and its Apollo test cases.

## Assumptions and scope

- Letters means decorative copies of public labels. The only eligible words
  are the existing Butler name, approved Genie labels and Pantheon role names.
  Never derive glyphs from documents, transcripts or arbitrary text.
- The default is off. Only an explicit `new LetterPool(32, {lettersV1:true})`
  plus an affirmative motion preference can create copies. Both paths commit
  the destination label immediately. Disposing the pool drops decoration.
- Match case-sensitive glyphs in row, column and original-index order. The
  repeated letters in Apollo own distinct slots. Moving from Apollo to Athena
  matches the initial A and fades unmatched letters within the slot budget.
  Start with 32 slots, support 0 through 256 and drop overflow fades first.
- A stale revision cannot replace a newer caption. Missing coordinates skip a
  glyph. A bad label disables decoration and yields a null caption. An invalid
  budget throws. Cancellation cannot undo a caption or dispatch work.
- This version only enables CPU assignment. The remaining rendered orders,
  atlas, timing and accessibility acceptance stay open per the reconstruction.

From scaffold/interface run `node --permission --allow-fs-read=. test-letters.mts`
and `node --permission --allow-fs-read=. test-letters-switch.mts`.
