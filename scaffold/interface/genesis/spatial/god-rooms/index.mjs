// Per-god 3D Home Room registry (owned by the parallel 3D God Rooms agent).
//
// To register a custom 3D room for a god, import its builder here and add its id:
//   export const GOD_ROOMS = Object.freeze({
//     poseidon: createPoseidonRoom,
//     zeus: createZeusRoom,
//     ...
//   })
//
// Each builder signature: createGodRoom(THREE, { god, lean, light }) -> Room Contract v1:
// {
//   version: 1,
//   root,                        // THREE.Group; root.userData.relic: string | null
//   pedestal: [3.11, 1.36, 0.43],// keep 1.15w x 1.75h x 1.0d clear above pedestal
//   anchors: { tree, book, prop }, // THREE.Vector3 instances
//   zones:   { book, prop, tree }, // THREE.Box3 instances used by pick()
//   lights:  { key, fill, rim },   // 1 HemisphereLight + 3 DirectionalLight + 3 PointLight total in root
//   dispose(),                     // idempotent cleanup of geometries & materials
// }
//
// Constraints:
// - Keep walk lanes IN/BESIDE/OUT, HOME (-2.32, 1.07), hand/split spots (x ~ -1.95) clear by >= 0.8.
// - Keep camera shell (radius 11.35 + 1.9 on entry, +/-0.33 rad) unobstructed.
// - Stay <= 80,000 triangles (lean <= 78% of full). Procedural geometry only unless desk-art.test.mjs is updated.
// - Static room geometry only (no onTick); dynamic lightning/motes/flash effects are owned by fx-choreo.mjs.
//
// Note for World Tree realms: client/src/world/realms/ uses its own separate contract
// (god at origin, job slabs at radius 5, columns at radius 8.3, camera orbit 9.5..17).

export const GOD_ROOMS = Object.freeze({})
