// Runtime metadata for the shared surface press and helpers for body motion.
export const BODY_CELL_PX = 8, SKIN_CELL = .64, HAIR_CELL = 1.12

/** Compatibility state for callers of the former global print-mode bindings. */
export const PRINT = {tPrint: {value: null}, uPrintGrid: {value: {x: 1, y: 1, z: 2, w: 0}}, uPrintPx: {value: 400}, uPrintDev: {value: 400}, uPrintTime: {value: 0}, uPrintMode: {value: 1}}
const printModeListeners = new Set()
/** Subscribe to legacy print-mode transitions. */
export function onPrintMode(fn) { printModeListeners.add(fn); return () => printModeListeners.delete(fn) }
/** Updates the legacy print-mode state. The surface press manages its own rendering mode. */
export function setPrintMode(on) {
  const v = on ? 1 : 0
  if (PRINT.uPrintMode.value === v) return
  PRINT.uPrintMode.value = v
  for (const fn of printModeListeners) fn(v)
}
export const printSheetNow = () => sheetNow
let sheetNow = null
export function bindPrint({THREE, sheet}) {
  sheetNow = sheet
  PRINT.tPrint.value = sheet.texture
  PRINT.uPrintGrid.value = new THREE.Vector4(sheet.count, sheet.rows, sheet.rampCount, Math.min(4, sheet.rows - 1))
}

const far = (a, b) => { const la = a[0] + a[1] + a[2] + .06, lb = b[0] + b[1] + b[2] + .06; return Math.hypot(a[0] / la - b[0] / lb, a[1] / la - b[1] / lb, a[2] / la - b[2] / lb) * 2.6 + Math.abs(la - lb) * .16 }
const middle = list => [0, 1, 2].map(k => list.map(c => c[k]).sort((a, b) => a - b)[list.length >> 1])

/**
 * What each vertex is made of: [hair 0..1, skin 0..1] per vertex; the rest is robe, leather, fur trim.
 * position: resting body, y up, facing +z. colourAt(i) -> [r, g, b] 0..1. headAt(i) -> 0..1 how much it follows the head.
 */
export function bodyParts({position, colourAt, headAt, mouth}) {
  const n = position.length / 3, part = new Float32Array(n * 2), at = i => [position[i * 3], position[i * 3 + 1], position[i * 3 + 2]]
  // Skin is whatever colour lies beside and above the mouth: cheeks and nose, never the beard below it.
  const cheeks = []
  for (let i = 0; i < n; i++) { const [x, y, z] = at(i); if (Math.abs(x - mouth[0]) < .055 && y > mouth[1] + .02 && y < mouth[1] + .085 && z > mouth[2] - .05) cheeks.push(colourAt(i)) }
  if (!cheeks.length) return part
  const skin = middle(cheeks), away = Float32Array.from({length: n}, (_, i) => far(colourAt(i), skin))
  // A chin of another colour than the cheeks is a beard, all of it, however patchy it is painted.
  const chin = []
  for (let i = 0; i < n; i++) { const [x, y, z] = at(i); if (Math.abs(x - mouth[0]) < .05 && y < mouth[1] - .025 && y > mouth[1] - .13 && z > mouth[2] - .06) chin.push(colourAt(i)) }
  const bearded = chin.length > 3 && far(middle(chin), skin) > .13
  // The robe is the commonest colour below the shoulders that is not skin: a hat or hood of that colour is not hair.
  const bins = new Map()
  for (let i = 0; i < n; i++) if (position[i * 3 + 1] < mouth[1] - .3 && away[i] > .3) { const c = colourAt(i), k = c.map(v => Math.round(v * 7)).join(); const b = bins.get(k) ?? []; b.push(c); bins.set(k, b) }
  const robe = [...bins.values()].sort((a, b) => b.length - a.length)[0], cloth = robe && middle(robe)
  for (let i = 0; i < n; i++) {
    const [x, y, z] = at(i), c = colourAt(i), face = Math.hypot(x - mouth[0], (y - mouth[1] - .055) * .8, z - mouth[2]) < .075 && y > mouth[1] + .012
    const gold = c[0] > .5 && c[1] > .42 && c[2] < c[0] * .62
    const hairy = headAt(i) > .25 || (y > mouth[1] - .32 && Math.hypot(x - mouth[0], z - mouth[2]) < .2)
    const beard = bearded && !face && y < mouth[1] + .012 && y > mouth[1] - .3 && Math.abs(x - mouth[0]) < .11 && z > mouth[2] - .11
    const flesh = beard && away[i] > .07 ? 0 : Math.min(1, Math.max(0, ((hairy ? .2 : .25) - away[i]) / .1))
    part[i * 2 + 1] = face ? 1 : flesh
    if (hairy && !face && !gold && !(cloth && far(c, cloth) < .2)) part[i * 2] = 1 - flesh
  }
  return part
}

/**
 * Registers the existing lit material with the shared surface press.
 * Imported material and geometry callbacks keep their original shader behavior.
 */
export function printBody(m, {skin = 0} = {}) {
  if (!m || m.transparent || !m.isMeshStandardMaterial) return m
  m.userData.asciiMaterialKind ??= 'character'
  if (m.userData.asciiMaterialKind === 'character') {
    m.userData.surface ??= skin >= .5 ? 'Short Sleek Animal Coat' : 'Burlap / Sackcloth'
  }
  return m
}

/** How hard hair and robe are shaken: follows a bone, rises at once and dies away. */
export function createStir() {
  let x = 0, y = 0, z = 0, speed = 0, level = 0, first = true
  return (nx, ny, nz, dt) => {
    const d = Math.hypot(nx - x, ny - y, nz - z); x = nx; y = ny; z = nz
    if (first || !(dt > 0) || d > .6) { first = false; return level }
    const now = d / dt, jolt = Math.abs(now - speed); speed += (now - speed) * Math.min(1, dt * 12)
    const want = Math.min(1, Math.max(0, now - .25) * .16 + jolt * .1)
    return level += (want - level) * Math.min(1, dt * (want > level ? 14 : 1.8))
  }
}

/** Keeps authored maps and face / hand details clean while tagging untextured garments. */
export function printPack(THREE, root) {
  root.traverse(mesh => {
    if (!mesh.isMesh) return
    const protectedPart = mesh.userData.item || /face|mouth|teeth|eyelash|iris|hand/i.test(mesh.name)
    if (protectedPart) mesh.userData.preserveTexture = true
    for (const material of [mesh.material].flat()) printBody(material)
  })
  return {value: new THREE.Vector3()}
}
