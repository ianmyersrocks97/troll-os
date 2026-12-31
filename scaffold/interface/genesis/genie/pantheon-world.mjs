// CPU-only stages share the filters without the 3D or material libraries.
const freeze = Object.freeze
function world(id, lookId, cssFilter, filter = 0) {
  return freeze({id, shaderId: id, name: id.replaceAll('_', ' '), lookId, cssFilter,
    uniforms: freeze({filter, snap: filter === 3 ? 160 : 0})})
}
export const TRACK_A_STYLES = freeze([
  world('cel_ink_outline', 'anime_cel', 'contrast(1.45) saturate(1.5)'),
  world('crt_phosphor', 'crt_phosphor', 'contrast(1.1) saturate(1.4)', 1),
  world('bayer_halftone', 'bayer_halftone', 'grayscale(1) contrast(2.8)', 2),
  world('torn_paper', 'paper_cutout', 'sepia(.65) contrast(1.3)'),
  world('ps1_psx', 'ps1_psx', 'contrast(1.2) saturate(1.25)', 3),
  world('toy_block_voxel', 'toy_bricks', 'saturate(1.9) brightness(1.14)'),
  world('stopmotion_miniature', 'clay', 'sepia(.42) saturate(1.5) blur(.45px)'),
  world('depth_pixelization', 'soft_pixel', 'contrast(1.24) saturate(.75)'),
  world('ascii_matrix', 'ascii', 'grayscale(1) sepia(.8) hue-rotate(90deg)'),
  world('watercolor', 'watercolor', 'brightness(1.25) contrast(.78) saturate(.82)'),
  world('ink_crosshatch', 'crosshatch_ink', 'grayscale(1) contrast(1.6)'),
  world('gouache_oil', 'gouache', 'saturate(1.6) contrast(.94) sepia(.22)'),
  world('multi_gauge_knit', 'knit', 'sepia(.34) contrast(1.12) brightness(1.1)'),
])
const worldMap = new Map(TRACK_A_STYLES.map(a => [a.id, a]))
export const worldStyle = id => worldMap.get(id) ?? null


const bayer = [0,8,2,10, 12,4,14,6, 3,11,1,9, 15,7,13,5]
const quantize = (v, bias) => Math.min(31, Math.floor(v * (31 / 255) + bias)) * (255 / 31)
// A sleeping Home Room can repaint a patch. Keep the Bayer phase in screen coordinates.
export function filterPixels({data, width, height}, filter, left = 0, top = 0, right = width, bottom = height) {
  for (let y = top; y < bottom; y++) {
    const scan = y % 2 ? .72 : 1
    for (let x = left, i = (y * width + left) * 4; x < right; x++, i += 4) {
      const bias = (bayer[(y & 3) * 4 + (x & 3)] + .5) / 16
      if (filter === 1) {
        const l = data[i] * .213 + data[i+1] * .715 + data[i+2] * .072
        data[i] = (.54 * data[i] + l * .12) * scan
        data[i+1] = (data[i+1] + l * .38) * scan
        data[i+2] = (data[i+2] + l * .23) * scan
      } else if (filter === 2) {
        const l = data[i] * .213 + data[i+1] * .715 + data[i+2] * .072
        data[i] = data[i+1] = data[i+2] = l >= bias * 255 ? 255 : 0
      } else if (filter === 3) {
        data[i] = quantize(data[i], bias)
        data[i+1] = quantize(data[i+1], bias)
        data[i+2] = quantize(data[i+2], bias)
      }
    }
  }
}
