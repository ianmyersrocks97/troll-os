/**
 * Offline pictures of the guides.
 *   node scaffold/interface/genesis/spatial/bake-pack-art.mjs [--poses]      (local Chrome, no network)
 * --poses takes only the 2.5D poses whose 3D pack has changed; the boards and their originals are not needed.
 * All 2.5D poses are photographs of the guides' own 3D packs. The first six guides' boards are made elsewhere;
 * the others' two boards are copied as they are, except Loki's.
 * Loki's boards are on hold for redesign (a horned helmet, another studio's look), so his expression sheet is
 * photographed from his own 3D design, and panel 1 of his scenes, the helmet, becomes his prism dagger.
 */
import {createHash} from 'node:crypto'
import {readFile, writeFile, mkdtemp, rm} from 'node:fs/promises'
import {createRequire} from 'node:module'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRoot, pinnedThree} from './bake-guide.mjs'
import {GUIDES} from './boards.mjs'
import {RELIEF_LAYOUT} from './relief-pack.mjs'
import lock from './pack-lock.json' with {type: 'json'}

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex')
const near = path => new URL(path, import.meta.url)
const refs = '../../../../assets/pantheon_refs/'
const reliefPath = near('./relief-sprites/inventory.json'), relief = JSON.parse(await readFile(reliefPath, 'utf8'))
const posesOnly = process.argv.includes('--poses'), packOf = id => lock.packs[id + '.glb'].sha256
const gods = GUIDES.map(g => g.id).filter(id => !posesOnly || relief.files[id]?.pack !== packOf(id))
if (!gods.length) { console.log('Every pose is from the current pack'); process.exit() }
const copied = posesOnly ? [] : gods.filter(id => !['poseidon', 'daedalus', 'hermes', 'athena', 'hephaestus', 'apollo'].includes(id))

async function photograph({three, loader, packer, layout, packs, scenes}) {
  const THREE = await import(three), {GLTFLoader} = await import(loader), {loadGuidePack} = await import(packer)
  const renderer = new THREE.WebGLRenderer({alpha: true, antialias: true, preserveDrawingBuffer: true})
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  const scene = new THREE.Scene(), stage = new THREE.Group()
  const lamp = (color, power, ...at) => { const l = new THREE.DirectionalLight(color, power); l.position.set(...at); return l }
  scene.add(stage, new THREE.HemisphereLight(0xf5dbff, 0x433361, 1.6), lamp(0xffdfbd, 3.1, -3.4, 5.1, 5.6), lamp(0xccdbff, 1, 3.1, 2.5, 5.1), lamp(0xaa8dff, 3.2, 2, 4.7, -3.2))
  const camera = new THREE.PerspectiveCamera(28, 1, .1, 40)
  const shoot = (w, h, distance, middle) => {
    renderer.setSize(w, h, false)
    camera.aspect = w / h; camera.updateProjectionMatrix()
    camera.position.set(.27, middle + .5, distance); camera.lookAt(0, middle, 0)
    renderer.render(scene, camera)
    return renderer.domElement
  }
  const paper = (w, h) => {
    const canvas = document.createElement('canvas')
    canvas.width = w; canvas.height = h
    const c = canvas.getContext('2d', {alpha: false, willReadFrequently: true})
    c.fillRect(0, 0, w, h)
    return c
  }
  // Every picture must hold a whole figure: enough of it, none of it cut off at an edge.
  const whole = (c, x, y, w, h, what) => {
    const {data} = c.getImageData(x, y, w, h)
    let ink = 0, cut = 0
    for (let i = 0; i < w * h; i++) if (Math.max(data[i * 4], data[i * 4 + 1], data[i * 4 + 2]) > 24) {
      ink++
      if (i % w === 0 || i % w === w - 1 || i < w || i >= w * (h - 1)) cut++
    }
    if (ink < w * h * .06 || cut) throw Error(`Bad framing: ${what}, ${ink} lit, ${cut} on the edge`)
  }
  const out = {}
  for (const [god, bytes] of Object.entries(packs)) {
    const guide = await loadGuidePack(THREE, GLTFLoader, Uint8Array.fromBase64(bytes).buffer)
    stage.add(guide.root)
    const {width, height, columns, rows, poses} = layout, atlas = paper(width * columns, height * rows)
    const album = distance => {
      atlas.fillRect(0, 0, width * columns, height * rows)
      for (let i = 0; i < poses; i++) {
        guide.pose(i, 9)
        const x = i % columns * width, y = Math.floor(i / columns) * height
        atlas.drawImage(shoot(width, height, distance, 2.35), x, y)
        whole(atlas, x, y, width, height, god + ' ' + i)
      }
    }
    // One distance for all of a god's poses. The widest gods need the camera a step or two further back.
    try { album(10.6) } catch { try { album(11.7) } catch { album(12.8) } }
    out[god + '.webp'] = atlas.canvas.toDataURL('image/webp', .93).split(',')[1]
    if (god === 'loki' && scenes) {
      const sheet = paper(1280, 720)
      for (let i = 0; i < 10; i++) {
        guide.pose(i + 1, 9)
        const x = i % 5 * 256, y = i < 5 ? 2 : 362
        sheet.drawImage(shoot(256, 356, 9.8, 2.3), x, y)
        whole(sheet, x, y, 256, 356, 'loki board ' + i)
      }
      out['loki_emotions.jpg'] = sheet.canvas.toDataURL('image/jpeg', .92).split(',')[1]
      const board = new Image()
      board.src = 'data:image/jpeg;base64,' + scenes
      await board.decode()
      const c = paper(1280, 720)
      c.drawImage(board, 0, 0)
      // Panel 1: its own colonnade, mirrored over the table and the helmet, then the dagger hanging in the gap.
      const [top, tall] = [42, 142]
      c.save(); c.translate(428, 0); c.scale(-1, 1); c.drawImage(board, 428, top, 206, tall, 0, top, 206, tall); c.restore()
      c.fillRect(20, 46, 168, 24)                             // and its caption
      const prism = guide.root.getObjectByName('Prism')
      prism.updateWorldMatrix(true, false)
      const alone = prism.clone(); alone.position.set(0, -.225 * 7, 0); alone.quaternion.identity(); alone.scale.setScalar(7)
      stage.remove(guide.root); stage.add(alone)
      const glow = c.createRadialGradient(325, 114, 4, 325, 114, 96)
      glow.addColorStop(0, '#9a6cff88'); glow.addColorStop(1, '#9a6cff00')
      c.fillStyle = glow; c.fillRect(222, top, 206, tall)
      camera.up.set(.42, .91, 0)
      c.drawImage(shoot(206, tall, 7.6, 0), 222, top)
      camera.up.set(0, 1, 0)
      stage.remove(alone)
      out['loki_scenes.jpg'] = c.canvas.toDataURL('image/jpeg', .92).split(',')[1]
    }
    guide.dispose()
  }
  renderer.dispose()
  return out
}

await pinnedThree()
const {chromium} = createRequire(resolve(cityRoot, 'package.json'))('playwright')
const three = join(cityRoot, 'node_modules/three')
const folder = await mkdtemp(join(tmpdir(), 'pack-art-'))
let art
const browser = await chromium.launch({channel: 'chrome', args: ['--allow-file-access-from-files', '--disable-background-networking', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']})
try {
  const page = await (await browser.newContext({offline: true})).newPage()
  const blank = join(folder, 'bake.html')
  await writeFile(blank, `<!doctype html><script type="importmap">${JSON.stringify({imports: {three: pathToFileURL(join(three, 'build/three.module.js')).href}})}</script>`)
  await page.goto(pathToFileURL(blank).href)
  const packs = {}
  for (const god of gods) packs[god] = (await readFile(near(god + '.glb'))).toString('base64')
  art = await page.evaluate(photograph, {three: 'three', loader: pathToFileURL(join(three, 'examples/jsm/loaders/GLTFLoader.js')).href,
    packer: near('./pack.mjs').href, layout: RELIEF_LAYOUT, packs, scenes: posesOnly ? null : (await readFile(near(refs + 'loki/board_scenes.jpg'))).toString('base64')})
} finally {
  await browser.close()
  await rm(folder, {recursive: true})
}
const files = Object.fromEntries(Object.entries(art).map(([name, text]) => [name, Buffer.from(text, 'base64')]))
for (const god of copied) for (const group of ['emotions', 'scenes'])
  files[`${god}_${group}.jpg`] ??= await readFile(near(`${refs}${god}/board_${group}.jpg`))

const boardsPath = near('./boards/inventory.json')
const boards = JSON.parse(await readFile(boardsPath, 'utf8'))
delete relief.sourceSha256
for (const god of gods) {
  const bytes = files[god + '.webp']
  relief.files[god] = {bytes: bytes.length, sha256: sha256(bytes), pack: packOf(god)}
  await writeFile(near(`./relief-sprites/${god}.webp`), bytes)
  if (copied.includes(god)) for (const group of ['emotions', 'scenes']) {
    const data = files[`${god}_${group}.jpg`], source = boards.find(r => r.god === god && r.group === group && !r.source.startsWith('bake-pack-art'))
    await writeFile(near(`./boards/${god}_${group}.jpg`), data)
    if (god !== 'loki') {
      if (source.sha256 !== sha256(data)) throw Error(`Not the inventoried board: ${god} ${group}`)
      source.usage = 'local launch'
      continue
    }
    const row = {god, group, width: 1280, height: 720, bytes: data.length, sha256: sha256(data), source: `bake-pack-art.mjs/${god}_${group}.jpg`, usage: 'local launch'}
    const old = boards.findIndex(r => r.source === row.source)
    if (old < 0) boards.splice(boards.indexOf(source) + 1, 0, row)
    else boards[old] = row
  }
}
await writeFile(reliefPath, JSON.stringify(relief, null, 2) + '\n')
await writeFile(boardsPath, JSON.stringify(boards, null, 2) + '\n')
console.log(Object.entries(files).map(([name, b]) => name + ' ' + b.length).join('\n'))
