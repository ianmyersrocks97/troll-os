import {REALM_ASCII_RAMP, REALM_ASCII_GLYPHS, ASCII_MATERIAL_ROWS} from '../realm-ascii-shader.mjs'

export function realmAsciiSheet(THREE, cw, ch) {
  // Multi-row material symbol atlas: 6 material rows x 16 glyphs (12 density ramp + 4 edge strokes)
  // Supersampled at higher cell resolution so near (1.25x), mid (1.0x), and far (0.68x) depth LODs all render razor-sharp!
  const cellW = Math.max(8, Math.round(cw * 1.4)), cellH = Math.max(12, Math.round(ch * 1.4))
  const SS = 3, w = cellW * SS, h = cellH * SS
  const rows = ASCII_MATERIAL_ROWS
  const N = REALM_ASCII_GLYPHS.length
  const R = rows.length
  const c = document.createElement('canvas'), g = c.getContext('2d', {willReadFrequently: true})
  c.width = w * N; c.height = h * R
  g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height)
  g.fillStyle = '#fff'; g.font = `700 ${Math.round(h * .88)}px Glyph, "JetBrains Mono", monospace`
  g.textAlign = 'center'; g.textBaseline = 'middle'
  for (let r = 0; r < R; r++) {
    const glyphs = rows[r].ramp + rows[r].edges
    for (let i = 0; i < N; i++) {
      g.fillText(glyphs[i] ?? ' ', (i + .5) * w, (r + .53) * h, w * .94)
    }
  }
  const from = g.getImageData(0, 0, c.width, c.height).data
  const data = new Uint8Array(cellW * N * cellH * R)
  for (let r = 0; r < R; r++) {
    for (let i = 0; i < N; i++) {
      for (let y = 0; y < cellH; y++) for (let x = 0; x < cellW; x++) {
        let a = 0
        for (let v = 0; v < SS; v++) for (let u = 0; u < SS; u++) {
          a += from[(((r * cellH + y) * SS + v) * c.width + (i * cellW + x) * SS + u) * 4]
        }
        data[(r * cellH + y) * (cellW * N) + i * cellW + x] = Math.min(255, Math.round(a / (SS * SS) * 1.45))
      }
    }
  }
  const t = new THREE.DataTexture(data, cellW * N, cellH * R, THREE.RedFormat)
  t.unpackAlignment = 1; t.minFilter = THREE.NearestFilter; t.magFilter = THREE.NearestFilter; t.generateMipmaps = false; t.needsUpdate = true
  return {texture: t, count: N, rampCount: REALM_ASCII_RAMP.length, rows: R}
}

// Only recreate the bitmap when the displayed cell size changes.
export function syncRealmAtlas(THREE, u, w, h) {
  const cell = u.uAsciiCell.value
  if (u.tRealmAtlas.value && cell.x === w && cell.y === h) return
  u.tRealmAtlas.value?.dispose()
  u.tRealmAtlas.value = realmAsciiSheet(THREE, w, h).texture
  cell.set(w, h)
}

// One set of default uniforms for the native and portable input paths.
export function pressDefaults(THREE) {
  return {
    uFineSymbols: {value: true},
    tRealmAtlas: {value: null},
    uAsciiCell: {value: new THREE.Vector2(6, 9)},
    uDepthLod: {value: new THREE.Vector2(14.0, 44.0)},
    uBlackThreshold: {value: 0.045},
    uContrast: {value: 1.25},
    uColorQuantize: {value: 12.0},
    uGlyphCount: {value: REALM_ASCII_RAMP.length},
    uAtlasTotal: {value: REALM_ASCII_GLYPHS.length},
    uMaterialRows: {value: ASCII_MATERIAL_ROWS.length},
    uAtmosFog: {value: 0.42},
    uShadowTint: {value: new THREE.Color(0x07060c)},
    uFogColor: {value: new THREE.Color(0x161b33)},
  }
}
