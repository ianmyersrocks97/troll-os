# Letters as material

Reconstructed for the approved 16 December run from [Unified Experience, phase 7](HexGenieOS_Unified_Experience.md#phase-7-letters-as-material), the [availability audit](HexGenieOS_Availability_Audit.md) and [cadence](HexGenieOS_Interface_Cadence.md). This is a replacement specification. The original is still missing.

## What the user sees

A public label can fold onto an inventory tile or cross from one character to another. At the end the destination owns the result. If the user skips, interrupts, changes roles or turns off motion, the same caption and result appear immediately. A copy of a letter is decoration only. Closing the effect must never delete text or repeat a task.

## Engineering contract

| Order | Dependency | Implementation and acceptance |
|---|---|---|
| 23 | 02 | Sample linear luminance in six regions, two across and three down. Measure atlas ink in the same order. Compare a bounded list against a CPU reference using the same distance and stable glyph ID tie break. Check empty, solid, horizontal, vertical and diagonal patterns. Preserve the existing ramp and edge picker on low power. |
| 24 | 23 | Resolve hgText from a local allowlist. Butler uses its name, Genie uses explicitly approved public words, Pantheon uses the active character name. Read mode preserves word orientation. Use only letters of the approved word for its edge. Unknown keys fall back to ordinary shading. |
| 25 | 05 | Pair display copies by stable spatial order with the original index as a tie break. Bound the pool, fade unmatched copies and drop excess decoration. Repeated letters must stay distinct. Reuse slots only after release. Verify identical assignments on replay, empty input, overflow, resize and cancellation. |
| 26 | 25 | Draw instanced copies with fractional cell coordinates, clipped to the presentation layer. Landing, cancellation and renderer disposal release all instances. No focus targets or accessible duplicates. |
| 27 | 14 and 26 | Implement tile to inventory, handoff, sentence to figure and return. Only a public display string may supply the decorative sentence. Use the recipe revision to discard stale callbacks. The semantic state commits once independently of animation. Reduced motion skips allocation. |
| 28 | 23 | Interpolate coverage and weight with hysteresis. Use a replay seed and frame time. Suppress ambient letters behind controls, during reading, with effects off or under load. Verify equal frames on replay and immediate suppression on focus. |

## Privacy and regression checks

Do not sample notes, filenames, prompt text, terminal output, live speech, selection, clipboard or hidden metadata. Keep the original transcript selectable and the accessibility tree and keyboard focus stable. Decorative effects never write to a log or persistent store. Test focus, selection, screen reader text, caption order and identical final state with motion on and off.

A CPU exercise can check the assignment algorithm before GPU admission. It cannot close a rendered order. WO-05a retains the current single atlas, printable IDs 15 through 109. Atlas expansion and 16-bit IDs remain separate work.
