import {resolveMaterial, rowForBlock, rowForArena, protectedSurface} from './semantic.mjs'
import {bladePosition} from '../blades.mjs'

// Re-use the scene's skeletons, morph weights, groups and instance matrices. Registered
// images get a separate protection marker but still occlude type on objects behind them.
const vertexShader = /* glsl */`
#include <common>
#include <batching_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#ifdef ARENA_BLOCKS
  in float kind, loose;
  const int arenaRow[${rowForArena.length}] = int[](${rowForArena.join(',')});
#endif
#ifdef ARENA_BLADES
  in vec4 root;
  in vec3 tuft;
  ${bladePosition}
#endif
#ifdef BOX_WORLD
  in float aKind;
  const int blockRow[${rowForBlock.length}] = int[](${rowForBlock.join(',')});
#endif
#ifdef CUTOUT
 #ifdef USE_MAP
  uniform mat3 mapTransform;
  out vec2 vMapUv;
 #endif
 #ifdef USE_ALPHAMAP
  uniform mat3 alphaMapTransform;
  out vec2 vAlphaMapUv;
 #endif
 #ifdef USE_COLOR_ALPHA
  out float vertexAlpha;
 #endif
#endif
uniform int row;
flat out int vRow;
out vec3 vWorld;
out vec3 vNormal;
out vec2 vUv;
void main() {
  #ifdef CUTOUT
    #ifdef USE_MAP
      vMapUv = (mapTransform * vec3(MAP_UV,1.)).xy;
    #endif
    #ifdef USE_ALPHAMAP
      vAlphaMapUv = (alphaMapTransform * vec3(ALPHAMAP_UV,1.)).xy;
    #endif
    #ifdef USE_COLOR_ALPHA
      vertexAlpha = color.a;
    #endif
  #endif
  #ifdef ARENA_BLADES
  vWorld = bladePoint(root,tuft,position.y);
  vNormal = mat3(viewMatrix)*vec3(-sin(tuft.x*6.283),.4,cos(tuft.x*6.283));
  vUv = position.xy;
  vRow = tuft.z>.965 ? 71 : 60;
  gl_Position = projectionMatrix * viewMatrix * vec4(vWorld,1.);
  #else
  #include <batching_vertex>
  #include <morphinstance_vertex>
  #include <beginnormal_vertex>
  #include <morphnormal_vertex>
  #include <skinbase_vertex>
  #include <skinnormal_vertex>
  #include <defaultnormal_vertex>
  #include <begin_vertex>
  #include <morphtarget_vertex>
  #include <skinning_vertex>
  #include <project_vertex>
  vNormal = transformedNormal;
  vWorld = (vec4(mvPosition.xyz, 0.0) * viewMatrix).xyz + cameraPosition;
  vUv = uv;
  #ifdef BOX_WORLD
    int kind = int(aKind + .5);
    vRow = kind >= 0 && kind < ${rowForBlock.length} ? blockRow[kind] : -1;
  #else
    #ifdef ARENA_BLOCKS
      int k = int(kind+.5);
      // Fracturing blocks carry their own animated ink and cutouts.
      vRow = loose>.01 ? -3 : k>=0 && k<${rowForArena.length} ? arenaRow[k] : -1;
    #else
      vRow = row;
    #endif
  #endif
  #endif
}`
const fragmentShader = /* glsl */`
#ifdef CUTOUT
 uniform float cutoff, opacity;
 #ifdef USE_MAP
   uniform sampler2D map;
   in vec2 vMapUv;
 #endif
 #ifdef USE_ALPHAMAP
   uniform sampler2D alphaMap;
   in vec2 vAlphaMapUv;
 #endif
 #ifdef USE_COLOR_ALPHA
   in float vertexAlpha;
 #endif
#endif
flat in int vRow;
in vec3 vWorld;
in vec3 vNormal;
in vec2 vUv;
layout(location=0) out uvec4 surface;
layout(location=1) out uvec4 phase;
void main() {
  // Arena's color pass marks visible crumble ink with 2.5. Leave the
  // underlying surface in the ID buffer for the holes between those glyphs.
  if (vRow == -3) discard;
  #ifdef CUTOUT
    float alpha = opacity;
    #ifdef USE_MAP
      alpha *= texture(map,vMapUv).a;
    #endif
    #ifdef USE_ALPHAMAP
      alpha *= texture(alphaMap,vAlphaMapUv).g;
    #endif
    #ifdef USE_COLOR_ALPHA
      alpha *= vertexAlpha;
    #endif
    if (alpha < cutoff) discard;
  #endif
  vec3 n = vNormal * (gl_FrontFacing ? 1.0 : -1.0);
  n /= max(dot(abs(n),vec3(1.0)), 1e-6);
  vec2 oct = n.z >= 0.0 ? n.xy : (1.0 - abs(n.yx)) * mix(vec2(-1),vec2(1),step(0.0,n.xy));
  // material_id is a real integer 0..199. G0 falls back to the six native
  // rows, G1/2 select the two catalog banks, G3 protects authored images.
  int id = max(vRow,0);
  surface = uvec4(uint(id % 200), vRow == -2 ? 3u : vRow < 0 ? 0u : 1u + uint(id / 200),
                  uvec2(round(clamp(oct * .5 + .5,0.0,1.0) * 255.0)));
  #ifdef AUTHORED_UV
    vec2 coord = vUv;
  #else
    vec3 w = abs((vec4(n,0.0) * viewMatrix).xyz);
    vec2 coord = w.y > max(w.x,w.z) ? vWorld.xz : w.x > w.z ? vWorld.zy : vWorld.xy;
  #endif
  // Fixed point 8.8 preserves sub-cell coordinates on GPUs without float MRT.
  uvec2 xy = uvec2(floor(mod(coord,256.0) * 256.0));
  phase = uvec4(xy >> 8u, xy & 255u);
}`

export function createStructure(T, renderer) {
  const target = new T.WebGLRenderTarget(1, 1, {
    count: 2, format: T.RGBAIntegerFormat, type: T.UnsignedByteType, internalFormat: 'RGBA8UI',
    minFilter: T.NearestFilter, magFilter: T.NearestFilter, depthBuffer: true,
    depthTexture: new T.DepthTexture(1, 1, T.UnsignedIntType)
  })
  target.textures[0].name = 'Structure: material, bank, normal'
  target.textures[1].name = 'Structure: surface coordinates'
  const pool = new Map(), skipped = new T.MeshBasicMaterial({visible: false})
  const restores = [], black = new T.Color(), cutouts = new Map()
  // Match Three's UV channels and transforms, including changing texture
  // offsets. Only alpha-tested slots need a per-source coverage material.
  function coverage(source,baseKey,row) {
    const key = [source.id,baseKey,source.map?.channel,source.alphaMap?.channel,source.vertexColors].join('/')
    let material = cutouts.get(key)
    if (!material) {
      const defines = {CUTOUT:1}, uniforms = {row:{value:row},cutoff:{value:0},opacity:{value:1}}
      for(const prop of ['map','alphaMap']) {
        const t = source[prop]
        if (!t) continue
        const type = prop.toUpperCase(), channel = t.channel || 0
        defines['USE_'+type] = 1
        defines[type+'_UV'] = channel ? 'uv'+channel : 'uv'
        if (channel) defines['USE_UV'+channel] = 1
        uniforms[prop] = {value:null}
        uniforms[prop+'Transform'] = {value:null}
      }
      material = new T.ShaderMaterial({
        name:'Structure cutout', vertexShader, fragmentShader, glslVersion:T.GLSL3,
        uniforms, defines, vertexColors:source.vertexColors, side:source.side, blending:T.NoBlending, toneMapped:false
      })
      cutouts.set(key,material)
    }
    material.userData.used = true
    const u = material.uniforms
    u.cutoff.value = source.alphaTest
    u.opacity.value = source.opacity
    for(const prop of ['map','alphaMap']) {
      const t = source[prop]
      if (!t) continue
      if (t.matrixAutoUpdate) t.updateMatrix()
      u[prop].value = t
      u[prop+'Transform'].value = t.matrix
    }
    return material
  }
  function replacement(object, source, semantic) {
    if (!source || !source.visible || !object.isMesh || object.userData?.skipStructure ||
        !source.depthWrite || !source.depthTest || !source.colorWrite) return skipped
    const keep = semantic && protectedSurface(object,source)
    const auto = semantic && !keep && object.userData.semanticId == null && source.userData.semanticId == null &&
      object.userData.material_id == null && source.userData.material_id == null
    const boxWorld = auto && !!object.isInstancedMesh && !!object.geometry.attributes.aKind
    const arena = !keep && object.userData.arenaBlocks && (auto || !semantic)
    const blades = !!object.userData.arenaBlades
    const authored = !!(object.userData?.semanticUV || source.userData?.semanticUV)
    const row = keep ? -2 : boxWorld || arena || blades || !semantic ? -1 : resolveMaterial(object, source)
    const variant = boxWorld ? 1 : arena ? 2 : 0
    const key = blades ? source : (((row + 2) * 3 + source.side) * 3 + variant) * 2 + Number(authored)
    if (source.alphaTest>0 && !blades && !arena && !boxWorld) return coverage(source,key,row)
    let material = pool.get(key)
    if (!material) {
      const defines = {}
      if (boxWorld) defines.BOX_WORLD = 1
      if (arena) defines.ARENA_BLOCKS = 1
      if (blades) defines.ARENA_BLADES = 1
      if (authored) defines.AUTHORED_UV = 1
      material = new T.ShaderMaterial({
        name: 'Structure', vertexShader, fragmentShader, glslVersion: T.GLSL3,
        uniforms: blades ? source.uniforms : {row: {value: row}}, defines, side: source.side, blending: T.NoBlending, toneMapped: false
      })
      pool.set(key, material)
    }
    return material
  }
  return {
    target,
    render(scene, camera, width, height, semantic) {
      target.setSize(width, height)
      const {background, overrideMaterial} = scene, shadow = renderer.shadowMap
      const auto = shadow.autoUpdate, needs = shadow.needsUpdate, alpha = renderer.getClearAlpha()
      renderer.getClearColor(black)
      try {
        scene.background = null
        scene.overrideMaterial = null
        shadow.autoUpdate = shadow.needsUpdate = false
        scene.traverseVisible(o => {
          if (!o.material) return
          const m = o.material
          restores.push(o, m)
          o.material = Array.isArray(m) ? m.map(part => replacement(o, part, semantic)) : replacement(o, m, semantic)
        })
        renderer.setRenderTarget(target)
        renderer.setClearColor(0, 0)
        renderer.clear(true, true, false)
        // Three clears color attachment zero on integer targets. The second is
        // read only where the first is valid, so missing fragments never leak.
        renderer.render(scene, camera)
      } finally {
        for (let i = 0; i < restores.length; i += 2) restores[i].material = restores[i + 1]
        restores.length = 0
        for (const [key,m] of cutouts) {
          if (!m.userData.used) { m.dispose(); cutouts.delete(key) }
          else m.userData.used = false
        }
        shadow.autoUpdate = auto
        shadow.needsUpdate = needs
        scene.background = background
        scene.overrideMaterial = overrideMaterial
        renderer.setClearColor(black, alpha)
      }
      return target
    },
    dispose() {
      target.dispose()
      skipped.dispose()
      for (const m of pool.values()) m.dispose()
      pool.clear()
      for (const m of cutouts.values()) m.dispose()
      cutouts.clear()
    }
  }
}
