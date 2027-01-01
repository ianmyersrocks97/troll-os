// Builds WorldTree.local.html: one file, nothing fetched. Same pinned inputs as the arena.
//   CITY_ROOT=D:/hive-work/city-pin-b42edd3 node client/build.mjs [--check]
import {createHash} from 'node:crypto'
import {existsSync, readdirSync, readFileSync, writeFileSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../scaffold/interface/grid05a/build.mjs'
import {FONT, bundle, godPacks, handTracking, licences, root, template, titanPack, verified} from '../scaffold/interface/genesis/arena/build-arena.mjs'
import {threePlugin} from '../scaffold/interface/genesis/spatial/build-art.mjs'
import {GODS} from '../scaffold/interface/genesis/arena/roster.mjs'
import {TITANS} from '../scaffold/interface/genesis/arena/clips.mjs'
import {LBF_TEXTURES} from '../scaffold/interface/genesis/arena/materials/lbf-shader-pack.mjs'
import rigs from './src/world/sandbox/actor-rigs.json' with {type: 'json'}
import life from './src/world/sandbox/life-lock.json' with {type: 'json'}
import walkers from './src/world/sandbox/walker-lock.json' with {type: 'json'}
import boardInventory from '../scaffold/interface/genesis/spatial/boards/inventory.json' with {type: 'json'}

const here = import.meta.dirname, target = join(here, 'WorldTree.local.html'), text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')
const genesis = resolve(here, '..', 'scaffold', 'interface', 'genesis').replaceAll('\\', '/')
const arenaDir = resolve(genesis, 'arena').replaceAll('\\', '/')
const hauntRepoRoot = resolve(process.env.HAUNT_REPO_ROOT || 'C:/AR-Party-Horror').replaceAll('\\', '/')
const hauntNativeRoot = resolve(process.env.HAUNT_NATIVE_ROOT || 'C:/haunt-work/native-urp').replaceAll('\\', '/')
const hauntBadgeRoot = resolve(process.env.HAUNT_BADGE_ROOT || 'D:/Repos/haunt-badge').replaceAll('\\', '/')
const hauntMinotaurDir = resolve(hauntRepoRoot, 'gameplay-dev/minotaur').replaceAll('\\', '/')
const hauntSandboxDir = resolve(hauntRepoRoot, 'gameplay-dev/minotaur-scene/sandbox').replaceAll('\\', '/')
const hauntUnityResDir = resolve(hauntNativeRoot, 'phone/Assets/Resources').replaceAll('\\', '/')
const hauntBadgeSiteDir = resolve(hauntBadgeRoot, 'site').replaceAll('\\', '/')
const boardsDir = join(here, '..', 'scaffold', 'interface', 'genesis', 'spatial', 'boards')
const coachAssetsDir = process.env.COACH_ASSETS || 'D:/Repos/coach-app/arcade/hold/assets'
const PIXEL_CRITTERS = [
  ['bear', 'bear/Bear/Bear_Run.png'],
  ['boar', 'boar/Boar/Boar_Run.png'],
  ['deer', 'deer/Deer/Deer_Run.png'],
  ['fox', 'fox/Fox/Fox_Run.png'],
  ['rabbit', 'rabbit/Rabbit/Rabbit_Run.png'],
  ['wolf', 'wolf/Wolf/Wolf_Run.png'],
]
function critterPacks() {
  return PIXEL_CRITTERS.flatMap(([id, rel]) => {
    const file = join(coachAssetsDir, rel)
    return existsSync(file) ? [template(`critter-${id}`, readFileSync(file))] : []
  })
}
// Embed the 24 SHA-256-verified character scene boards (only 'local launch' rows; preserves Loki's hold).
function sceneBoards() {
  return GODS.map(god => {
    const records = boardInventory.filter(row => row.god === god && row.group === 'scenes' && row.usage === 'local launch')
    if (records.length !== 1) throw Error(`Missing or duplicate local launch scene board for ${god}`)
    const row = records[0]
    const bytes = verified(join(boardsDir, `${god}_scenes.jpg`), row.sha256)
    if (bytes.length > 750000 || bytes.length !== row.bytes || bytes.readUInt16BE() !== 0xffd8) {
      throw Error(`Malformed scene board for ${god}`)
    }
    return template(`relief-${god}-scenes`, bytes)
  })
}
// Coaches, enemies and adverts of the seven biomes.
const bodiesDir = join(here, '..', 'scaffold/interface/genesis/arena/bodies'), adsDir = join(here, 'src/world/sandbox/ads')
function actorWeights() {
  for (const [key, rig] of Object.entries(rigs.rigs)) {
    const file = key.startsWith('titan-') ? join(bodiesDir,'../monsters',key.slice(6)+'.glb') : join(bodiesDir,key+'.glb')
    verified(file,rig.sha256)
  }
  return template('actor-weights',verified(join(here,'src/world/sandbox/actor-weights.bin'),rigs.sha256))
}
const biomeLife = () => [actorWeights(),template('hands-license', readFileSync(join(bodiesDir, 'player-hands-LICENSE.txt'), 'utf8').replaceAll('\r', '')), ...Object.entries(life.bodies).map(([id, hash]) => template(id, verified(join(bodiesDir, id + '.glb'), hash))), ...Object.entries(life.ads).map(([id, hash]) => template('ad-' + id, verified(join(adsDir, id + '.jpg'), hash)))]
// Gods who only walk in the city of their advert: no seat at the tree, no role. Made by the hive (pipelines/pantheon_3d/make_god.py).
const walkerPacks = () => Object.entries(walkers.packs).map(([file, pin]) => template('god-' + pin.god, verified(join(here, 'src/world/sandbox/walkers', file), pin.sha256)))
const lbfDir = join(here, '..', 'scaffold/interface/genesis/arena/materials')
const lbfAssets = () => [
  template('lbf-materials-license', readFileSync(join(lbfDir, 'NOTICE.md'), 'utf8').replaceAll('\r', '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')),
  ...Object.entries(LBF_TEXTURES).map(([rel, meta]) => template(meta.id, verified(join(lbfDir, rel), meta.sha256))),
]
// The head model is not part of the arena's pins. It goes in only as exactly the file named in face-lock.json; until then Z and X lean.
function goreAssets() {
  const path='src/world/suite/optional/'
  const lock=JSON.parse(text(path+'gore-lock.json'))
  const notice=text(path+'gore-licenses.txt')
  if(createHash('sha256').update(notice).digest('hex')!==lock.notice) throw Error('Verify the gore package notices')
  return [template('optional-gore',verified(join(here,path,'gore-runtime.js.gz'),lock.runtime)),
    template('gore-licenses',notice.replaceAll('&','&amp;').replaceAll('<','&lt;'))]
}
function faceModel() {
  const {sha256} = JSON.parse(text('face-lock.json')), path = process.env.HX_FACE || join(here, 'models', 'face_landmarker.task')
  if (!sha256 || !existsSync(path)) { console.log('No head model: leaning is on Z and X'); return '' }
  return template('mp-face', verified(path, sha256))
}
// Embed the exact Horror Haunt ID card art, foil maps, portrait/character photos, thumbs, and all 30 carabiners.
// Stored as base64 <template> nodes so zero network fetches occur under the strict CSP.
function hauntBadgeAssets() {
  const out = []
  // Blank official Executive Haunt Credentials card templates used by BadgePrint.cs
  // (fall back to haunt-badge/site only if a Unity Badge asset is absent).
  const cardTemplates = ['front.jpg', 'back.jpg', 'front-foil.jpg', 'back-foil.jpg']
  for (const name of cardTemplates) {
    const unityFile = join(hauntUnityResDir, 'Badge', name)
    const fallbackFile = join(hauntBadgeSiteDir, name)
    const file = existsSync(unityFile) ? unityFile : fallbackFile
    if (!existsSync(file)) throw Error(`Missing haunt badge template: ${name}`)
    const id = 'haunt-badge-' + name.replace('.', '-')
    out.push(template(id, readFileSync(file)))
  }
  const photos = ['portrait.jpg', 'character.jpg']
  for (const name of photos) {
    const file = join(hauntBadgeSiteDir, name)
    if (!existsSync(file)) throw Error(`Missing haunt-badge asset: ${file}`)
    const id = 'haunt-badge-' + name.replace('.', '-')
    out.push(template(id, readFileSync(file)))
  }
  const extraUnityAssets = [
    ['haunt-badge-mask-hair', 'Badge/mask-hair.png'],
    ['haunt-badge-mask-head', 'Badge/mask-head.png'],
    ['haunt-badge-mask-skin', 'Badge/mask-skin.png'],
    ['haunt-badge-roboto-regular', 'Badge/Roboto-Regular.ttf'],
    ['haunt-badge-roboto-bold', 'Badge/Roboto-Bold.ttf'],
    ['haunt-badge-form-ring', 'Form/ring.png'],
    ['haunt-badge-form-handwriting', 'Form/Handwriting.ttf'],
  ]
  for (const [id, rel] of extraUnityAssets) {
    const file = join(hauntUnityResDir, rel)
    if (existsSync(file)) out.push(template(id, readFileSync(file)))
  }
  const clipsDir = join(hauntBadgeSiteDir, 'clips')
  if (!existsSync(clipsDir)) throw Error(`Missing haunt-badge clips dir: ${clipsDir}`)
  const thumbs = join(clipsDir, 'thumbs.png')
  if (existsSync(thumbs)) out.push(template('haunt-badge-clips-thumbs', readFileSync(thumbs)))
  const entries = readdirSync(clipsDir).sort()
  for (const name of entries) {
    const m = /^(\d{2}[ab]?)\.(jpg|json)$/.exec(name)
    if (!m) continue
    const [, stem, ext] = m
    const file = join(clipsDir, name)
    if (ext === 'jpg') {
      out.push(template(`haunt-badge-clip-${stem}-jpg`, readFileSync(file)))
    } else {
      const parsed = JSON.parse(readFileSync(file, 'utf8'))
      if (typeof parsed?.glb !== 'string') throw Error(`Malformed clip JSON: ${file}`)
      out.push(template(`haunt-badge-clip-${stem}-glb`, Buffer.from(parsed.glb, 'base64')))
    }
  }
  return out
}
// Virtual module exporting only the needed roster names/IDs from full-roster.json (no 22k lines of prose).
function hauntRosterMetaPlugin() {
  const id = 'virtual:haunt-roster-meta'
  const resolved = '\0' + id
  return {
    name: 'haunt-roster-meta',
    resolveId(source) { return source === id ? resolved : null },
    load(source) {
      if (source !== resolved) return null
      const file = join(hauntSandboxDir, 'content', 'full-roster.json')
      const raw = JSON.parse(readFileSync(file, 'utf8'))
      const meta = {
        version: raw.version,
        headlineCount: raw.headlineCount,
        beliefs: (raw.beliefs || []).map(({id: bid, name}) => ({id: bid, name})),
        professions: (raw.professions || []).map(({id: pid, name}) => ({id: pid, name})),
        itemCount: (raw.items || []).length,
      }
      return `export default ${JSON.stringify(meta)};`
    },
  }
}
// Embed all 12 real MonsterBody triplanar skin textures from Unity Resources/Monsters/.
const HAUNT_SKIN_NAMES = ['bandage', 'char', 'chitin', 'cloth', 'dead', 'flesh', 'fur', 'rust', 'scales', 'slime', 'smoke', 'stone']
function hauntMonsterSkins() {
  const out = []
  for (const name of HAUNT_SKIN_NAMES) {
    const file = join(hauntUnityResDir, 'Monsters', `skin-${name}.jpg`)
    if (existsSync(file)) out.push(template(`haunt-skin-${name}`, readFileSync(file)))
  }
  return out
}
// Embed official pre-rendered CardRig character layers from host/assets/cards/ (26 belief sheets + 105 profession overlays + cards.json).
function hauntCardLayers() {
  const cardsDir = join(hauntRepoRoot, 'host', 'assets', 'cards')
  if (!existsSync(cardsDir)) return []
  const out = []
  const fitFile = join(cardsDir, 'cards.json')
  if (existsSync(fitFile)) out.push(template('haunt-cards-fit-json', readFileSync(fitFile)))
  for (let b = 1; b <= 26; b++) {
    const f = join(cardsDir, `belief-${b}.webp`)
    if (existsSync(f)) out.push(template(`haunt-card-belief-${b}`, readFileSync(f)))
  }
  for (let p = 1; p <= 105; p++) {
    const f = join(cardsDir, `profession-${p}.webp`)
    if (existsSync(f)) out.push(template(`haunt-card-prof-${p}`, readFileSync(f)))
  }
  return out
}
// Embed all 12 real 3D Unity hair meshes, all 25 refitted Dec 23 Unity hats/helmets, all 67 real Unity
// head meshes (for exact depth occlusion + 15 hairTone green masks), and per-head fit metrics from things.json.
const HAUNT_HAIR_SLUGS = [
  'hair-short01', 'hair-short02', 'hair-short03', 'hair-short04',
  'hair-afro01', 'hair-bob01', 'hair-bob02', 'hair-ponytail01',
  'hair-braid01', 'hair-long01', 'hair-locs', 'hair-mohawk',
]
// Exact 25 hat/helmet professions where Unity PlayerCard.cs:153-155 cuts head/hair inside headgear
const HAUNT_HAT_CUT_PROFS = [
  11, 18, 19, 21, 28, 33, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45,
  54, 55, 73, 84, 87, 93, 97, 104,
]
function packGlb({positions, normals = null, uvs = null, indices}) {
  const posArr = new Float32Array(positions)
  const vCount = posArr.length / 3
  const useU32 = vCount > 65535
  const idxArr = useU32 ? new Uint32Array(indices) : new Uint16Array(indices)
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity]
  for (let i = 0; i < posArr.length; i += 3) {
    for (let k = 0; k < 3; k++) {
      const v = posArr[i + k]
      if (v < min[k]) min[k] = v
      if (v > max[k]) max[k] = v
    }
  }
  const parts = []
  let offset = 0
  const append = (typed) => {
    const raw = Buffer.from(typed.buffer, typed.byteOffset, typed.byteLength)
    const pad = (4 - (raw.length % 4)) % 4
    const start = offset
    parts.push(raw)
    if (pad) parts.push(Buffer.alloc(pad))
    offset += raw.length + pad
    return {byteOffset: start, byteLength: raw.length}
  }
  const attributes = {}
  const accessors = []
  const bufferViews = []
  const pushAttr = (semantic, arr, type, count, extra = {}) => {
    const bv = append(arr)
    const idx = bufferViews.length
    bufferViews.push({buffer: 0, byteOffset: bv.byteOffset, byteLength: bv.byteLength, target: 34962})
    accessors.push({bufferView: idx, componentType: 5126, count, type, ...extra})
    attributes[semantic] = idx
  }
  pushAttr('POSITION', posArr, 'VEC3', vCount, {min, max})
  if (normals) pushAttr('NORMAL', new Float32Array(normals), 'VEC3', vCount)
  if (uvs) pushAttr('TEXCOORD_0', new Float32Array(uvs), 'VEC2', vCount)
  const bvIdx = append(idxArr)
  const idxBvPos = bufferViews.length
  bufferViews.push({buffer: 0, byteOffset: bvIdx.byteOffset, byteLength: bvIdx.byteLength, target: 34963})
  accessors.push({bufferView: idxBvPos, componentType: useU32 ? 5125 : 5123, count: idxArr.length, type: 'SCALAR'})
  const binBuf = Buffer.concat(parts)
  const gltf = {
    asset: {version: '2.0', generator: 'hx-haunt-hair-packer'},
    scene: 0,
    scenes: [{nodes: [0]}],
    nodes: [{mesh: 0}],
    meshes: [{primitives: [{attributes, indices: idxBvPos, mode: 4}]}],
    accessors,
    bufferViews,
    buffers: [{byteLength: binBuf.length}],
  }
  const jsonRaw = Buffer.from(JSON.stringify(gltf), 'utf8')
  const jsonPad = (4 - (jsonRaw.length % 4)) % 4
  const jsonBuf = jsonPad ? Buffer.concat([jsonRaw, Buffer.alloc(jsonPad, 0x20)]) : jsonRaw
  const totalLen = 12 + 8 + jsonBuf.length + 8 + binBuf.length
  const out = Buffer.alloc(totalLen)
  out.writeUInt32LE(0x46546c67, 0)
  out.writeUInt32LE(2, 4)
  out.writeUInt32LE(totalLen, 8)
  out.writeUInt32LE(jsonBuf.length, 12)
  out.writeUInt32LE(0x4e4f534a, 16)
  jsonBuf.copy(out, 20)
  const binHeaderOff = 20 + jsonBuf.length
  out.writeUInt32LE(binBuf.length, binHeaderOff)
  out.writeUInt32LE(0x004e4942, binHeaderOff + 4)
  binBuf.copy(out, binHeaderOff + 8)
  return out
}
function extractFbxMeshData(THREE, loader, fbxFile, {needNorm = true, needUv = true} = {}) {
  const buf = readFileSync(fbxFile)
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength)
  const grp = loader.parse(ab, '')
  grp.updateMatrixWorld(true)
  const v = new THREE.Vector3()
  const n = new THREE.Vector3()
  const nMat = new THREE.Matrix3()
  const positions = []
  const normals = needNorm ? [] : null
  const uvs = needUv ? [] : null
  const indices = []
  const vertMap = new Map()
  const pushVert = (px, py, pz, nx, ny, nz, u, tv) => {
    let key = `${Math.round(px * 1e4)},${Math.round(py * 1e4)},${Math.round(pz * 1e4)}`
    if (needNorm) key += `,${Math.round(nx * 1e3)},${Math.round(ny * 1e3)},${Math.round(nz * 1e3)}`
    if (needUv) key += `,${Math.round(u * 1e4)},${Math.round(tv * 1e4)}`
    const hit = vertMap.get(key)
    if (hit !== undefined) return hit
    const idx = positions.length / 3
    positions.push(px, py, pz)
    if (normals) normals.push(nx, ny, nz)
    if (uvs) uvs.push(u, tv)
    vertMap.set(key, idx)
    return idx
  }
  grp.traverse(obj => {
    if (!obj.isMesh || !obj.geometry?.attributes?.position) return
    const geo = obj.geometry
    const posAttr = geo.attributes.position
    const normAttr = geo.attributes.normal
    const uvAttr = geo.attributes.uv
    if (needNorm) nMat.getNormalMatrix(obj.matrixWorld)
    const count = geo.index ? geo.index.count : posAttr.count
    for (let k = 0; k < count; k++) {
      const vi = geo.index ? geo.index.getX(k) : k
      v.fromBufferAttribute(posAttr, vi).applyMatrix4(obj.matrixWorld)
      if (needNorm) {
        if (normAttr) n.fromBufferAttribute(normAttr, vi).applyMatrix3(nMat).normalize()
        else n.set(0, 1, 0)
      }
      // Constant (0,0) UVs when FBX has no UV attribute (hair-locs) to match Unity single-texel smooth sampling
      const u = (needUv && uvAttr) ? uvAttr.getX(vi) : 0
      const tv = (needUv && uvAttr) ? uvAttr.getY(vi) : 0
      indices.push(pushVert(v.x, v.y, v.z, n.x, n.y, n.z, u, tv))
    }
  })
  return {positions, normals, uvs, indices}
}
async function hauntHairAssets() {
  const thingsDir = join(hauntUnityResDir, 'Things')
  const thingsFile = join(thingsDir, 'things.json')
  if (!existsSync(thingsFile)) throw Error(`Missing haunt things.json: ${thingsFile}`)
  const things = JSON.parse(readFileSync(thingsFile, 'utf8'))
  const fitMap = new Map((things.fit || []).map(f => [f.slug, f]))
  const heads = (things.heads || []).map(slug => {
    const f = fitMap.get(slug) || {}
    return {
      slug,
      crown: f.crown, wide: f.wide, deepF: f.deepF, deepB: f.deepB,
      eye: f.eye, chin: f.chin, w: f.w, front: f.front, back: f.back,
      lo: f.lo, cz: f.cz, tone: f.tone, hairTone: f.hairTone,
    }
  })
  const threeDir = join(root, 'node_modules', 'three')
  const THREE = await import(pathToFileURL(join(threeDir, 'build', 'three.module.js')).href)
  const {FBXLoader} = await import(pathToFileURL(join(threeDir, 'examples', 'jsm', 'loaders', 'FBXLoader.js')).href)
  const loader = new FBXLoader()
  const out = []
  const hats = {}

  // 12 real 3D hair meshes + unmodified painted strand textures
  for (const slug of HAUNT_HAIR_SLUGS) {
    const fbxFile = join(thingsDir, `${slug}.fbx`)
    const skinFile = join(thingsDir, `${slug}-skin.png`)
    if (!existsSync(fbxFile)) throw Error(`Missing haunt hair FBX: ${fbxFile}`)
    if (!existsSync(skinFile)) throw Error(`Missing haunt hair skin: ${skinFile}`)
    out.push(template(`haunt-hair-${slug}-glb`, packGlb(extractFbxMeshData(THREE, loader, fbxFile, {needNorm: true, needUv: true}))))
    out.push(template(`haunt-hair-${slug}-skin`, readFileSync(skinFile)))
  }

  // 25 refitted Dec 23 Unity hats/helmets + unmodified skin textures
  for (const pNum of HAUNT_HAT_CUT_PROFS) {
    const entry = things.professions?.[pNum - 1]
    if (!entry?.slug) throw Error(`Missing profession entry for hat P${pNum}`)
    const slug = entry.slug
    const fbxFile = join(thingsDir, `${slug}.fbx`)
    const jpgFile = join(thingsDir, `${slug}-skin.jpg`)
    const pngFile = join(thingsDir, `${slug}-skin.png`)
    const isJpg = existsSync(jpgFile)
    const skinFile = isJpg ? jpgFile : pngFile
    if (!existsSync(fbxFile)) throw Error(`Missing haunt hat FBX: ${fbxFile}`)
    if (!existsSync(skinFile)) throw Error(`Missing haunt hat skin: ${skinFile}`)
    out.push(template(`haunt-hat-${pNum}-glb`, packGlb(extractFbxMeshData(THREE, loader, fbxFile, {needNorm: true, needUv: true}))))
    out.push(template(`haunt-hat-${pNum}-skin`, readFileSync(skinFile)))
    hats[pNum] = {slug, isHelmet: pNum === 35, mime: isJpg ? 'image/jpeg' : 'image/png'}
  }

  // All 67 real Unity head meshes (depth occluders) + exact green-channel mask PNGs for all 15 hairTone heads
  for (let headIdx = 0; headIdx < heads.length; headIdx++) {
    const slug = heads[headIdx].slug
    const hasHairTone = Boolean(Array.isArray(heads[headIdx].hairTone) && heads[headIdx].hairTone.length >= 3)
    const fbxFile = join(thingsDir, `${slug}.fbx`)
    if (!existsSync(fbxFile)) throw Error(`Missing haunt head FBX: ${fbxFile}`)
    out.push(template(`haunt-head-${headIdx}-glb`, packGlb(extractFbxMeshData(THREE, loader, fbxFile, {needNorm: false, needUv: hasHairTone}))))
    if (hasHairTone) {
      const maskFile = join(thingsDir, `${slug}-mask.png`)
      if (!existsSync(maskFile)) throw Error(`Missing haunt head mask: ${maskFile}`)
      out.push(template(`haunt-head-${headIdx}-mask`, readFileSync(maskFile)))
    }
  }

  out.unshift(template('haunt-things-fit-json', Buffer.from(JSON.stringify({hairs: things.hairs || [], heads, hats}))))
  return out
}
// Embed the 14 exact unmodified JSON files read by transitive sandbox/content/*.cjs loaders,
// and replace Node globals (__dirname, __filename, process.env) ONLY inside HAUNT_REPO_ROOT/gameplay-dev.
const escapeRegExp = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const hauntGameplayPrefixRe = new RegExp(escapeRegExp(resolve(hauntRepoRoot, 'gameplay-dev').replaceAll('\\', '/')).replace(/\\\//g, '[\\\\/]'), 'i')
const HAUNT_SANDBOX_JSONS = [
  'profession-programmer.json',
  'spatial-items.json',
  'item-effects-batch2.json',
  'ward-items.json',
  'crossing-ward-items.json',
  'truth-reveal-items.json',
  'status-cleanse-items.json',
  'garment-ward-items.json',
  'monster-control-items.json',
  'item-effects-data.json',
  'profession-faith-leader.json',
  'profession-tiers-batch3.json',
  'profession-tiers-batch4.json',
  'profession-tiers-batch5.json',
]
function hauntSandboxFilesPlugin() {
  const id = 'virtual:haunt-sandbox-files'
  const resolved = '\0' + id
  return {
    name: 'haunt-sandbox-files',
    resolveId(source) { return source === id ? resolved : null },
    load(source) {
      if (source !== resolved) return null
      const map = {}
      const contentDir = join(hauntSandboxDir, 'content')
      for (const name of HAUNT_SANDBOX_JSONS) {
        const file = join(contentDir, name)
        if (!existsSync(file)) throw Error(`Missing haunt sandbox JSON: ${file}`)
        map[name] = readFileSync(file, 'utf8')
      }
      return `export default ${JSON.stringify(map)};`
    },
    transform(code, fileId) {
      if (!hauntGameplayPrefixRe.test(fileId) || fileId.endsWith('.json')) return null
      const patched = code
        .replace(/\b__dirname\b/g, '"/haunt-sandbox"')
        .replace(/\b__filename\b/g, '"/haunt-sandbox/file.cjs"')
        .replace(/\bprocess\.env\b/g, '({NODE_ENV:"production"})')
        .replace(
          /require\(`\.\/profession-tiers-batch\$\{([^}]+)\}\.json`\)/g,
          'JSON.parse(require("node:fs").readFileSync("profession-tiers-batch"+($1)+".json","utf8"))'
        )
      return patched === code ? null : {code: patched, map: null}
    },
  }
}
async function bundleWorld(vite, entry) {
  const cryptoShim = resolve(here, 'src/world/basement/node-crypto-shim.js').replaceAll('\\', '/')
  const utilShim = resolve(here, 'src/world/basement/node-util-shim.js').replaceAll('\\', '/')
  const fsShim = resolve(here, 'src/world/basement/node-fs-shim.js').replaceAll('\\', '/')
  const pathShim = resolve(here, 'src/world/basement/node-path-shim.js').replaceAll('\\', '/')
  const result = await vite.build({
    configFile: false, envFile: false, root: arenaDir, publicDir: false, logLevel: 'error',
    plugins: [threePlugin(root, genesis + '/vendor/coach-portal/three-headless.mjs'), hauntRosterMetaPlugin(), hauntSandboxFilesPlugin()],
    resolve: {
      alias: [
        {find: 'node:crypto', replacement: cryptoShim},
        {find: 'crypto', replacement: cryptoShim},
        {find: 'node:util', replacement: utilShim},
        {find: 'util', replacement: utilShim},
        {find: 'node:fs', replacement: fsShim},
        {find: 'fs', replacement: fsShim},
        {find: 'node:path', replacement: pathShim},
        {find: 'path', replacement: pathShim},
        {find: '@haunt-minotaur', replacement: hauntMinotaurDir},
        {find: '@haunt-sandbox', replacement: hauntSandboxDir},
        {find: '@haunt-unity-res', replacement: hauntUnityResDir},
        {find: '@haunt-badge', replacement: hauntBadgeSiteDir},
      ],
    },
    build: {
      write: false, minify: true,
      commonjsOptions: {
        include: [/node_modules/, hauntGameplayPrefixRe, /haunt-minotaur/],
        transformMixedEsModules: true,
      },
      lib: {entry, formats: ['iife'], name: 'PantheonArena'},
    },
  })
  const code = [result].flat()[0].output.find(item => item.type === 'chunk').code
  return code
}
pinned('package-lock.json')
const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
const app = await bundleWorld(vite, join(here, 'src/world/main.js')), worker = await bundle(vite, 'forge/worker.mjs')
const hairTemplates = await hauntHairAssets()
const html = text('shell.html')
  .replace('/*STYLE*/', () => text('world.css').replace('FONT_DATA', () => FONT().toString('base64')))
  .replace('<!--DATA-->', () => [...licences(), ...goreAssets(), ...lbfAssets(), ...godPacks(), ...sceneBoards(), ...Object.keys(TITANS).map(titanPack), ...critterPacks(), ...biomeLife(), ...walkerPacks(), ...hauntBadgeAssets(), ...hauntMonsterSkins(), ...hauntCardLayers(), ...hairTemplates, handTracking(), faceModel()].join('\n'))
  .replace('/*APP*/', () => (`const forgeWorkerSource=${JSON.stringify(worker)};\n` + app).replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))
for (const forbidden of [root, hauntRepoRoot, hauntNativeRoot, hauntBadgeRoot]) {
  const norm = forbidden.replaceAll('\\', '/')
  const win = forbidden.replaceAll('/', '\\')
  if (html.includes(norm) || html.includes(win)) throw Error('Build output names a local path: ' + norm)
}
if (process.argv.includes('--check')) { if (readFileSync(target, 'utf8') !== html) throw Error('Rebuild with client/build.mjs') } else writeFileSync(target, html)
console.log('World Tree', target, Buffer.byteLength(html), 'bytes', createHash('sha256').update(html).digest('hex'))
