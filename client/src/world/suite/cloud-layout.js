const TAU = 2 * Math.PI
const ATLAS_COLUMNS = 4
const clamp = x => Math.max(0, Math.min(1, x))
const smooth = (a, b, x) => {
  const t = clamp((x - a) / (b - a))
  return t * t * (3 - 2 * t)
}

function randomFrom(seed) {
  return () => ((seed = Math.imul(seed, 1664525) + 1013904223 >>> 0) / 4294967296)
}

function surfaceNoise(x, y, seed) {
  const ix = Math.floor(x), iy = Math.floor(y)
  const s = smooth(0, 1, x - ix), t = smooth(0, 1, y - iy)
  const hash = (a, b) => {
    let h = Math.imul(a, 1597334677) ^ Math.imul(b, 3812015801) ^ Math.imul(seed, 374761393)
    h = Math.imul(h ^ (h >>> 13), 1274126177)
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296
  }
  const lo = hash(ix, iy) * (1 - s) + hash(ix + 1, iy) * s
  const hi = hash(ix, iy + 1) * (1 - s) + hash(ix + 1, iy + 1) * s
  return lo * (1 - t) + hi * t - .5
}

/** All banks share one tiny material atlas fanned around the horizon. */
export function cloudLayout(lean) {
  const random = randomFrom(137)
  const count = lean ? 11 : 15
  const banks = Array.from({length: count}, (_, i) => {
    const bearing = (i + .07) / count * TAU
    const distance = 65 + random() * 29
    const high = i % 6 === 3
    const altitude = i === 0 ? .238 : .15 + random() * .20
    const elevation = high ? altitude + .16 : altitude
    const width = distance * ((high ? .225 : .238) + random() * .13)
    const body = heightForBank(i, high)
    const height = distance * (body + random() * (high ? .028 : .086))
    return {
      x: Math.sin(bearing) * distance, y: distance * elevation, z: -Math.cos(bearing) * distance,
      width, height, depth: distance * ((high ? .042 : .07) + random() * .06),
      seed: random() * 12, variant: i % (lean ? 5 : 8), turn: (random() < .5 ? -1 : 1),
    }
  })
  return banks.sort((a, b) => Math.hypot(b.x, b.y, b.z) - Math.hypot(a.x, a.y, a.z))
}

function heightForBank(i, high) {
  if (high) return .038
  if (i === 0 || i % 4 === 1) return .16
  return .106
}

function lobesOf(variant) {
  const random = randomFrom(619 + variant * 1129)
  const lobes = []
  const peaks = [-.57, -.24, .02, .32, .56, -.39, .39, .09]
  const tower = peaks[variant]
  function lobe(x, y, w, h, d, front) {
    lobes.push([x, y, 1 / (w * w), 1 / (h * h), d, front])
  }
  // The condensation level is nearly flat. The small low deck blends into the towers.
  for (let i = 0; i < 7; i++) {
    const x = (i - 3) * .22 + (random() - .5) * .10
    lobe(x, -.30 + random() * .10, .20 + random() * .17, .25 + random() * .11,
      .37 + random() * .35, (random() - .5) * .42)
  }
  for (let i = 0; i < 10; i++) {
    const x = (i - 4.5) * .151 + (random() - .5) * .14
    const crown = Math.exp(-Math.pow((x - tower) * 2.85, 2))
    const w = .11 + random() * .17, h = .15 + random() * .15 + crown * .19
    const y = -.10 + crown * .37 + (random() - .32) * .28
    lobe(x, y, w, h, .26 + random() * .48, (random() - .44) * .56)
    if (i % 2 === 0) {
      const side = random() < .5 ? -1 : 1
      lobe(x + side * w * .61, y + h * .61, w * .68, h * .53,
        .19 + random() * .26, (random() - .52) * .30)
    }
  }
  return lobes
}

// Average the broad shape of the atlas banks into the shared hull. Its
// normalized vertex colors carry optical thickness, sky occlusion and the
// facing profile. The fragment shader adds detail from the instance's tile.
export function cloudHull(THREE, lean, texture) {
  const geometry = new THREE.PlaneGeometry(2, 2, lean ? 2 : 6, lean ? 2 : 4)
  const points = geometry.getAttribute('position')
  const color = new THREE.Uint8BufferAttribute(new Uint8Array(points.count * 3), 3, true)
  const {data, width, height} = texture.image
  const w = width / ATLAS_COLUMNS, h = height / 2, tiles = lean ? 5 : ATLAS_COLUMNS * 2
  for (let i = 0; i < points.count; i++) {
    const x = points.getX(i), y = points.getY(i)
    const u = Math.round((x + 1) * .5 * (w - 1)), v = Math.round((y + 1) * .5 * (h - 1))
    let thickness = 0, occlusion = 0, profile = 0
    for (let tile = 0; tile < tiles; tile++) {
      const start = (Math.floor(tile / ATLAS_COLUMNS) * h + v) * width + tile % ATLAS_COLUMNS * w + u
      thickness += data[start * 4]
      occlusion += 255 - data[start * 4 + 1]
      profile += data[start * 4 + 2]
    }
    const scale = 1 / (255 * tiles)
    color.setXYZ(i, thickness * scale, occlusion * scale, profile * scale)
    const envelope = Math.max(0, 1 - x*x) * Math.max(0, 1 - y*y)
    points.setZ(i, .37 * envelope + .12 * color.getZ(i))
  }
  geometry.setAttribute('color', color)
  return geometry
}

// Lazy, read-only pixel data. At most 465,920 + 230,400 bytes live with the
// module. Every activation owns a new texture, including after context loss.
const atlases = [null, null]

/** R optical thickness, G overburden/ambient visibility, B front profile, A feathered silhouette. */
function bakeAtlas(lean) {
  const columns = ATLAS_COLUMNS, rows = 2, width = lean ? 100 : 140, height = lean ? 72 : 104
  const atlasWidth = columns * width, atlasHeight = rows * height
  const data = new Uint8Array(atlasWidth * atlasHeight * 4)
  for (let tile = 0; tile < (lean ? 5 : columns * rows); tile++) {
    const lobes = lobesOf(tile)
    const tileX = tile % columns * width
    const tileY = Math.floor(tile / columns) * height
    const seed = tile * 4.63
    const thickness = new Float32Array(width * height)
    const profile = new Float32Array(thickness.length)
    const mask = new Float32Array(thickness.length)
    for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
      const u = (x + .5) * 2 / width - 1, v = (y + .5) * 2 / height - 1
      const px = u * 1.09 + .068 * surfaceNoise(u * 8.3, v * 7.2, tile + 13) + .028 * surfaceNoise(u * 21.7, v * 16.4, tile + 41)
      const py = v * (v > 0 ? 1.22 : 1.04) + .084 * surfaceNoise(u * 7.9, v * 9.1, tile + 3) + .033 * surfaceNoise(u * 19.3, v * 22.9, tile + 27)
      let front = -2, back = 2, extinction = 0, envelope = -1
      for (const [cx, cy, rx2, ry2, radius, dz] of lobes) {
        const dx = px - cx, dy = py - cy
        const rr = 1 - dx * dx * rx2 - dy * dy * ry2
        envelope = Math.max(envelope, rr)
        if (rr <= 0) continue
        const path = Math.sqrt(rr) * radius
        extinction += path * rr * .78
        front = Math.max(front, dz + path)
        back = Math.min(back, dz - path)
      }
      const i = y * width + x
      const deck = smooth(-.625, -.44, v + .034 * Math.sin(u * 13 + seed))
      const border = smooth(.0, .10, 1 - Math.max(Math.abs(u), Math.abs(v)))
      mask[i] = smooth(-.105, .18, envelope) * deck * border
      const span = Math.max(0, front - back)
      thickness[i] = (1 - Math.exp(-extinction * 1.39 - span * .54)) * mask[i]
      profile[i] = clamp((front + .48) * .52) * mask[i]
    }
    for (let x = 0; x < width; x++) {
      let above = 0
      for (let y = height - 1; y >= 0; y--) {
        const i = y * width + x, off = ((tileY + y) * atlasWidth + tileX + x) * 4
        const ambient = Math.exp(-above * .21 - thickness[i] * .25)
        above = above * .925 + thickness[i] * .41
        data[off] = Math.round(thickness[i] * 255)
        data[off + 1] = Math.round(ambient * 255)
        data[off + 2] = Math.round(profile[i] * 255)
        data[off + 3] = Math.round(mask[i] * 255)
      }
    }
  }
  return {data, atlasWidth, atlasHeight}
}

export function cloudAtlas(THREE, lean) {
  const {data, atlasWidth, atlasHeight} = atlases[lean ? 1 : 0] ??= bakeAtlas(lean)
  const texture = new THREE.DataTexture(data, atlasWidth, atlasHeight, THREE.RGBAFormat)
  texture.name = 'Cloud optical thickness and occlusion atlas'
  texture.minFilter = texture.magFilter = THREE.LinearFilter
  texture.needsUpdate = true
  return {texture, texel: new THREE.Vector2(1 / atlasWidth, 1 / atlasHeight)}
}
