# Blender / OpenVibeModel isolation

Optional Blender or `OpenVibeModel` generation is **GPL-isolated**.

- Allowed location: `pipeline/blender_isolated/` only.
- Allowed output: static `.glb` files written into `assets/animations/` after path-safety checks.
- Forbidden: importing Blender Python modules into `runtime/`, linking GPL code into the Three.js client, or writing `.blend` sources into the web asset tree.
- Invocation, if an owner later enables it, is an offline CLI in this directory. The default Ability Factory path does **not** call Blender.

Kimodo remains on HOLD independently of this boundary. Procedural `.glb` baking in `pipeline/kimodo/batch_generate.py` does not use Blender.
