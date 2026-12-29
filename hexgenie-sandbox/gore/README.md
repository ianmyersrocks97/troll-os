# Troll OS Gore

An opt-in runtime package for the Troll OS sandbox and a portable Unity 6 URP
adapter. The Web package consumes the host's Three.js r187 namespace, scene,
renderer and camera. It allocates the Rapier world only on activation and
creates fluid targets when needed.

## Offline Web integration

From this directory run `npm ci --ignore-scripts` and `npm run build`. The
build writes `dist/troll-gore.iife.js`, its SHA-256 and byte count in
`dist/troll-gore.integrity.json`, the event schema, and the dependency notices.
The IIFE can be loaded as a same-origin script or placed in the host's lazy
Blob module. It exposes `globalThis.TrollOSGore`. Rapier's WASM bytes are in the
same asset. A CSP can use `script-src 'self' 'wasm-unsafe-eval'` for the file
route. Add the `blob:` source when the host uses the Blob route. No runtime
fetch or separate Three.js bundle is required.

```js
const gore = await globalThis.TrollOSGore.createGoreSystem({
  THREE, renderer, scene, camera, composer,
  transport: link.gore,
  onError: error => console.error(error)
})
const dummy = gore.spawnDummy({position:[0, 0, 0]})
gore.trigger({
  type:'slice', target:dummy.id, position:[0, 1.16, 0],
  normal:[1, 0, 0], force:12.5
})
```

Call `gore.update(dtSeconds)` before drawing. Pass `composer` to install the
blood pass, or call `gore.composite()` after the host draws to overlay blood on
the current screen. To composite an intermediate render, pass a texture as
`source` and its distinct destination as `target`.

- `register({id,mesh,limbs,outerMaterial})` accepts an original static
  watertight mesh and optional articulated limbs, returning a handle and its
  manifold result. A limb record uses `{id,object,bone?,detachedVisual?,
  parent?,anchor?,size?,tearThreshold?,fixed?}`. Coordinates are world
  meters. A character using a continuous skinned mesh should provide a
  separate authored limb mesh and a detached visual per severable limb.
- `setHands([{id,pinching,position}])` accepts the host's MediaPipe-derived
  world positions. The host determines pinch state and projects landmarks
  into its world. Dropping a hand releases its constraint.
- `trigger` supports `slice`, `gib`, `tear`, and `splatter`. Pass an explicit
  target ID where available. `carve({target,position,normal,radius,force})`
  attempts a permanent subtraction on a registered static mesh and emits the
  same local splatter effect on failure. `track(object)` forwards dragged props
  to the floor fluid.
- `spawnDummy({replacePieces:true})` removes the previous dummy's fragments
  while keeping the prepared shapes and floor stains. Other targets keep their
  fragments until expiry. The default leaves all fragments to expire on their own.
- Hosts with a custom render pipeline can pass `prepareFragments(preview)` to
  `spawnDummy` on first activation. It receives a temporary scene of all three
  fracture patterns with the host lights. In Box World the host waits for its
  own offscreen MRT draw before enabling hits. The preview borrows geometry,
  materials and shadow textures. Only the simulation owns the fragments.
  Set `GORE_IDLE=1` for the 260-frame aiming regression in
  `client/test/gore-respawns.e2e.mjs`.
- `clear()` restores caller-owned mesh visibility, transforms and geometry,
  releases spawned gibs and both fluid simulations, and removes its owned
  dummy. `dispose()` also unbinds input transport, removes the composer pass
  and frees Rapier. Disable the host feature by destroying its instance.

The runtime caps each Voronoi result at 30 pieces and active fragments at
120. It rejects open or oversized meshes, limits retained fragment buffers to
64 MiB, budgets up to 128 MiB for its own GPU resources and disposes recycled
geometry and material clones. `floorY`, `floorSize`, `fragmentTTL` and
`quality:'lean'` let the host align and tune the effect.

The build bakes three seeded 12-piece Three Piñata variants from the demo
torso, with the original normals, UV seams and interior material groups and
convex Rapier hulls. The first dummy loads the bank and warms its geometry,
physics and effects. Only the engine-owned dummy with the exact mesh attributes,
baked scale, and requested piece count can use those pieces. Slices, CSG,
modified demos and caller-owned meshes use the live path. `clear()` releases
the cached geometry and held material programs alongside the other effects.

The lens burst uses the fluid solver for its dark impact and thin runoff.
Small asymmetric satellites move ballistically and share the same composite
pass, with wet-edge shading applied to both layers.

## HIVE transport

`shared/gore-trigger.schema.json` defines the six shared fields. Send the raw
payload through the host's opted-in transport. Unwrap a server envelope before
calling `gore.receive(payload)`. Incoming messages from `haunt_ar` trigger
effects locally without being sent back. The Web integration can instead pass a
`transport` with `send(json)` and `subscribe(handler)` returning unsubscribe.
Map wire coordinates using `mapIncoming(event)` when the local and AR worlds
have different origins. Box World anchors the wire origin at the dummy’s feet and reflects the Z axis to match Unity. Local clients subscribe only when a practice session starts. The signed loopback relay limits each sender to eight events per second.

## Unity 6 adapter

Add `file:<absolute path to gore/unity>` in Unity's Package Manager. Choose the
active URP quality asset, enable **Depth Texture** and copy depth after
opaques or use a depth prepass. Give tracked room meshes colliders. Add
`ARPooledLimbEffects`, `ARBloodDecalPool`, and
`HiveGoreBridge` to an effects object. Bind the approved transport by
implementing `IHiveGoreTransport` or passing already-received messages to
`Consume`. Set the same shared origin used by the Web mapping. For the existing
authenticated local HIVE socket, `Bind(channel, true)` subscribes as `haunt_ar`
and unsubscribes when disabled. Call `RefreshRelaySubscription()` after a
socket reconnects. The socket owner supplies authentication and origin headers.

Put `ARLimbDismemberer` on each breakable rigid body. Assign its connected
body, limb renderer, break anchor and pool. On a joint break or explicit sever,
the component takes one skinned snapshot, slices it with EzySlice and places
the resulting meshes in recycled Rigidbody slots. Particles and projected
decal cubes are capped pools. The packaged `GoreDummy.Spawn(origin)` single
dummy sample uses generated meshes and works without AR hardware.

## Verification

- `npm test` runs schema, local transport, topology and Rapier tests.
- `npm run test:gpu` runs an offline, strict-CSP `file://` Chromium fixture with
  the RTX renderer. It compares ten live Voronoi gibs with ten prepared demo
  gibs, records time through each impact draw and GPU completion, and checks
  cleanup, CSG, slicing, dragging, floor fluid and the first incoming AR
  splatter after ten simulated idle seconds. Set
  `GORE_FAST_FIRST=1` to run the prepared demo first in a fresh browser.
  Screenshots and the timing receipt are written beneath `artifacts/browser`.
- In PowerShell, run `./scripts/unity-smoke.ps1`. It validates Unity 6000.6.8f1
  and URP 17.6 in an isolated project using a headless D3D11 GPU. The fixture
  exercises projected decals on uneven colliders, the 50-decal ring, the
  skinned EzySlice snapshot, pooled spray, and the bridge. The emitted AR JSON
  is used on the next browser run.
- Run `node test/relay-live.e2e.mjs` with the isolated Troll OS review daemon
  already serving `127.0.0.1:18876` and its session descriptor under
  `artifacts/multiscale-tests/relay-preview` at the worktree root. This opens
  Box World in Chrome and starts Unity Editor 6000.6.8f1 in a temporary
  project. While the Editor is connected, Chrome enrolls its practice dummy
  and lets it idle for ten seconds. The Editor fixture reads the local
  descriptor into memory and uses a real `ClientWebSocket` with the relay's
  origin and auth headers. It verifies the subscription acknowledgment, sends
  a `HiveGoreBridge` splatter, and checks that the return splatter from Box World
  reaches `HiveGoreBridge.Consume`. Chrome captures two frames, checks the red
  pixel increase through WebGL, and verifies that the incoming splatter emits
  no return event. The proof, screenshots, and Editor acknowledgment are kept
  under `artifacts/relay-live`. Set `GORE_RELAY_UNITY_PROJECT` to reuse a warm
  `TrollOS-Gore-<32 hex digits>` scratch project from `unity-smoke.ps1`, or
  `GORE_RELAY_UNITY_EDITOR` to point to a different installation of that Editor
  version. The runner copies its fixture into the scratch project's Editor folder.

## Sources

- Rapier supplies the fixed-step dynamics, spherical joints and kinematic
  grips. The rig follows the bone/world synchronization pattern of the
  referenced Rapier demo. [Rapier](https://rapier.rs/docs/user_guides/javascript/joints/),
  [Rapier ragdoll pattern](https://github.com/mattvb91/rapierjs-ragdoll/tree/9e1523281aa7e9ace52739222f756f7970ee71e1).
- Three Piñata supplies plane slicing and 3D Voronoi fracture, and Three BVH
  CSG supplies static subtraction. [Three Piñata](https://github.com/dgreenheck/three-pinata),
  [Three BVH CSG](https://github.com/gkjohnson/three-bvh-csg).
- Three Fluid FX supplies the screen solver. The adapted floor solver carries
  the original notices, uses smaller depth-free targets, and has explicit
  disposal and tracked red-channel fixes. [Three Fluid FX](https://github.com/artcodev/three-fluid-fx),
  [Floor fluid](https://github.com/bandinopla/threejs-fluid-simulation/tree/14ff3b0e55954685dc14648d5625715fa8e8c14a).
- The Unity adapter includes MIT-licensed mesh slicing and the screen-space
  projection shader. Upstream hashes are recorded in
  `third-party-sources.json`. [EzySlice](https://github.com/DavidArayan/ezy-slice/tree/073efdcaf595a25f1086bdc5b7a23335a80a6755),
  [URP Screen Space Decal](https://github.com/ColinLeung-NiloCat/UnityURPUnlitScreenSpaceDecalShader/tree/11b2e58c09bd869fd7dd4c7c098eea2256ae9c3e),
  [Unity 6 depth reconstruction](https://docs.unity3d.com/6000.0/Documentation/Manual/urp/writing-shaders-urp-reconstruct-world-position.html).
