// Port of MonsterBody.cs looks table and Hidden/Haunt/Monster + all 14 HauntStyle
// monster cartridges, using the 12 real embedded triplanar skin textures from Unity
// Resources/Monsters/skin-*.jpg (loaded via gods.js bytesOf() + cached Blob URLs).
// Enforces KidMode blood-free _SkinDye across all 14 styles and ALL-STOP age freeze.

import {THREE} from '../stage.js'
import {bytesOf} from '../gods.js'
import {HAUNT_MONSTER_LOOKS, KID_DYE_MAP, resolveHauntAssetId, getHauntLook} from './haunt-data.js'
export {HAUNT_MONSTER_LOOKS, resolveHauntAssetId, getHauntLook}

// Exact HauntStyle.cs MonsterShaders mapping (all 14 stylization engines + default 0).
export const MONSTER_STYLE_MODES = Object.freeze({
  haunt_default: 0,
  knit_triplanar: 1,
  cel_ferrofluid: 2,
  crt_mercury: 3,
  bayer_halftone: 4,
  origami_facet: 5,
  ps1_retro: 6,
  toy_block: 7,
  clay_felt: 8,
  depth_pixel: 9,
  ascii_wireframe: 10,
  ascii_ferrofluid: 11,
  watercolor_wash: 12,
  ink_crosshatch: 13,
  gouache_painterly: 14,
})

const skinTexCache = new Map()
const skinBlobUrls = []
let fallbackTex = null

function getFallbackSkinTex() {
  if (fallbackTex) return fallbackTex
  const data = new Uint8Array([155, 148, 140, 255])
  fallbackTex = new THREE.DataTexture(data, 1, 1, THREE.RGBAFormat)
  fallbackTex.needsUpdate = true
  return fallbackTex
}

function getSkinTexture(skinName) {
  const key = skinName || 'dead'
  if (skinTexCache.has(key)) return skinTexCache.get(key)
  try {
    const raw = new Uint8Array(bytesOf(`haunt-skin-${key}`))
    const url = URL.createObjectURL(new Blob([raw], {type: 'image/jpeg'}))
    skinBlobUrls.push(url)
    const loader = new THREE.TextureLoader()
    const tex = loader.load(url)
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping
    tex.colorSpace = THREE.NoColorSpace
    skinTexCache.set(key, tex)
    return tex
  } catch {
    return getFallbackSkinTex()
  }
}

export function disposeSkinTextureCache() {
  for (const tex of skinTexCache.values()) {
    try { tex.dispose?.() } catch { /* ignore */ }
  }
  skinTexCache.clear()
  for (const url of skinBlobUrls) {
    try { URL.revokeObjectURL(url) } catch { /* ignore */ }
  }
  skinBlobUrls.length = 0
  if (fallbackTex) {
    fallbackTex.dispose()
    fallbackTex = null
  }
}

export function createHauntMonsterMaterial(hauntId, {kidMode = false, style = null} = {}) {
  const look = getHauntLook(hauntId)
  const skinDye = KID_DYE_MAP[look.skin] || [0.85, 0.78, 0.68]
  const engine = style?.monsterStyle?.engine || 'haunt_default'
  const styleMode = MONSTER_STYLE_MODES[engine] ?? 0
  const skinTex = getSkinTexture(look.skin)

  const uniforms = {
    _Skin: {value: skinTex},
    _Tint: {value: new THREE.Vector3(...look.tint)},
    _Eye: {value: new THREE.Vector3(...look.eye)},
    _SkinDye: {value: new THREE.Vector3(...skinDye)},
    _Tile: {value: look.tile},
    _Wet: {value: look.wet},
    _Gore: {value: kidMode ? 0.0 : look.gore},
    _Height: {value: Math.max(0.5, look.height)},
    _Age: {value: 0.0},
    _Seed: {value: 0.37},
    _Form: {value: 1.0},
    _Slump: {value: 0.0},
    _Alert: {value: 0.0},
    _KidMode: {value: kidMode ? 1.0 : 0.0},
    _StyleMode: {value: styleMode},
    _TorchPos: {value: new THREE.Vector3(0, 1.55, 0)},
    _TorchDir: {value: new THREE.Vector3(0, 0, -1)},
    _FogDensity: {value: kidMode ? 0.035 : 0.075},
    _SssStrength: {value: 0.0},
  }

  const mat = new THREE.ShaderMaterial({
    uniforms,
    side: THREE.DoubleSide,
    vertexShader: /* glsl */`
      #include <common>
      #include <skinning_pars_vertex>
      varying vec3 vOs;
      varying vec3 vWs;
      varying vec3 vNormalWs;
      varying vec3 vNormalOs;
      varying vec3 vVcol;
      uniform float _Height, _Age, _Seed, _Slump, _Alert;
      void main() {
        vec3 transformed = position;
        vec3 objectNormal = normal;
        float t = _Age + _Seed * 17.0;
        float h = clamp(position.y, 0.0, 1.0);
        float c = (h - 0.62) * 4.5;
        transformed.xz *= 1.0 + 0.025 * exp(-c * c) * sin(t * 1.9);
        float shudder = (_Alert * 0.008) * sin(t * 27.0 + h * 15.0);
        transformed.x += shudder;
        #include <skinbase_vertex>
        #include <skinnormal_vertex>
        #include <skinning_vertex>
        vec4 worldPos = modelMatrix * vec4(transformed, 1.0);
        vOs = position;
        vWs = worldPos.xyz;
        vNormalOs = normalize(normal);
        vNormalWs = normalize(mat3(modelMatrix) * objectNormal);
        #ifdef USE_COLOR
          vVcol = color.rgb;
        #else
          vVcol = vec3(0.75, 0.6, 0.0);
        #endif
        gl_Position = projectionMatrix * viewMatrix * worldPos;
      }
    `,
    fragmentShader: /* glsl */`
      uniform sampler2D _Skin;
      uniform vec3 _Tint, _Eye, _SkinDye, _TorchPos, _TorchDir;
      uniform float _Tile, _Wet, _Gore, _Height, _Age, _Seed, _Form, _Slump, _Alert, _KidMode, _FogDensity, _SssStrength;
      uniform int _StyleMode;
      varying vec3 vOs;
      varying vec3 vWs;
      varying vec3 vNormalWs;
      varying vec3 vNormalOs;
      varying vec3 vVcol;

      float h12(vec2 p) {
        vec3 p3 = fract(vec3(p.xyx) * 0.1031);
        p3 += dot(p3, p3.yzx + 33.33);
        return fract((p3.x + p3.y) * p3.z);
      }
      float bayer2(vec2 a) { a = floor(a); return fract(a.x * 0.5 + a.y * a.y * 0.75); }
      float bayer4(vec2 a) { a = mod(floor(a), 4.0); return bayer2(a * 0.5) * 0.25 + bayer2(a); }

      vec3 sampleSkin(vec3 p, vec3 w) {
        return texture2D(_Skin, p.zy).rgb * w.x
             + texture2D(_Skin, p.xz).rgb * w.y
             + texture2D(_Skin, p.xy).rgb * w.z;
      }

      void main() {
        vec3 w = pow(abs(normalize(vNormalOs)), vec3(4.0));
        w /= max(w.x + w.y + w.z, 1e-4);
        vec3 base = sampleSkin(vOs * _Tile + _Seed, w);
        float lum = dot(base, vec3(0.3, 0.6, 0.1));
        float stain = dot(sampleSkin(vec3(vOs.x * 2.3, vOs.y * 0.55, vOs.z * 2.3) * _Tile * 0.6 + 3.7, w), vec3(0.3, 0.6, 0.1));

        if (_Form < 0.999) {
          float dissolve = _Form * 1.15 - lum * 0.6 - 0.5 * h12(floor(vOs.xy * 36.0) + floor(vOs.z * 24.0));
          if (dissolve < 0.0) discard;
        }

        vec3 n = normalize(vNormalWs) * (gl_FrontFacing ? 1.0 : -1.0);
        vec3 view = normalize(cameraPosition - vWs);
        vec3 toLight = normalize(_TorchPos - vWs);
        float dist = length(_TorchPos - vWs);
        float spot = smoothstep(0.65, 0.96, dot(-toLight, normalize(_TorchDir)));
        float atten = 1.0 / (1.0 + 0.06 * dist * dist);

        // Crease AO and gore stain (strictly 0 in KidMode)
        float ao = mix(0.28, 1.0, clamp(vVcol.r * vVcol.r, 0.18, 1.0));
        float bh = clamp(vOs.y, 0.0, 1.0);
        float bs = abs(vOs.x);
        float fed = clamp(1.0 - abs(bh - 0.74) * 5.0, 0.0, 1.0) * clamp(1.3 - bs * 6.0, 0.0, 1.0);
        float goreVal = _KidMode > 0.5 ? 0.0 : _Gore;
        float blood = clamp((0.16 + 0.30 * goreVal + 0.26 * fed * goreVal - stain) * 7.0, 0.0, 1.0) * clamp(goreVal * 1.5, 0.0, 1.0);

        vec3 tint = _Tint;
        if (_KidMode > 0.5) {
          blood = 0.0;
          base = _SkinDye * clamp(0.42 + 0.45 * lum, 0.25, 0.92);
          tint = vec3(1.0);
        }

        vec3 albedo = base * tint * mix(0.75, 1.25, vVcol.g);
        albedo = mix(albedo, vec3(0.34, 0.010, 0.006) * (0.35 + lum), blood * 0.92);

        float ndl = max(dot(n, toLight), 0.0);
        float lit = ndl * (0.35 + 1.4 * spot * atten);
        float ambFloor = _KidMode > 0.5 ? 0.24 : 0.18;
        float rim = pow(1.0 - max(dot(n, view), 0.0), 3.2);
        vec3 col = albedo * (lit * lit * 0.35 + lit * 1.15 + ambFloor) * ao;
        if (_KidMode > 0.5) col = clamp(col, 0.0, 0.88);
        float wet = clamp(_Wet + blood * 0.7, 0.0, 1.0) * (0.35 + lum);

        // All 14 HauntStyle monster shader cartridges (1..14)
        if (_StyleMode == 1) {
          // knit_triplanar
          vec2 st = vOs.xy * 20.0 + vOs.z * 8.0;
          float d = abs(abs(fract(st.x) - 0.5) - mix(0.10, 0.38, fract(st.y + 0.15))) * 4.0;
          float stitch = sqrt(clamp(1.0 - d * d, 0.0, 1.0));
          col = mix(col * 0.72, col * 1.22, stitch);
        } else if (_StyleMode == 2) {
          // cel_ferrofluid
          float band = floor(clamp(ndl, 0.0, 1.0) * 3.0) / 3.0;
          col = albedo * (0.38 + 0.85 * band) + rim * vec3(0.35, 0.42, 0.52);
          if (rim > 0.65) col *= 0.25;
        } else if (_StyleMode == 3) {
          // crt_mercury
          float stripe = mod(floor(gl_FragCoord.x / 2.0), 3.0);
          vec3 mask = vec3(stripe < 0.5 ? 1.15 : 0.8, stripe >= 0.5 && stripe < 1.5 ? 1.15 : 0.8, stripe >= 1.5 ? 1.15 : 0.8);
          float sheen = pow(max(dot(reflect(-view, n), toLight), 0.0), 12.0);
          col = (vec3(0.55, 0.78, 0.74) * (0.3 + lit) + sheen * 0.9) * mask;
        } else if (_StyleMode == 4) {
          // bayer_halftone
          float cut = bayer4(gl_FragCoord.xy / 3.0) - 0.46875;
          float tone = clamp(dot(col, vec3(0.3, 0.59, 0.11)) + cut * 0.45, 0.0, 1.0);
          col = mix(vec3(0.06, 0.08, 0.07), vec3(0.75, 0.95, 0.82), step(0.42, tone));
        } else if (_StyleMode == 5) {
          // origami_facet
          vec3 fn = normalize(cross(dFdx(vWs), dFdy(vWs)));
          float facet = 0.4 + 0.85 * max(dot(fn, toLight), 0.0);
          col = mix(vec3(0.92, 0.88, 0.78), albedo * 1.15, 0.45) * facet;
        } else if (_StyleMode == 6) {
          // ps1_retro
          col = floor(clamp(col, 0.0, 1.0) * 15.0 + (bayer4(gl_FragCoord.xy / 2.0) - 0.5) * 0.8 + 0.5) / 15.0;
        } else if (_StyleMode == 7) {
          // toy_block
          float plastic = pow(max(dot(n, normalize(toLight + view)), 0.0), 22.0) * 0.55;
          float studs = step(0.85, sin(vOs.x * 38.0) * sin(vOs.y * 38.0));
          col = albedo * (0.65 + 0.6 * floor(ndl * 4.0) / 4.0) + plastic + studs * 0.08;
        } else if (_StyleMode == 8) {
          // clay_felt
          float bump = 0.92 + 0.12 * sin(floor(_Age * 3.0) + vOs.y * 30.0);
          col = albedo * (0.45 + 0.75 * ndl) * bump + rim * 0.35 * vec3(0.88, 0.84, 0.78);
        } else if (_StyleMode == 9) {
          // depth_pixel
          float top = max(col.r, max(col.g, col.b));
          col *= max(floor(clamp(top, 0.0, 1.0) * 5.0 + 0.5), 0.5) / 5.0 / max(top, 0.02);
        } else if (_StyleMode == 10 || _StyleMode == 11) {
          // ascii_wireframe / ascii_ferrofluid
          vec2 cell = fract(gl_FragCoord.xy / 6.0);
          float wire = step(0.88, max(abs(cell.x - 0.5), abs(cell.y - 0.5)) * 2.0);
          float l = dot(col, vec3(0.3, 0.59, 0.11));
          vec3 tintC = _StyleMode == 10 ? vec3(0.45, 0.98, 0.68) : vec3(0.76, 0.82, 0.95);
          col = mix(col * 0.45, tintC * (0.4 + l), wire * 0.85);
        } else if (_StyleMode == 12) {
          // watercolor_wash
          float wash = 0.88 + 0.24 * sin(vOs.x * 16.0 + vOs.z * 11.0) * cos(vOs.y * 14.0);
          col = mix(vec3(0.92, 0.90, 0.84), albedo * 1.15, 0.68) * (0.55 + 0.55 * ndl) * wash;
        } else if (_StyleMode == 13) {
          // ink_crosshatch
          float l = dot(col, vec3(0.3, 0.59, 0.11));
          float h1 = step(0.45, fract((gl_FragCoord.x + gl_FragCoord.y) / 7.0));
          float h2 = step(0.45, fract((gl_FragCoord.x - gl_FragCoord.y) / 7.0));
          float ink = l < 0.3 ? h1 * h2 : l < 0.6 ? h1 : 1.0;
          col = mix(vec3(0.10, 0.11, 0.14), vec3(0.94, 0.91, 0.85), ink);
        } else if (_StyleMode == 14) {
          // gouache_painterly
          float stroke = 0.85 + 0.30 * sin((vOs.x + vOs.y) * 26.0);
          col = mix(vec3(dot(col, vec3(0.3, 0.59, 0.11))), col, 1.25) * stroke;
        } else {
          // haunt_default specular + rim
          col += pow(max(dot(n, normalize(toLight + view)), 0.0), mix(14.0, 70.0, wet)) * wet * 0.85 * ao * atten;
          col += rim * vec3(0.12, 0.16, 0.22) * ao;
        }

        col += _Alert * (rim * 1.4 + 0.12) * vec3(1.0, 0.10, 0.04);

        // Step 7 Subsurface Scattering: wrapped diffuse + backlit translucency
        if (_SssStrength > 0.01) {
          float wrapSss = clamp((dot(-n, toLight) + 0.35) / 1.35, 0.0, 1.0);
          float backSss = pow(clamp(dot(view, -normalize(toLight + n * 0.45)), 0.0, 1.0), 2.4);
          vec3 sssTint = _KidMode > 0.5 ? vec3(0.68, 0.88, 0.96) : vec3(0.82, 0.16, 0.10);
          col += sssTint * (wrapSss * 0.22 + backSss * 0.72) * atten * _SssStrength;
        }

        // Distance fog
        float fogK = exp(-_FogDensity * dist);
        vec3 fogCol = _KidMode > 0.5 ? vec3(0.18, 0.20, 0.24) : vec3(0.04, 0.045, 0.055);
        col = mix(fogCol, col, fogK);

        // Tapetum lucidum eye-shine & glowing eye band
        float flick = 0.82 + 0.18 * sin(_Age * 9.0 + _Seed * 40.0) * sin(_Age * 5.7);
        float core = pow(max(dot(n, view), 0.0), 1.5);
        float shine = pow(max(dot(n, view), 0.0), 6.0);
        float eyeMask = step(0.88, vVcol.b) + smoothstep(0.05, 0.0, abs(vOs.y - 0.82)) * smoothstep(0.35, 0.75, vNormalOs.z) * smoothstep(0.13, 0.03, abs(abs(vOs.x) - 0.075));
        eyeMask = clamp(eyeMask, 0.0, 1.0);
        vec3 eyeCol = (_Eye * (0.45 + 1.8 * core + shine) + 0.7 * pow(core, 6.0)) * flick * (1.0 - 0.75 * _Slump);
        col = mix(col, eyeCol, eyeMask);

        gl_FragColor = vec4(col, 1.0);
      }
    `,
  })
  mat.userData.hauntLook = look
  mat.userData.styleEngine = engine
  mat.userData.setKidMode = on => {
    const k = Boolean(on)
    mat.uniforms._KidMode.value = k ? 1.0 : 0.0
    mat.uniforms._Gore.value = k ? 0.0 : look.gore
    mat.uniforms._FogDensity.value = k ? 0.035 : 0.075
  }
  mat.userData.setAge = age => { mat.uniforms._Age.value = age }
  mat.userData.setForm = f => { mat.uniforms._Form.value = Math.max(0, Math.min(1, f)) }
  mat.userData.setSlump = s => { mat.uniforms._Slump.value = Math.max(0, Math.min(1, s)) }
  mat.userData.setAlert = a => { mat.uniforms._Alert.value = Math.max(0, Math.min(1, a)) }
  mat.userData.setTorch = (pos, dir) => {
    mat.uniforms._TorchPos.value.copy(pos)
    mat.uniforms._TorchDir.value.copy(dir)
  }
  return mat
}
