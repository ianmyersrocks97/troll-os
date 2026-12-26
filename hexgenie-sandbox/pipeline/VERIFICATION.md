# Ability Factory verification, 2026-12-26

Worktree `D:/hive-work/hx-ability-factory-1225`, branch `hx/ability-factory-1225`, base `0fdd5dba`. Disposition **EXTEND**. The branch already contained the generators, prompts, four recipes, boundary notes and all baked files. The only new file in this continuation is `pipeline/VERIFICATION.md`. No commit or deployment.

## File inventory

All paths are relative to `hexgenie-sandbox`. These code and test files changed.

```text
pipeline/effekseer/build_vfx.py
pipeline/kimodo/batch_generate.py
pipeline/kimodo/gltf_bake.py
pipeline/path_safety.py
pipeline/tests/test_pipeline.py
pipeline/validate_manifest.py
pipeline/vram_guard.py
```

The rerun generated these files. The four GLBs and catalog changed from the base.

```text
assets/animations/street_shockwave_slam.glb
assets/animations/elemental_fireball.glb
assets/animations/cosmic_flight_dash.glb
assets/animations/titan_beam_charge.glb
assets/sprites/ability_icons.png
assets/sprites/ability_icons.json
assets/sprites/hit_sparks.png
assets/sprites/hit_sparks.json
assets/vfx/street_shockwave_slam.efkefc.meta.json
assets/vfx/elemental_fireball.efkefc.meta.json
assets/vfx/cosmic_flight_dash.efkefc.meta.json
assets/vfx/kaiju_atomic_beam.efkefc.meta.json
assets/vfx/catalog.json
```

## Final local checks

From `hexgenie-sandbox`, using the existing pinned environments. The Kimodo refusal is intentional. Its exit code must be 4.

```powershell
$py='D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:TEMP=(Resolve-Path pipeline/tests).Path; $env:TMP=$env:TEMP
$files=Get-ChildItem assets/animations,assets/sprites,assets/vfx -File
$before=($files | Get-FileHash -Algorithm SHA256).Hash
& $py pipeline/kimodo/batch_generate.py --backend procedural --bake-procedural
& $py pipeline/openfx/export_sprites.py
& $py pipeline/effekseer/build_vfx.py
& $py pipeline/validate_manifest.py --json
$after=($files | Get-FileHash -Algorithm SHA256).Hash
if (Compare-Object $before $after) {throw 'Asset hashes changed'}
Write-Output "Identical SHA256 for $($files.Count) files"
& $py pipeline/vram_guard.py --check --required-mib 1024 --json
& $py pipeline/kimodo/batch_generate.py --backend kimodo
Write-Output "HOLD exit $LASTEXITCODE"
& $py -m pytest -q -p no:cacheprovider pipeline/tests --tb=short -o tmp_path_retention_policy=none
```

All three generators reported `"ok": true`. The manifest returned `"valid": true` and `"errors": []`. The four effects each reported `"vfx_binary_status": "placeholder_fallback"`. No local pinned Effekseer CLI was available. Compilation was BLOCKED and filmstrip review was NOT_RUN. No binary was fabricated. The validator checks the factory's specific seven-joint GLB profile and shader uniform declarations and usage. It does not compile GLSL.

```text
Identical SHA256 for 13 files
HOLD exit 4
89 passed in 38.51s
```

## Playback check

Using the Three.js dependency pinned by the runtime, load each GLB from disk and sample its animation at 40% duration.

```powershell
@'
import { readFileSync } from "node:fs"
import assert from "node:assert/strict"
import { GLTFLoader } from "file:///D:/hive-work/city-pin-b42edd3/node_modules/three/examples/jsm/loaders/GLTFLoader.js"
import { AnimationMixer, REVISION } from "file:///D:/hive-work/city-pin-b42edd3/node_modules/three/build/three.module.js"
const loader = new GLTFLoader()
console.log('Three.js r' + REVISION)
for (const ability of JSON.parse(readFileSync('assets/manifests/abilities.json')).abilities) {
  const bytes = readFileSync('.' + ability.animation.clip)
  const {scene, animations:[clip]} = await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length), '')
  assert(clip.validate() && Math.abs(clip.duration * 1000 - ability.durationMs) < 0.01)
  const bones = []
  scene.traverse(n => { if(n.isBone) bones.push(n) })
  assert.equal(bones.length, 7)
  const pose = () => bones.map(n => [...n.position.toArray(), ...n.quaternion.toArray()])
  const mixer = new AnimationMixer(scene)
  mixer.clipAction(clip).play()
  mixer.update(0)
  const rest = pose()
  mixer.update(clip.duration * 0.4)
  assert.notDeepEqual(pose(), rest)
  console.log(clip.name, bones.length, 'bones', clip.tracks.length, 'tracks PASS')
}
'@ | node --input-type=module
```

```text
Three.js r187
street_shockwave_slam 7 bones 10 tracks PASS
elemental_fireball 7 bones 8 tracks PASS
cosmic_flight_dash 7 bones 10 tracks PASS
titan_beam_charge 7 bones 8 tracks PASS
```
