# WO-05a software check

Claude Sonnet 5.5 independently accepted the static changes and rechecked all nine source pins. The builder and coordinator separately executed the software test. The renderer reported ANGLE SwiftShader, 192 columns by 68 rows, 259 overlay cells, and two texture updates each covering row 5 only. Checks included printable IDs 15 to 109, space background, clear against a reset scene, moving scene, glow, resize, toggle and no external requests.

The test resets temporal history for its clear comparison. It does not measure stability under nonzero hysteresis, hardware performance, phone behavior or long-running GPU memory. The card is a synthetic fixture.
