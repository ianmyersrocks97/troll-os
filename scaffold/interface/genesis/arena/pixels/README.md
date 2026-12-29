# 3D Pixel Art

This Three.js r187 WebGL2 pass renders the existing scene at 2× or 4×
linear supersampling. A 480×270 or 640×360 reference grid gives integral squares
at its native 16:9 output multiples. Other viewport sizes choose the closest
integer scale and adapt the logical extent to the viewport.

`prepare(camera, scene, displayWidth, displayHeight)` returns a frame and the
supersampled dimensions. Call `createStructure.capture` at that size before
calling `frame.restore()` in a `finally` block. `resolve` reads the floating-point
color, signed view normals, linear depth and feature priorities from the resulting
MRT. It uses RT0 for linear source color by default. To resolve composited color,
pass its texture as `source` and set `encoded:true` if it is display-encoded.
Direct and hybrid rendering share this pixel source. The host composites overlays
and hybrid layers after evaluating the world style.

A snapped projection and directional shadow atlas provide stable steps at the
camera reference plane and light texels. The resolve prioritizes foreground
silhouettes, creases and color/detail deviations, using median luma for ordinary
coverage. It reprojects actual scene color onto the dominant surface plane's
16–32 texels/m grid. Color taps carry a depth-plane, material and normal check
to preserve occlusion. Derivative-width filtering softens sub-texel boundaries
and integrates projected footprints under minification.

`mask` can protect areas with a normalized red channel (1 is native color).
`inFront` can carry a separate, cleared foreground depth image.
`preserveAlpha` retains source alpha when the host stores ink markers there.
An explicit standard surface override uses structure flag 8. Texture-bearing
surfaces without that flag still use the pixel shader. Grass step timing uses
the existing blade deformation at 8 Hz. Other shader foliage can opt in with
`userData.pixelWind` and a `uTime` uniform. Water gets world-grid foam and
horizontal waves with a short screen trace. The original reflection remains
visible when the traced geometry is outside the screen.

The eight-neighbor silhouette darkens the closest foreground color behind each
occlusion edge. The four axial normal taps brighten convex creases where the
depth stays continuous. The defaults are `lineDarken: .55`, `angleZScale: .8`
and `creaseBrighten: 1.25`. Three cel bands and world-space scrolling cloud
shadows are enabled by default. Change `celBands` to 4 or adjust
`cloudShadowStrength` and `cloudShadowSpeed`. Use `orthoSnap` to enable or disable
orthographic grid snap. Set `pixelPanOffset: true` to compensate its residual
in the blit, or pass an explicit offset in physical framebuffer pixels.

Use `pixelDebug` 1–7 for depth, normals, feature priority, coverage, water,
silhouette and crease accents, and cloud shadow. The optional Bayer dither is
anchored to world texels. Use
`pixelPalette` 32, 64, or an array of 32 or 64 RGB hex colors for palette
mapping. The lean option shortens water's screen trace and defaults to 2×.

Run `node --test client/test/pixel-engine.test.mjs`. The pinned browser test
`node client/test/pixel-engine.gpu.mjs` uses `CITY_ROOT` and an offline
Chrome page with no server.
