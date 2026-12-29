# Single dummy

Call `TrollOS.Gore.GoreDummy.Spawn(origin)` in a URP test scene. The returned
handle has the root, a breakable arm, the decal and limb pools, and the HIVE
bridge. One click can call `arm.Sever(point, normal, 12.5f)`. Use the cut
point on the included arm. Moving the scene root moves the demo; a shared
origin on the bridge supplies its coordinate transform for HIVE.

Enable Depth Texture on the active URP quality asset and use room meshes
with colliders on the decal pool's `roomLayers`. Removing the returned root
releases the demonstration objects and generated textures.
