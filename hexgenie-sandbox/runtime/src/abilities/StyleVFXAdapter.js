import * as THREE from 'three'

/**
 * Stage 3 — Style-Bounded Shading Pass & 13-Pantheon (+ Felt) StyleVFXAdapter
 *
 * Maps the 5 core Spell IR primitives (sphere, bolt, beam, block, impact) plus
 * manufactured rigs and procedural elemental flames onto the 13 canonical
 * Pantheon / Trollie Morph style cartridges (plus an explicit `felt` cartridge
 * variant and `standard` lit PBR fallback).
 *
 * Every cartridge consumes the identical shared uniform contract:
 *   - uElementColor    (vec3)
 *   - uSecondaryColor  (vec3)
 *   - uIntensity       (float)
 *   - uLifecyclePhase  (float, 0.0 cast -> 1.0 impact/decay)
 *   - uSteppedTime     (float, quantized per style when allowStyleSteppedFPS is true)
 *   - uImpactPoint     (vec3, localized deformation origin for shields/blocks)
 *
 * And strictly obeys the `aStructMask` (vec4) Style Deformation Budget emitted
 * by Stage 1 & updated by Stage 2.
 */

export const PRIMITIVE_CODES = Object.freeze({
  sphere: 0,
  bolt: 1,
  beam: 2,
  block: 3,
  impact: 4,
  manufactured: 5,
  flame: 6,
})

/**
 * Canonical 13 Pantheon / Trollie Morph Cartridges (1-to-1 with MORPH_ENTITIES
 * in scaffold/interface/genesis/genie/pantheon-styles.mjs) plus optional `felt`
 * textile variant and `standard` clean baseline.
 */
export const STYLE_CARTRIDGES = Object.freeze([
  Object.freeze({
    id: 'standard',
    shaderCode: 0,
    roomCode: 'BASE',
    name: 'Standard PBR',
    pantheonRoom: 0,
    fpsCap: 60,
    defaultDeformationBudget: 0.15,
    accentHex: '#38BDF8',
    aliases: ['default', 'original', 'clean', 'pbr'],
    primitives: Object.freeze({
      sphere: 'Lit PBR energy orb with clean Fresnel halo',
      bolt: 'Tapered energy bolt with specular tip',
      beam: 'Focused energy channel with luminous core',
      block: 'Solid faceted ward barrier with rim glow',
      impact: 'Expanding shockwave ring with radial energy pulse',
    }),
  }),
  Object.freeze({
    id: 'magnetic_ferrofluid',
    shaderCode: 1,
    roomCode: 'CRE',
    name: 'Ferrofluid',
    pantheonRoom: 1,
    fpsCap: 60,
    defaultDeformationBudget: 0.28,
    accentHex: '#252738',
    aliases: ['ferrofluid', 'cel_ink_outline', 'anime_cel', 'cre'],
    primitives: Object.freeze({
      sphere: 'Glossy black SDF metaball orb sprouting magnetic spikes toward nearby targets',
      bolt: 'Coalesced liquid-ink dart that disperses into droplets under high acceleration',
      beam: 'Magnetic ferrofluid tendril bridging caster and target with spiky surface ridges',
      block: 'Rippling liquid-metal wall that spikes outward at impact coordinates',
      impact: 'Magnetic ink-blob dispersion wave that briefly re-coalesces before vanishing',
    }),
  }),
  Object.freeze({
    id: 'oscilloscope_mercury',
    shaderCode: 2,
    roomCode: 'AUD',
    name: 'Oscilloscope Mercury',
    pantheonRoom: 2,
    fpsCap: 60,
    defaultDeformationBudget: 0.18,
    accentHex: '#21E6BF',
    aliases: ['mercury', 'oscilloscope', 'crt_phosphor', 'crt', 'aud'],
    primitives: Object.freeze({
      sphere: 'Liquid silver mercury orb wrapped in phosphor-green CRT vector-trace rings',
      bolt: 'High-bloom sine-wave vector bolt with phosphor persistence trail',
      beam: 'Oscillating Lissajous waveform beam modulating amplitude by spell power',
      block: 'Shimmering mercury-grid plane with horizontal scanline interference',
      impact: 'Phosphor-burn bloom ring + collapsing damped sine-wave shockwave',
    }),
  }),
  Object.freeze({
    id: 'encrypted_ascii_swarm',
    shaderCode: 3,
    roomCode: 'SEC',
    name: 'ASCII Cipher',
    pantheonRoom: 3,
    fpsCap: 60,
    defaultDeformationBudget: 0.12,
    accentHex: '#22DD63',
    aliases: ['ascii', 'bayer_halftone', 'bayer_ascii', 'sec'],
    primitives: Object.freeze({
      sphere: 'Rotating spherical cloud of encrypted ASCII glyphs sorted by luminance density',
      bolt: 'High-velocity glyph comet (>>> / ***) leaving decaying character trail',
      beam: 'Scrolling vertical/horizontal matrix stream of dense block characters',
      block: 'Solid terminal-box barrier that scrambles glyphs on damage',
      impact: 'Radial ASCII ripple wave distorting background glyphs outward',
    }),
  }),
  Object.freeze({
    id: 'origami_folder',
    shaderCode: 4,
    roomCode: 'BKP',
    name: 'Origami',
    pantheonRoom: 4,
    fpsCap: 12,
    defaultDeformationBudget: 0.2,
    accentHex: '#F3CE91',
    aliases: ['origami', 'torn_paper', 'paper_cutout', 'paper', 'bkp'],
    primitives: Object.freeze({
      sphere: 'Spinning folded-paper polyhedron with crisp crease normal maps',
      bolt: 'Flapping origami paper crane or dart aiming beak-first along velocity',
      beam: 'Accordion-folded paper ribbon unfurling along raycast length',
      block: 'Interlocking tessellated origami fan wall that folds open',
      impact: 'Paper-crumple shockwave + fluttering confetti/mini-crane burst',
    }),
  }),
  Object.freeze({
    id: 'low_poly_glitch_blob',
    shaderCode: 5,
    roomCode: 'ARC',
    name: 'PS1 Retro',
    pantheonRoom: 5,
    fpsCap: 15,
    defaultDeformationBudget: 0.24,
    accentHex: '#EF73CE',
    aliases: ['ps1', 'psx', 'ps1_psx', 'retro', 'arc'],
    primitives: Object.freeze({
      sphere: 'Low-poly icosphere with aggressive vertex snapping, affine UVs, and Bayer dithering',
      bolt: 'Flat-shaded low-poly wedge with nearest-neighbor billboard trail',
      beam: 'Affine-warped textured quad strip with 5-bit color banding',
      block: 'Faceted gouraud-shaded monolith with depth-silhouette outline',
      impact: 'Expanding flat-shaded ring + crisp retro additive flash',
    }),
  }),
  Object.freeze({
    id: 'snapping_block_swarm',
    shaderCode: 6,
    roomCode: 'OPS',
    name: 'Toy Blocks',
    pantheonRoom: 6,
    fpsCap: 60,
    defaultDeformationBudget: 0.16,
    accentHex: '#EAC280',
    aliases: ['blocks', 'toy_blocks', 'toy_bricks', 'toy_block_voxel', 'lego', 'voxel', 'ops'],
    primitives: Object.freeze({
      sphere: 'Instanced translucent plate-voxelized sphere with chamfered block facets',
      bolt: 'Flying translucent block missile leaving tumbling mini-blocks',
      beam: 'Stacked translucent laser-rod block segments with joint rings',
      block: 'Interlocking chamfered block wall built course-by-course with snap scale-in',
      impact: 'Rigid-body block-shatter explosion + scattered bouncing blocks',
    }),
  }),
  Object.freeze({
    id: 'stepped_clay',
    shaderCode: 7,
    roomCode: 'FAB',
    name: 'Stepped Clay',
    pantheonRoom: 7,
    fpsCap: 12,
    defaultDeformationBudget: 0.22,
    accentHex: '#D98660',
    aliases: ['clay', 'stopmotion', 'stopmotion_miniature', 'fab'],
    primitives: Object.freeze({
      sphere: 'Wobbling metaball updated at stepped 12 FPS clay jitter with fingerprint bump map',
      bolt: 'Pinched clay tear-drop leaving smeared surface decals along flight path',
      beam: 'Extruded rolled-clay cylinder with hand-squeezed thickness variance',
      block: 'Chunky sculpted clay slab with thumb-pressed bevels and crisp crease locks',
      impact: 'Splat decal + radial stepped-FPS clay ripple ring',
    }),
  }),
  Object.freeze({
    id: 'chroma_key_gel',
    shaderCode: 8,
    roomCode: 'VID',
    name: 'Chroma Key Gel',
    pantheonRoom: 8,
    fpsCap: 60,
    defaultDeformationBudget: 0.24,
    accentHex: '#40EFF9',
    aliases: ['gel', 'chroma_key', 'depth_pixelization', 'soft_pixel', 'vid'],
    primitives: Object.freeze({
      sphere: 'Translucent refractive jelly sphere with internal caustics and Fresnel rim',
      bolt: 'Bouncing gelatinous globule with squash-and-stretch velocity deformation',
      beam: 'Viscous translucent gel stream with specular bubble highlights',
      block: 'Wobbly translucent gel cube that ripples like Jell-O on collision',
      impact: 'Splashing gel droplets + chromatic aberration refraction pulse',
    }),
  }),
  Object.freeze({
    id: 'cursor_wireframe',
    shaderCode: 9,
    roomCode: 'DEV',
    name: 'Wireframe CAD',
    pantheonRoom: 9,
    fpsCap: 60,
    defaultDeformationBudget: 0.14,
    accentHex: '#20C4D8',
    aliases: ['wire', 'wireframe', 'ascii_matrix', 'cad', 'dev'],
    primitives: Object.freeze({
      sphere: 'Tangled metallic wire-coil cage enclosing a glowing core node',
      bolt: 'Spun copper/steel corkscrew bolt with arcing sparks',
      beam: 'High-tension braided wire conduit with traveling voltage pulse',
      block: 'Chain-link / geodesic wireframe lattice with nodal flash',
      impact: 'Coiled spring recoil shockwave + snapping wire shards',
    }),
  }),
  Object.freeze({
    id: 'bleeding_ink_wash',
    shaderCode: 10,
    roomCode: 'DOC',
    name: 'Bleeding Ink Wash',
    pantheonRoom: 10,
    fpsCap: 60,
    defaultDeformationBudget: 0.18,
    accentHex: '#687CA3',
    aliases: ['ink', 'watercolor', 'sumi', 'ink_wash', 'doc'],
    primitives: Object.freeze({
      sphere: 'Sumi-e ink sphere with wet-edge paper bleed and soft watercolor granulation',
      bolt: 'Calligraphy brush-stroke flick tapering to a dry-brush tail',
      beam: 'Flowing ink-wash ribbon with turbulent wet-on-wet edge diffusion',
      block: 'Painted rice-paper screen with dark sumi border washes',
      impact: 'Radial ink-blot bloom soaking outward into paper texture',
    }),
  }),
  Object.freeze({
    id: 'graphite_dust',
    shaderCode: 11,
    roomCode: 'FIN',
    name: 'Graphite Dust',
    pantheonRoom: 11,
    fpsCap: 60,
    defaultDeformationBudget: 0.14,
    accentHex: '#C8C6BC',
    aliases: ['graphite', 'charcoal', 'ink_crosshatch', 'crosshatch_ink', 'fin'],
    primitives: Object.freeze({
      sphere: 'Cross-hatched charcoal/graphite sphere shedding dark dust particles',
      bolt: 'Sketched pencil-arrow streak with smudged motion lines',
      beam: 'Layered graphite-hatch beam with jittering hand-drawn contour lines',
      block: 'Heavy cross-hatched sketch wall with smudged eraser highlights',
      impact: 'Exploding graphite-dust puff + radial charcoal smudge ring',
    }),
  }),
  Object.freeze({
    id: 'living_paint_dab',
    shaderCode: 12,
    roomCode: 'LOR',
    name: 'Living Paint Dab',
    pantheonRoom: 12,
    fpsCap: 60,
    defaultDeformationBudget: 0.2,
    accentHex: '#FFCD69',
    aliases: ['paint', 'gouache', 'gouache_oil', 'impasto', 'oil', 'lor'],
    primitives: Object.freeze({
      sphere: 'Sculpted impasto paint sphere with palette-knife bristle ridges',
      bolt: 'Thick oil-paint swipe tapering into wet pigment flecks',
      beam: 'Sweeping palette-knife ribbon with directional impasto ridges',
      block: 'Layered gouache canvas slab with thick bevelled paint edges',
      impact: 'Splashing pigment ring + raised palette-knife dab burst',
    }),
  }),
  Object.freeze({
    id: 'braided_cord',
    shaderCode: 13,
    roomCode: 'FLD',
    name: 'Knit / Braided Cord',
    pantheonRoom: 13,
    fpsCap: 60,
    defaultDeformationBudget: 0.18,
    accentHex: '#F4C38A',
    aliases: ['knit', 'yarn', 'wool', 'multi_gauge_knit', 'fld'],
    primitives: Object.freeze({
      sphere: 'Multi-gauge knitted yarn ball using SDF knit stitches and cable-twist normals',
      bolt: 'Tightly braided yarn lance trailing an unraveling thread',
      beam: 'Tensioned cable-knit rope tube with animated stitch crawl',
      block: 'Thick ribbed-knit blanket barrier that flexes via vertex spring on hit',
      impact: 'Unraveling yarn-loop burst + soft lint cloud',
    }),
  }),
  Object.freeze({
    id: 'felt',
    shaderCode: 14,
    roomCode: 'CRAFT',
    name: 'Needle-Felted Wool',
    pantheonRoom: 14,
    fpsCap: 60,
    defaultDeformationBudget: 0.16,
    accentHex: '#E8A87C',
    aliases: ['felt_wool', 'needle_felt'],
    primitives: Object.freeze({
      sphere: 'Multi-layer fuzzy felt-shell icosphere with rim-lit stray fiber glow',
      bolt: 'Needle-felted dart with trailing wool tufts',
      beam: 'Stitched felt ribbon strip with running-stitch UV scroll',
      block: 'Quilted padded felt slab with whip-stitch edge bevels',
      impact: 'Expanding wool-puff ring + scattered loose fiber sprites',
    }),
  }),
])

export const PANTHEON_13_CARTRIDGES = Object.freeze(
  STYLE_CARTRIDGES.filter(c => c.pantheonRoom >= 1 && c.pantheonRoom <= 13),
)

export const STYLE_VFX_MATRIX = Object.freeze(
  Object.fromEntries(STYLE_CARTRIDGES.map(c => [c.id, c])),
)

const CARTRIDGE_LOOKUP = new Map()
for (const c of STYLE_CARTRIDGES) {
  CARTRIDGE_LOOKUP.set(c.id.toLowerCase(), c)
  for (const alias of c.aliases) {
    CARTRIDGE_LOOKUP.set(alias.toLowerCase(), c)
  }
}

export function resolveStyleCartridge(styleId) {
  if (!styleId) return STYLE_CARTRIDGES[0]
  if (typeof styleId === 'object' && styleId.id) {
    return CARTRIDGE_LOOKUP.get(String(styleId.id).toLowerCase()) || STYLE_CARTRIDGES[0]
  }
  return CARTRIDGE_LOOKUP.get(String(styleId).trim().toLowerCase()) || STYLE_CARTRIDGES[0]
}

export function computeSteppedTime(rawTime, fpsCap, allowStyleSteppedFPS) {
  const t = Number(rawTime) || 0
  if (!allowStyleSteppedFPS || !fpsCap || fpsCap >= 60) {
    return t
  }
  return Math.floor(t * fpsCap) / fpsCap
}

// ============================================================================
// WebGL2 / GLSL ES 1.00 Shared Style-Bounded Shader (supports Mesh & InstancedMesh)
// ============================================================================

export const STYLE_VERTEX_SHADER = /* glsl */ `
attribute vec4 aStructMask;

uniform float uTime;
uniform float uSteppedTime;
uniform float uIntensity;
uniform float uLifecyclePhase;
uniform vec3 uImpactPoint;
uniform float uImpactStrength;
uniform float uStyleId;
uniform float uPrimitiveType;
uniform float uDeformationBudget;
uniform float uAllowSteppedFPS;
uniform float uFlickerEnergy;

varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vWorldNormal;
varying vec2 vUv;
varying vec4 vStructMask;
varying vec3 vInstanceTint;

float hash31(vec3 p) {
  p = fract(p * 0.1031);
  p += dot(p, p.yzx + 33.33);
  return fract((p.x + p.y) * p.z);
}

void main() {
  vUv = uv;
  vStructMask = aStructMask;

  #ifdef USE_INSTANCING_COLOR
    vInstanceTint = instanceColor;
  #else
    vInstanceTint = vec3(1.0);
  #endif

  vec3 pos = position;
  vec3 norm = normalize(normal);

  // Strict Style Deformation Budget: silhouetteLock (aStructMask.r == 1.0) forbids displacement
  float freeMask = clamp(1.0 - aStructMask.r, 0.0, 1.0);
  float deformAllowed = freeMask * clamp(uDeformationBudget, 0.0, 1.0);
  float tEff = mix(uTime, uSteppedTime, step(0.5, uAllowSteppedFPS));
  int sid = int(uStyleId + 0.5);

  if (deformAllowed > 0.0005) {
    if (sid == 1) {
      // Ferrofluid: magnetic spikes sprouting along normal scaled by intensity
      float spikeWave = pow(max(0.0, sin(pos.x * 11.0 + tEff * 5.0) * cos(pos.y * 11.0 - tEff * 4.2) * sin(pos.z * 11.0 + tEff * 3.7)), 3.0);
      pos += norm * spikeWave * 0.28 * uIntensity * deformAllowed;
    } else if (sid == 2) {
      // Oscilloscope Mercury: harmonic Lissajous surface oscillation
      float wave = sin(pos.y * 14.0 - uTime * 9.0) * cos(pos.x * 9.0 + uTime * 6.0);
      pos += norm * wave * 0.09 * uIntensity * deformAllowed;
    } else if (sid == 4) {
      // Origami: crisp triangular crease jitter at stepped cadence
      float fold = (hash31(floor(pos * 4.0) + vec3(floor(tEff * 12.0) * 0.05)) - 0.5) * 2.0;
      pos += norm * fold * 0.10 * deformAllowed;
    } else if (sid == 5) {
      // PS1: vertex snapping damped by silhouetteLock
      float grid = mix(18.0, 48.0, aStructMask.r);
      vec3 snapped = floor(pos * grid + 0.5) / grid;
      pos = mix(pos, snapped, clamp(freeMask * 0.85, 0.0, 1.0));
    } else if (sid == 6) {
      // Toy Blocks: stepped plate snap-assembly during cast intro
      float intro = smoothstep(0.0, 0.18, uLifecyclePhase);
      float pop = (1.0 - intro) * 0.22 * deformAllowed;
      pos += norm * pop;
    } else if (sid == 7) {
      // Stepped Clay: 12 FPS organic clay wobble strictly clamped by (1.0 - creaseLock) * budget
      float w1 = sin(pos.x * 7.5 + tEff * 6.0) * cos(pos.y * 8.2 - tEff * 5.0);
      float w2 = sin(pos.z * 9.1 + tEff * 4.5);
      pos += norm * (w1 * 0.6 + w2 * 0.4) * 0.12 * deformAllowed;
    } else if (sid == 8) {
      // Chroma Key Gel: Jell-O wobble
      float jiggle = sin(uTime * 11.0 + pos.y * 6.0) * 0.11 * deformAllowed;
      pos.x += jiggle;
      pos.z -= jiggle * 0.7;
    } else if (sid == 13 || sid == 14) {
      // Knit / Felt: soft textile breathing
      float breath = sin(pos.y * 8.0 + uTime * 4.0) * 0.04 * deformAllowed;
      pos += norm * breath;
    }
  }

  vec4 localPos4 = vec4(pos, 1.0);
  #ifdef USE_INSTANCING
    localPos4 = instanceMatrix * localPos4;
    norm = normalize(mat3(instanceMatrix) * norm);
  #endif

  vec4 worldPos4 = modelMatrix * localPos4;

  // Localized shield / block impact deformation around uImpactPoint
  if (uImpactStrength > 0.001 && freeMask > 0.02) {
    float distToHit = length(worldPos4.xyz - uImpactPoint);
    float hitMask = exp(-distToHit * distToHit * 1.4) * uImpactStrength * max(0.25, freeMask);
    vec3 worldN = normalize(mat3(modelMatrix) * norm);
    if (sid == 1) {
      // Ferrofluid spikes outward aggressively at impact coordinates
      worldPos4.xyz += worldN * hitMask * 0.34;
    } else if (sid == 8 || sid == 13 || sid == 14) {
      // Gel / Knit / Felt flexes inward with spring wave on hit
      float ripple = sin(distToHit * 16.0 - uTime * 22.0) * 0.14;
      worldPos4.xyz -= worldN * hitMask * (0.16 + ripple);
    } else {
      worldPos4.xyz += worldN * sin(distToHit * 12.0 - uTime * 18.0) * hitMask * 0.08;
    }
  }

  vLocalPos = pos;
  vWorldPos = worldPos4.xyz;
  vWorldNormal = normalize(mat3(modelMatrix) * norm);

  gl_Position = projectionMatrix * viewMatrix * worldPos4;
}
`

export const STYLE_FRAGMENT_SHADER = /* glsl */ `
uniform vec3 uElementColor;
uniform vec3 uSecondaryColor;
uniform float uIntensity;
uniform float uLifecyclePhase;
uniform float uTime;
uniform float uSteppedTime;
uniform vec3 uImpactPoint;
uniform float uImpactStrength;
uniform float uStyleId;
uniform float uPrimitiveType;
uniform float uStitchGauge;
uniform float uAdvectionSpeed;
uniform float uFlickerEnergy;
uniform float uAllowSteppedFPS;
uniform float uOpacity;

varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vWorldNormal;
varying vec2 vUv;
varying vec4 vStructMask;
varying vec3 vInstanceTint;

float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float noise2(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash21(i), hash21(i + vec2(1.0, 0.0)), f.x),
    mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), f.x),
    f.y
  );
}

// Ordered 4x4 Bayer threshold without bitwise ops (WebGL2/GLSL ES 1.00 safe)
float bayer4(vec2 fragCoord) {
  vec2 m = mod(floor(fragCoord), 4.0);
  int idx = int(m.y) * 4 + int(m.x);
  if (idx == 0) return 0.0 / 16.0;
  if (idx == 1) return 8.0 / 16.0;
  if (idx == 2) return 2.0 / 16.0;
  if (idx == 3) return 10.0 / 16.0;
  if (idx == 4) return 12.0 / 16.0;
  if (idx == 5) return 4.0 / 16.0;
  if (idx == 6) return 14.0 / 16.0;
  if (idx == 7) return 6.0 / 16.0;
  if (idx == 8) return 3.0 / 16.0;
  if (idx == 9) return 11.0 / 16.0;
  if (idx == 10) return 1.0 / 16.0;
  if (idx == 11) return 9.0 / 16.0;
  if (idx == 12) return 15.0 / 16.0;
  if (idx == 13) return 7.0 / 16.0;
  if (idx == 14) return 13.0 / 16.0;
  return 5.0 / 16.0;
}

// Blackbody-inspired thermal gradient driven by vHeat (1.0 white-hot core -> 0.0 charred tips)
vec3 thermalPalette(float vHeat, vec3 elemCol, vec3 coreCol) {
  vec3 charred = elemCol * 0.28 + vec3(0.08, 0.02, 0.02);
  vec3 mid = elemCol * 1.15;
  vec3 hot = mix(coreCol, vec3(1.0, 0.99, 0.94), 0.72);
  vec3 lowToMid = mix(charred, mid, smoothstep(0.0, 0.48, vHeat));
  return mix(lowToMid, hot, smoothstep(0.45, 0.95, vHeat));
}

void main() {
  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(cameraPosition - vWorldPos);
  vec3 L = normalize(vec3(0.48, 0.78, 0.42));
  float ndotl = max(dot(N, L), 0.0);
  float rim = pow(1.0 - max(dot(N, V), 0.0), 2.4);
  float lum = 0.28 + 0.72 * ndotl;

  float silLock = vStructMask.r;
  float kinEnergy = vStructMask.g;
  float seamHard = vStructMask.b;
  float elemPhase = vStructMask.a; // vHeat for flame, lifecycle/wear for rigid

  float tEff = mix(uTime, uSteppedTime, step(0.5, uAllowSteppedFPS));
  bool isFlame = uPrimitiveType > 5.5;
  bool isManufactured = (uPrimitiveType > 4.5 && uPrimitiveType < 5.5);

  vec3 baseElem = uElementColor * vInstanceTint;
  vec3 baseCore = uSecondaryColor * vInstanceTint;
  vec3 col = mix(baseElem * lum, baseCore, rim * 0.35 + kinEnergy * 0.2);
  float alpha = uOpacity;

  // Impact ring proximity for localized shader response (ASCII scramble, wire flash, etc.)
  float hitDist = length(vWorldPos - uImpactPoint);
  float hitPulse = exp(-hitDist * hitDist * 1.8) * uImpactStrength;

  int sid = int(uStyleId + 0.5);

  if (isFlame && sid == 0) {
    col = thermalPalette(elemPhase, baseElem, baseCore) * (0.95 + 0.35 * uFlickerEnergy);
    alpha *= smoothstep(0.02, 0.24, elemPhase);
  } else if (sid == 1) {
    // 1. Magnetic Ferrofluid: glossy obsidian liquid-metal + iridescent elemental Fresnel
    vec3 H = normalize(L + V);
    float spec = pow(max(dot(N, H), 0.0), 48.0);
    vec3 obsidian = vec3(0.03, 0.035, 0.06) + baseElem * (0.14 + 0.45 * rim);
    col = obsidian + mix(baseElem, baseCore, 0.5) * (spec * 1.45 + rim * (0.85 + 0.4 * kinEnergy) + hitPulse * 0.9);
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.55 * elemPhase);
  } else if (sid == 2) {
    // 2. Oscilloscope Mercury: liquid silver + phosphor CRT sine-trace rings & scanlines
    float scan = 0.72 + 0.28 * sin(gl_FragCoord.y * 1.8);
    float trace = exp(-pow(sin(vUv.y * 28.0 - uTime * 11.0 + sin(vUv.x * 16.0) * 1.6), 2.0) * 14.0);
    vec3 mercury = mix(vec3(0.18, 0.24, 0.28), vec3(0.84, 0.95, 0.96), lum) + rim * 0.5;
    vec3 phosphor = mix(vec3(0.13, 0.95, 0.74), baseElem, 0.45);
    col = (mercury * 0.65 + phosphor * (trace * (1.2 + uIntensity * 0.4) + rim * 0.7 + hitPulse)) * scan;
    if (isFlame) col += thermalPalette(elemPhase, phosphor, baseCore) * 0.55;
  } else if (sid == 3) {
    // 3. Encrypted ASCII Swarm: cell-quantized procedural glyph density + impact scramble
    vec2 cellCoord = floor(vUv * mix(16.0, 26.0, seamHard));
    vec2 cellLocal = fract(vUv * mix(16.0, 26.0, seamHard)) - 0.5;
    float scramble = step(0.15, hitPulse) * floor(uTime * 18.0);
    float glyphSeed = hash21(cellCoord + vec2(floor(uTime * 3.0) + scramble, 7.1));
    float density = clamp(lum * 0.85 + kinEnergy * 0.35, 0.0, 1.0);
    float stroke = 0.0;
    if (density > 0.75) {
      stroke = step(max(abs(cellLocal.x), abs(cellLocal.y)), 0.38);
    } else if (density > 0.45) {
      stroke = max(step(abs(cellLocal.x), 0.11), step(abs(cellLocal.y), 0.11));
    } else if (density > 0.2) {
      stroke = step(length(cellLocal), 0.18 + 0.06 * glyphSeed);
    }
    vec3 termBg = vec3(0.01, 0.09, 0.04);
    vec3 termFg = mix(vec3(0.16, 0.92, 0.44), baseElem, 0.55);
    col = mix(termBg, termFg * (1.1 + hitPulse * 0.9), stroke);
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), stroke * 0.65);
  } else if (sid == 4) {
    // 4. Origami: crisp folded-paper facets + bright crease ridges
    vec2 foldUv = vUv * mix(6.0, 12.0, seamHard);
    vec2 f = fract(foldUv);
    float diag = abs(f.x - f.y);
    float crease = 1.0 - smoothstep(0.0, 0.06, min(diag, min(f.x, f.y)));
    float facetLight = 0.72 + 0.28 * step(f.x, f.y) + 0.15 * ndotl;
    vec3 paperBase = mix(vec3(0.95, 0.89, 0.76), baseElem, 0.62);
    col = paperBase * facetLight + vec3(1.0, 0.98, 0.92) * crease * (0.45 + 0.35 * seamHard);
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.65);
  } else if (sid == 5) {
    // 5. PS1 Retro: 5-bit color quantization + 4x4 ordered Bayer dithering
    float dither = (bayer4(gl_FragCoord.xy) - 0.5) / 14.0;
    vec3 raw = (isFlame ? thermalPalette(elemPhase, baseElem, baseCore) : baseElem * (0.35 + 0.75 * ndotl)) + baseCore * rim * 0.35;
    col = floor(clamp(raw + dither, 0.0, 1.0) * 7.0 + 0.5) / 7.0;
    col += vec3(0.06, 0.02, 0.08) * seamHard;
  } else if (sid == 6) {
    // 6. Toy Blocks: chamfered plate-voxel grid with clean bevel highlights (brand-free)
    vec2 grid = vUv * vec2(10.0, 22.0);
    vec2 q = abs(fract(grid) - 0.5);
    float bevel = smoothstep(0.36, 0.48, max(q.x, q.y));
    float tileId = hash21(floor(grid));
    vec3 tileCol = mix(baseElem, baseCore, tileId * 0.28);
    col = tileCol * (0.52 + 0.58 * ndotl) * (1.0 - bevel * 0.42) + vec3(1.0, 0.98, 0.92) * (1.0 - bevel) * rim * 0.38;
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.65);
  } else if (sid == 7) {
    // 7. Stepped Clay: matte plasticine + fingerprint bump ridges strictly clamped by (1.0 - seamHard)
    float fpMask = clamp(1.0 - seamHard, 0.0, 1.0);
    vec2 fpCenter = floor(vUv * 5.0) + 0.5;
    float fpRing = sin(length(vUv * 5.0 - fpCenter) * 34.0 + hash21(fpCenter) * 6.28);
    float clayGrain = (noise2(vUv * 18.0 + floor(tEff * 12.0) * 0.03) - 0.5) * 0.14 * fpMask;
    float matte = 0.42 + 0.58 * smoothstep(0.0, 0.85, ndotl);
    vec3 clayTone = mix(vec3(0.85, 0.53, 0.38), baseElem, 0.68);
    col = clayTone * (matte + fpRing * 0.075 * fpMask + clayGrain);
    // Crisp manufactured edge highlight where seamHard is high (gun rails/sights stay razor-clean)
    col += baseCore * (0.14 * rim + 0.18 * seamHard * ndotl);
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.72);
  } else if (sid == 8) {
    // 8. Chroma Key Gel: translucent refractive jelly + caustics + RGB Fresnel split
    float caustics = pow(0.5 + 0.5 * sin(vUv.x * 18.0 + uTime * 3.5) * cos(vUv.y * 16.0 - uTime * 2.8), 3.0);
    vec3 gelTint = mix(baseElem, vec3(0.25, 0.94, 0.98), 0.35);
    vec3 chromaSplit = vec3(rim * 0.9, rim * 0.3 + caustics * 0.5, (1.0 - rim) * 0.4 + hitPulse);
    col = gelTint * (0.45 + 0.55 * ndotl) + chromaSplit * 0.55 + baseCore * caustics * 0.65;
    alpha *= mix(0.76, 0.96, rim + caustics * 0.3);
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.6);
  } else if (sid == 9) {
    // 9. Wireframe CAD: metallic wire lattice + double-density structural CAD edge loops on seamHardness
    float density = mix(10.0, 22.0, seamHard);
    vec2 g = abs(fract(vUv * density) - 0.5);
    float lineW = mix(0.08, 0.14, seamHard);
    float wire = 1.0 - smoothstep(lineW * 0.4, lineW, min(g.x, g.y));
    float diag = 1.0 - smoothstep(0.02, 0.07, abs(g.x - g.y));
    float cage = max(wire, diag * 0.45 * seamHard);
    vec3 wireCol = mix(vec3(0.12, 0.85, 0.96), baseElem, 0.6);
    vec3 fillCol = baseElem * 0.12 + vec3(0.02, 0.06, 0.10);
    col = mix(fillCol, wireCol * (1.25 + 0.5 * kinEnergy + hitPulse), max(cage, rim * 0.75));
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), max(cage, 0.45) * elemPhase);
  } else if (sid == 10) {
    // 10. Bleeding Ink Wash: Sumi-e wet-edge dark pooling + watercolor paper granulation
    float gran = noise2(vUv * 24.0) * 0.18 + noise2(vUv * 7.0) * 0.12;
    float wetEdge = smoothstep(0.32, 0.85, rim);
    vec3 paper = vec3(0.96, 0.94, 0.89);
    vec3 wash = mix(paper, baseElem, 0.55 + 0.35 * (1.0 - ndotl) + gran);
    vec3 sumiBorder = baseElem * 0.22 + vec3(0.04, 0.06, 0.14);
    col = mix(wash, sumiBorder, wetEdge * (0.7 + 0.25 * seamHard));
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.7);
  } else if (sid == 11) {
    // 11. Graphite Dust: cross-hatched charcoal strokes + hard dark pencil contours
    vec2 hUv = vUv * mix(18.0, 32.0, seamHard);
    float s1 = abs(fract(hUv.x + hUv.y) - 0.5);
    float s2 = abs(fract(hUv.x - hUv.y) - 0.5);
    float hatch1 = 1.0 - smoothstep(0.05, 0.14, s1);
    float hatch2 = 1.0 - smoothstep(0.05, 0.14, s2);
    float shade = (1.0 - ndotl);
    float inkMask = clamp(hatch1 * step(0.25, shade) + hatch2 * step(0.55, shade) + rim * (0.65 + 0.3 * seamHard), 0.0, 1.0);
    vec3 sketchPaper = mix(vec3(0.94, 0.93, 0.89), baseCore, 0.25);
    vec3 graphite = mix(vec3(0.11, 0.11, 0.12), baseElem * 0.35, 0.35);
    col = mix(sketchPaper, graphite, inkMask);
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.65);
  } else if (sid == 12) {
    // 12. Living Paint Dab: thick impasto palette-knife ridges + gouache warmth
    vec2 dabUv = vUv * vec2(12.0, 6.0);
    float bristle = 0.5 + 0.5 * sin(dabUv.y * 26.0 + noise2(dabUv * 2.0) * 6.0);
    float ridge = smoothstep(0.65, 0.95, fract(dabUv.x + noise2(dabUv) * 0.35));
    col = mix(baseElem, baseCore, 0.22 * bristle) * (0.48 + 0.58 * ndotl) + vec3(1.0, 0.95, 0.84) * ridge * 0.24;
    if (isFlame) col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.72);
  } else if (sid == 13) {
    // 13. Knit / Braided Cord (Case Study A: Knitted Fire & Case Study B: Ballistic Weave)
    // Advect knit UVs upward along +Y when rendering elemental flame or flowing beam!
    float advScroll = (isFlame || uAdvectionSpeed > 0.01) ? (uTime * max(1.5, uAdvectionSpeed) * 0.28) : 0.0;
    float gauge = mix(10.0, 10.0 * max(1.0, uStitchGauge), seamHard);
    vec2 knitUv = vec2(vUv.x * gauge, vUv.y * gauge * 1.4 - advScroll);
    vec2 cell = fract(knitUv) - 0.5;
    // V-stitch knit SDF + cable-twist normal shade
    float vShape = abs(abs(cell.x) - (cell.y + 0.36) * 0.62);
    float loopMask = 1.0 - smoothstep(0.12, 0.24, vShape);
    float twist = 0.76 + 0.24 * sin((cell.y - abs(cell.x) * 0.6) * 20.0);

    if (isFlame) {
      // Tip unraveling: where vHeat < 0.25, tight cable-knit transitions into frayed ember wisps
      float frayNoise = noise2(knitUv * 1.6 + vec2(0.0, -uTime * 3.0));
      float tipFade = smoothstep(0.04, 0.25, elemPhase);
      float wisp = step(0.45, frayNoise) * (1.0 - tipFade);
      vec3 fireCol = thermalPalette(elemPhase, baseElem, baseCore) * (0.9 + 0.32 * uFlickerEnergy);
      col = fireCol * mix(0.68, 1.18, loopMask * twist);
      alpha *= clamp(tipFade + wisp * 0.75, 0.0, 1.0);
    } else {
      vec3 yarnBase = mix(baseElem, baseCore, 0.18 * loopMask);
      col = yarnBase * (0.42 + 0.62 * ndotl) * mix(0.62, 1.08, loopMask * twist);
      // Micro-gauge ballistic weave sheen along manufactured seamHardness zones
      if (isManufactured) {
        col += baseCore * (0.15 * seamHard * ndotl + 0.12 * rim);
      } else {
        col += baseCore * (0.28 * rim + 0.45 * hitPulse);
      }
    }
  } else if (sid == 14) {
    // 14. Felt: fuzzy multi-fiber wool surface + rim-lit stray fiber halo + whip-stitch seams
    float fibers = noise2(vUv * 42.0) * 0.55 + noise2(vUv * 95.0) * 0.45;
    float stitchLine = (1.0 - smoothstep(0.04, 0.1, abs(fract(vUv.x * 16.0) - 0.5))) * step(0.5, fract(vUv.y * 8.0)) * seamHard;
    vec3 wool = mix(baseElem, baseCore, 0.14 * fibers);
    col = wool * (0.48 + 0.55 * ndotl) * (0.86 + 0.22 * fibers) + baseCore * (rim * 0.72 + stitchLine * 0.45 + hitPulse * 0.4);
    if (isFlame) {
      col = mix(col, thermalPalette(elemPhase, baseElem, baseCore), 0.72);
      alpha *= smoothstep(0.03, 0.22, elemPhase);
    }
  }

  gl_FragColor = vec4(col, clamp(alpha, 0.0, 1.0));
}
`

/**
 * Resolves effective per-style overrides (deformation budget & stitch gauge)
 * for a given ability's structural profile and styleOverrides map.
 */
export function resolveStyleConstraints(cartridge, structuralProfile = {}, styleOverrides = {}) {
  const override =
    styleOverrides?.[cartridge.id] ||
    (cartridge.aliases || []).map(a => styleOverrides?.[a]).find(Boolean) ||
    {}

  const silLock = Number(structuralProfile?.silhouetteLock ?? structuralProfile?.silhouette_lock ?? 0.5)
  const allowStepped =
    structuralProfile?.allowStyleSteppedFPS ??
    structuralProfile?.allow_style_stepped_fps ??
    (silLock < 0.75)

  let deformationBudget = cartridge.defaultDeformationBudget
  if (Number.isFinite(override.maxWobbleDisplacement ?? override.max_wobble_displacement)) {
    const maxWobble = Number(override.maxWobbleDisplacement ?? override.max_wobble_displacement)
    // Scale normalized shader displacement budget tightly to match maxWobbleDisplacement
    deformationBudget = Math.min(deformationBudget, Math.max(0.001, maxWobble * 8.0))
  } else if (Number.isFinite(override.deformationBudget ?? override.deformation_budget)) {
    deformationBudget = Number(override.deformationBudget ?? override.deformation_budget)
  }

  const stitchGauge = Number(
    override.stitchGaugeMultiplier ?? override.stitch_gauge_multiplier ?? (silLock > 0.8 ? 2.4 : 1.0),
  )

  return {
    deformationBudget,
    stitchGauge,
    allowStyleSteppedFPS: Boolean(allowStepped),
    fpsCap: Number(override.steppedFps ?? override.stepped_fps ?? cartridge.fpsCap),
  }
}

/**
 * Creates a Three.js r187 WebGL2 ShaderMaterial implementing the shared Spell IR
 * uniform contract and `aStructMask` Style Deformation Budget.
 */
export function createStyleMaterial({
  styleId = 'standard',
  primitiveType = 'sphere',
  structuralProfile = {},
  kineticProfile = {},
  styleOverrides = {},
  primaryColor = '#38BDF8',
  secondaryColor = '#E0F2FE',
  intensity = 1.0,
  transparent = true,
  blending = THREE.NormalBlending,
  side = THREE.FrontSide,
  depthWrite = true,
  opacity = 1.0,
} = {}) {
  const cartridge = resolveStyleCartridge(styleId)
  const constraints = resolveStyleConstraints(cartridge, structuralProfile, styleOverrides)
  const primCode = PRIMITIVE_CODES[String(primitiveType || 'sphere').toLowerCase()] ?? 0
  const advectionSpeed = Number(
    kineticProfile?.active?.advectionSpeed ??
      kineticProfile?.active?.advection_speed ??
      (primCode === PRIMITIVE_CODES.flame ? 3.8 : 0.0),
  )

  const mat = new THREE.ShaderMaterial({
    vertexShader: STYLE_VERTEX_SHADER,
    fragmentShader: STYLE_FRAGMENT_SHADER,
    uniforms: {
      // Canonical 5 Shared Spell IR Uniforms
      uElementColor: { value: new THREE.Color(primaryColor) },
      uSecondaryColor: { value: new THREE.Color(secondaryColor) },
      uIntensity: { value: Number(intensity) || 1.0 },
      uLifecyclePhase: { value: 0.0 },
      uSteppedTime: { value: 0.0 },
      uImpactPoint: { value: new THREE.Vector3(0, -999, 0) },
      // Supporting pipeline uniforms
      uTime: { value: 0.0 },
      uImpactStrength: { value: 0.0 },
      uStyleId: { value: cartridge.shaderCode },
      uPrimitiveType: { value: primCode },
      uDeformationBudget: { value: constraints.deformationBudget },
      uStitchGauge: { value: constraints.stitchGauge },
      uAdvectionSpeed: { value: advectionSpeed },
      uFlickerEnergy: { value: 1.0 },
      uAllowSteppedFPS: { value: constraints.allowStyleSteppedFPS ? 1.0 : 0.0 },
      uOpacity: { value: opacity },
    },
    transparent,
    blending,
    side,
    depthWrite,
  })

  mat.userData.styleContract = {
    primitiveType: String(primitiveType || 'sphere').toLowerCase(),
    structuralProfile,
    kineticProfile,
    styleOverrides,
    fpsCap: constraints.fpsCap,
    allowStyleSteppedFPS: constraints.allowStyleSteppedFPS,
  }
  return mat
}

/**
 * StyleVFXAdapter: Coordinates the active style cartridge across ALL live
 * abilities in the scene. Swapping cartridges updates uniforms across every
 * tracked ability material instantaneously with zero spell recompilation.
 */
export class StyleVFXAdapter {
  constructor({ initialStyle = 'standard' } = {}) {
    this._cartridge = resolveStyleCartridge(initialStyle)
    this._materials = new Set()
    this._elapsedSec = 0
    this._lastImpactPoint = new THREE.Vector3(0, -999, 0)
    this._lastImpactStrength = 0
  }

  get activeStyleId() {
    return this._cartridge.id
  }

  get activeCartridge() {
    return this._cartridge
  }

  get trackedMaterialCount() {
    return this._materials.size
  }

  listCartridges() {
    return STYLE_CARTRIDGES
  }

  getPantheon13() {
    return PANTHEON_13_CARTRIDGES
  }

  getMatrix() {
    return STYLE_VFX_MATRIX
  }

  /**
   * Swaps the active visual cartridge live across all registered ability
   * materials without recompiling spell simulation or geometry.
   */
  setStyle(styleId) {
    const next = resolveStyleCartridge(styleId)
    this._cartridge = next
    for (const mat of this._materials) {
      this._applyCartridgeToMaterial(mat, next)
    }
    return next
  }

  _applyCartridgeToMaterial(mat, cartridge) {
    if (!mat?.uniforms) return
    const meta = mat.userData?.styleContract || {}
    const constraints = resolveStyleConstraints(cartridge, meta.structuralProfile, meta.styleOverrides)
    meta.fpsCap = constraints.fpsCap
    meta.allowStyleSteppedFPS = constraints.allowStyleSteppedFPS

    mat.uniforms.uStyleId.value = cartridge.shaderCode
    mat.uniforms.uDeformationBudget.value = constraints.deformationBudget
    mat.uniforms.uStitchGauge.value = constraints.stitchGauge
    mat.uniforms.uAllowSteppedFPS.value = constraints.allowStyleSteppedFPS ? 1.0 : 0.0
    mat.uniforms.uSteppedTime.value = computeSteppedTime(
      this._elapsedSec,
      constraints.fpsCap,
      constraints.allowStyleSteppedFPS,
    )
  }

  /**
   * Creates and tracks a style-bounded material for any ability primitive,
   * manufactured rig part, or elemental emitter.
   */
  createMaterial(options = {}) {
    const mat = createStyleMaterial({
      ...options,
      styleId: options.styleId ?? this._cartridge.id,
    })
    this._materials.add(mat)
    const origDispose = mat.dispose.bind(mat)
    mat.dispose = () => {
      this._materials.delete(mat)
      origDispose()
    }
    return mat
  }

  /**
   * Records a localized impact coordinate for shield/block deformation
   * (knit flex, gel wobble, ferrofluid spike, ASCII scramble).
   */
  recordImpact(worldPoint, strength = 1.0) {
    if (worldPoint) {
      this._lastImpactPoint.copy(worldPoint)
    }
    this._lastImpactStrength = Math.max(0, Math.min(1, Number(strength) || 1.0))
    for (const mat of this._materials) {
      if (mat.uniforms?.uImpactPoint) {
        mat.uniforms.uImpactPoint.value.copy(this._lastImpactPoint)
        mat.uniforms.uImpactStrength.value = this._lastImpactStrength
      }
    }
  }

  /**
   * Advances time and updates shared uniforms (`uTime`, `uSteppedTime`,
   * `uImpactStrength`) across all tracked materials each frame.
   */
  update(deltaSec) {
    const dt = Math.min(0.1, Math.max(0, Number(deltaSec) || 0))
    this._elapsedSec += dt
    if (this._lastImpactStrength > 0) {
      this._lastImpactStrength = Math.max(0, this._lastImpactStrength - dt * 2.4)
    }
    for (const mat of this._materials) {
      const u = mat.uniforms
      if (!u) continue
      const meta = mat.userData?.styleContract || {}
      u.uTime.value = this._elapsedSec
      u.uSteppedTime.value = computeSteppedTime(
        this._elapsedSec,
        meta.fpsCap ?? this._cartridge.fpsCap,
        meta.allowStyleSteppedFPS ?? true,
      )
      u.uImpactStrength.value = this._lastImpactStrength
    }
  }

  dispose() {
    for (const mat of Array.from(this._materials)) {
      mat.dispose()
    }
    this._materials.clear()
  }
}
