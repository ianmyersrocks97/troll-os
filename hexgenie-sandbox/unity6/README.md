# Troll OS Visual Suite for Unity 6

This local UPM package mirrors the Troll OS sandbox looks in Unity 6 URP. It uses RenderGraph on a forward base camera with MSAA disabled and three simultaneous color attachments. The game scene keeps its usual camera and transport.

1. In Unity Package Manager, add this folder’s `package.json` as a local package.
2. Add **Troll OS Visual Suite** to the camera’s Universal Renderer asset. Enable RenderGraph and use single-sample rendering.
3. Add **Troll Effects** to the game camera. In the editor, choose **Assets → Troll OS → Import Shared Glyph Catalog**, select `scaffold/interface/genesis/arena/ascii`, and save the generated asset in the Unity project. Assign it to the component’s **Catalog** field. The importer uses the same two JSON files as the web sandbox. Reimport to a new asset when source data changes.
4. Use **Troll OS/Sandbox Lit MRT** on an opaque mesh you want the sandbox effects to own. Set its catalog row from 0 through 299. Choose **Protected** for a surface that uses this shader’s lighting and keeps its texture in every mode. Existing scene materials continue to render through their usual URP paths.
5. Open **Effects** in Game view or press **F7**. The mode button applies immediately. Per-material glyph and Hybrid settings apply to the current camera session. Use the material name or the displayed one-based ID to select a row.

## Buffers and resolve

One lit draw writes linear lit color and coverage to RT0, signed view normals and the exact semantic row to RT1, and linear eye depth, the style mask and authored-UV flag, and surface UV to RT2. The draw uses URP’s active depth attachment, so ordinary opaque occluders win at their actual depth and later transparent objects can use the written depth. The fullscreen resolve reads the existing camera color where no sandbox surface was drawn.

**ASCII Multi-Scale** combines the six Symbols families, the 300 material alphabets, and the graded engraving weights from the same 8×12 bitmap used on the web. The material motif guides character shape, and a four-sample reading of each surface cell guides ink weight. RGB-median MSDF coverage reads the shared atlas. World-space octaves subdivide nearby and grazing surfaces and crossfade from 0.12 to 0.53 of each octave. A 3×3 normal and depth Sobel gradient selects directional edge glyphs. At depth or material seams, the shader estimates the glyph footprint on the center surface’s tangent plane. Authored UVs use one-sided differences from the same surface where available. Fabric and character surfaces add an offset weave. Luminance below 0.08 uses the ink floor.

The package’s small generated engraving lookup contains the shape candidates and material tone ladders, derived directly from the web’s `buildTypeCases` and `tonedPatterns` functions. If the shared bitmap or material alphabets change, regenerate it and reimport the catalog into your Unity project.

```powershell
node hexgenie-sandbox/unity6/Editor/Generated/generate-type-cases.mjs
```

**3D Pixel Art** chooses valid opaque samples before filtering them into virtual pixels. Eight neighboring samples estimate angle-scaled depth silhouettes and directional normal creases. Resolution, supersampling, world texel density, feature strength, cel bands, palette size and dither are live. Pixel grid width follows the camera aspect ratio. A 16:9 view has 480×270 or 640×360 virtual pixels. The three-step cloud shadow toggle applies during lighting, and orthographic snap shifts the virtual grid without moving the camera.

**Ripped Paper** uses its own pulp, torn-edge and pigment resolve. **Hybrid Mask** resolves exactly one layer for each eligible material. Automatic Hybrid sends foliage, water and farmland to Pixel Art, masonry to Ripped Paper, and other eligible surfaces to ASCII. The per-material override takes priority over the shader’s explicit surface setting, and protected materials keep their lit color. **Standard** uses the lit surface colors.

## Local smoke test

Create a temporary project named `TrollOS-Unity6-*` in the system temp folder. Add URP and this package to that project’s manifest. Use a Unity 6 editor with a real graphics device. The smoke method verifies the temp path before it creates assets. It renders all five modes, checks the same camera pose and protected pixels across them, checks Auto Hybrid against each individual effect, and writes PNGs under the temporary project’s `proof` directory.

```powershell
$env:TROLL_OS_UNITY_SMOKE = '1'
$env:TROLL_OS_GLYPH_SOURCE = 'D:/path/to/hexgenie/scaffold/interface/genesis/arena/ascii'
& 'C:/path/to/Unity.exe' -batchmode -force-d3d11 -quit -projectPath 'C:/path/to/temp/TrollOS-Unity6-smoke' -executeMethod TrollOS.VisualSuite.Editor.TrollSmoke.Run -logFile 'C:/path/to/temp/TrollOS-Unity6-smoke/smoke.log'
```
