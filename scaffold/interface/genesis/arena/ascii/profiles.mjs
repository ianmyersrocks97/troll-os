import {materials, encodeCatalog} from './semantic.mjs'
import {buildTypeCases} from './type-cases.mjs'
import msdf from './msdf-atlas.json' with {type:'json'}

export const hybridLayers = Object.freeze(['auto','ascii','paper','pixel','standard'])
const valid = row => Number.isInteger(row) && row >= 0 && row < materials.length
const clamp = (v, lo, hi) => Math.min(hi,Math.max(lo,v))

// Per-row limits also apply to persisted overrides from older builds.
export function glyphLimits(row) {
  const m=materials[row], value=m.glyphScale
  const [min,max]=value<=.14?[.12,.14]:value<=.21?[.16,.21]:[.22,.264]
  return {min,max,minDensity:m.density>=.92?.92:0}
}

// No font rasterization at runtime. The MSDF's three channels are linear signed
// distances. Upload RGBA8 to avoid implementation-specific RGB alignment.
function fontTexture(T) {
  const raw = atob(msdf.rgb), bytes = new Uint8Array(msdf.width*msdf.height*4)
  for(let i=0, j=0; i<raw.length; i+=3,j+=4) {
    bytes[j]=raw.charCodeAt(i)
    bytes[j+1]=raw.charCodeAt(i+1)
    bytes[j+2]=raw.charCodeAt(i+2)
    bytes[j+3]=255
  }
  const t = new T.DataTexture(bytes,msdf.width,msdf.height,T.RGBAFormat)
  t.minFilter = t.magFilter = T.LinearFilter
  t.name = 'Symbols • JetBrains Mono MSDF'
  t.needsUpdate = true
  return t
}

// Build a tone ladder *inside* each material alphabet. The old six ink
// ramps keep their light-to-heavy order in blue. Alpha contains a matching
// structural choice ranked by measured glyph coverage, never ASCII code order.
export function tonedPatterns() {
  const {patterns,atlas}=encodeCatalog()
  const weight=new Uint16Array(128)
  for(let i=0;i<128;i++) for(let k=0;k<96;k++) {
    const x=(i%16)*8+k%8,y=Math.floor(i/16)*12+Math.floor(k/8)
    if(atlas[y*128+x]) weight[i]++
  }
  materials.forEach(({glyphs},row)=>{
    const alphabet=[...new Set(Array.from(glyphs,c=>c.charCodeAt(0)))].filter(c=>c>32)
    alphabet.sort((a,b)=>weight[a]-weight[b])
    for(let j=0;j<12;j++) {
      const k=Math.round(j/11*(alphabet.length-1))
      patterns[(32*row+1+j)*4+3]=alphabet[k] ?? 32
    }
  })
  return patterns
}

// A single state can be shared by the native press and the portable suite.
// Switching back to Standard frees the textures without losing the user's edits.
export function createProfiles(T) {
  const data = new Float32Array(materials.length*8)
  const overrides = {}, layers = {}
  let atlas, patterns, profiles, typeCases
  function write(row) {
    const m = materials[row], edit = overrides[row]
    data.set([edit?.scale ?? m.glyphScale,...m.glyphAspect,edit?.density ?? m.density,
      m.cellJitter,hybridLayers.indexOf(layers[row] ?? 'auto'),m.family,m.pattern],row*8)
    if (profiles) profiles.needsUpdate = true
  }
  for(let i=0;i<materials.length;i++) write(i)
  function configure({glyphOverride,resetGlyph,hybridLayer}={}) {
    if (resetGlyph==='all') {
      for(const key of Object.keys(overrides)) { delete overrides[key]; write(+key) }
    } else if(valid(resetGlyph)) {
      delete overrides[resetGlyph]
      write(resetGlyph)
    }
    if(valid(glyphOverride?.row)) {
      const {row,scale,density}=glyphOverride
      const m=materials[row], prev=overrides[row]
      if(Number.isFinite(scale) || Number.isFinite(density)) {
        const {min,max,minDensity}=glyphLimits(row)
        const s=Number.isFinite(scale) ? clamp(scale,min,max) : prev?.scale ?? m.glyphScale
        const d=Number.isFinite(density) ? clamp(density,minDensity,1) : prev?.density ?? m.density
        if(s===m.glyphScale && d===m.density) delete overrides[row]
        else overrides[row] = Object.freeze({scale:s,density:d})
        write(row)
      }
    }
    if(valid(hybridLayer?.row) && hybridLayers.includes(hybridLayer.layer)) {
      const {row,layer}=hybridLayer
      if(layer==='auto') delete layers[row]
      else layers[row]=layer
      write(row)
    }
  }
  function bindInk(u,camera) {
    u.msdf.value = atlas ??= fontTexture(T)
    u.uInvProjection.value.copy(camera.projectionMatrixInverse)
    u.uCameraWorld.value.copy(camera.matrixWorld)
  }
  function bind(u,camera,g,scale=1) {
    if(!profiles) {
      profiles = new T.DataTexture(data,2,materials.length,T.RGBAFormat,T.FloatType)
      patterns = new T.DataTexture(tonedPatterns(),32,materials.length,T.RGBAFormat)
      profiles.name='Symbols • meters, aspect, density, jitter, layer, family, motif'
      patterns.name='Symbols • 300 structural alphabets'
      profiles.needsUpdate = patterns.needsUpdate = true
      typeCases=new T.DataTexture(buildTypeCases(encodeCatalog().atlas),96,32,T.RGBAFormat)
      typeCases.name='Symbols • engraved stroke variants'
      typeCases.needsUpdate=true
    }
    u.surfaces.value = g.textures[1]
    u.coordinates.value = g.textures[3]
    u.features.value = g.textures[2]
    u.patterns.value = patterns
    u.profiles.value = profiles
    bindInk(u,camera)
    u.typeCases.value = typeCases
    u.uGlyphScale.value = scale
  }
  return {
    configure, bind, bindInk,
    get status(){return {glyphOverrides:{...overrides},hybridLayers:{...layers}}},
    get data(){return data},
    dispose() {
      for(const t of [atlas,patterns,profiles,typeCases]) t?.dispose()
      atlas = patterns = profiles = typeCases = null
    }
  }
}

export function glyphUniforms(T) {
  const v=value=>({value})
  return {
    surfaces:v(null), coordinates:v(null), features:v(null),
    patterns:v(null), profiles:v(null), msdf:v(null), typeCases:v(null),
    msdfBounds:v(new T.Vector4(...msdf.bounds)),
    msdfShape:v(new T.Vector3(msdf.columns,msdf.tile,msdf.range)),
    uGlyphScale:v(1), uInvProjection:v(new T.Matrix4()), uCameraWorld:v(new T.Matrix4())
  }
}
