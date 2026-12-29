// Single-source-of-truth Realm ASCII constants & helpers backed directly by live arena/post.mjs.
// Eliminates duplicate shader definitions (I4) while exposing clean config defaults & atlas helper.
import {
  REALM_ASCII_RAMP,
  REALM_EDGE_STROKES,
  REALM_ASCII_GLYPHS,
  REALM_PRESS_FRAGMENT,
  pickRealmEdgeStroke,
} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const DEFAULT_ASCII_RAMP = REALM_ASCII_RAMP
export const EDGE_ASCII_STROKES = REALM_EDGE_STROKES
export const FULL_REALM_GLYPHS = REALM_ASCII_GLYPHS
export const LIVE_REALM_PRESS_FRAGMENT = REALM_PRESS_FRAGMENT
export {pickRealmEdgeStroke}
export {materials as STRUCTURAL_MATERIALS, matchMaterial, resolveMaterial} from '../../../../scaffold/interface/genesis/arena/ascii/semantic.mjs'

export const DEFAULT_REALM_ASCII_UNIFORMS = Object.freeze({
  structuralMix: 1,
  cellWidth: 6.0,
  cellHeight: 9.0,
  blackThreshold: 0.045,
  contrast: 1.38,
  colorQuantize: 14.0,
  shadowTint: '#07060c',
})

/**
 * Create a standalone crisp horizontal ASCII glyph atlas matching the live post.mjs glyph order.
 */
export function createAsciiAtlasTexture(
  THREE,
  ramp = DEFAULT_ASCII_RAMP,
  cellWidth = 16,
  cellHeight = 24,
  font = 'bold 20px Glyph, "JetBrains Mono", "Fira Code", monospace',
) {
  const glyphs = String(ramp || DEFAULT_ASCII_RAMP)
  const glyphCount = glyphs.length
  const cw = Math.max(1, Math.round(cellWidth))
  const ch = Math.max(1, Math.round(cellHeight))
  const w = cw * glyphCount

  if (typeof document === 'undefined' || !document.createElement) {
    const data = new Uint8Array(w * ch * 4)
    const texture = new THREE.DataTexture(data, w, ch, THREE.RGBAFormat)
    texture.minFilter = THREE.NearestFilter
    texture.magFilter = THREE.NearestFilter
    texture.generateMipmaps = false
    texture.needsUpdate = true
    return {texture, glyphCount, ramp: glyphs, cellWidth: cw, cellHeight: ch, dispose: () => texture.dispose()}
  }

  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = ch
  const ctx = canvas.getContext('2d')
  if (ctx) {
    ctx.fillStyle = '#000000'
    ctx.fillRect(0, 0, w, ch)
    ctx.fillStyle = '#ffffff'
    ctx.font = font
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    for (let i = 0; i < glyphCount; i++) {
      ctx.fillText(glyphs[i], i * cw + cw * 0.5, ch * 0.54)
    }
  }

  const texture = new THREE.CanvasTexture(canvas)
  texture.minFilter = THREE.NearestFilter
  texture.magFilter = THREE.NearestFilter
  texture.generateMipmaps = false
  texture.needsUpdate = true

  return {texture, glyphCount, ramp: glyphs, cellWidth: cw, cellHeight: ch, dispose: () => texture.dispose()}
}
