# OpenFX local sprite hosting

OpenFX sprite sheets for HexGenie are baked **locally** by `pipeline/openfx/export_sprites.py` with Pillow. The runtime loads static PNG + JSON atlases from `assets/sprites/`. There is no SaaS sprite host, CDN bake step, or live GPU service.

## License boundary

OpenFX is MIT/ISC. This factory writes original pixel-art icons and hit-spark frames plus OpenFX-compatible atlas JSON (`meta` + `frames` with `frame`/`pivot`). It does not clone or download OpenFX repositories.

## Outputs

- `assets/sprites/ability_icons.png` (256x64) + `ability_icons.json`
- `assets/sprites/hit_sparks.png` (256x64) + `hit_sparks.json`

Atlas keys match `assets/manifests/abilities.json` and `docs/ABILITY_SCHEMA.md`.
