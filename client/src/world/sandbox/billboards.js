// Screens on the buildings and two that stand above the whole city. Each plays the adverts of its own biome:
// three frames in hard stop-motion, a few times over, then the words on a clean background, then the next advert.
// The pictures are printed in the same symbols as the rest of the world; the light comes out of the screen, so it blooms, lights the street and lies in the water.
import {CLOTH_ALPHA, tagAsciiMaterial} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'
import {AD_TEXT, lifeOf} from './biome-life.js'
import {PRINT} from './printed-body.js'

const BEAT = [.42, .34, .82], ROUND = BEAT[0] + BEAT[1] + BEAT[2], ROUNDS = 3, WORDS = 4.6
export const AD_SECONDS = ROUND * ROUNDS + WORDS
/** What a screen shows after t seconds: frame 0..2 of the picture, or 3 for the words. */
export function adAt(t, count) {
  const turn = Math.floor(t / AD_SECONDS), ad = turn % count, into = t - turn * AD_SECONDS, left = into % ROUND
  return {ad, frame: into >= ROUND * ROUNDS ? 3 : left < BEAT[0] ? 0 : left < BEAT[0] + BEAT[1] ? 1 : 2}
}

// Which wall: the tower nearest to (x, z) and the side it hangs on. All in the city's own metres.
const WALLS = [
  {x: -94, z: -23, side: '+x', up: .62}, {x: -94, z: 23, side: '+x', up: .66}, {x: -35, z: -23, side: '-x', up: .68}, {x: -35, z: 23, side: '-x', up: .62},
  {x: -52, z: 46, side: '-z', up: .77}, {x: -27, z: -23, side: '+x', up: .68}, {x: -27, z: 23, side: '+x', up: .7},
]
// Free-standing: two giants over the roofs, one by the road out to the wilderness.
const STANDS = [
  {x: -62, z: -68, yaw: 0, w: 46, low: 33, big: true}, {x: -116, z: 4, yaw: Math.PI / 2, w: 42, low: 31, big: true}, {x: -13, z: -34, yaw: Math.PI / 2, w: 13, low: 5.5},
]
const VERT = 'varying vec2 u;void main(){u=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}'
const FRAG = /* glsl */`
varying vec2 u;uniform sampler2D tArt,tWords,tPrint;uniform vec4 uPrintGrid;uniform float uFrame,uCell,uGain,uPower,uTime,uCut;
vec3 art(vec2 p){return texture2D(tArt,vec2((clamp(p.x,.004,.996)+uFrame)/3.,p.y)).rgb;}
void main(){
 vec3 c;
 if(uFrame>2.5)c=texture2D(tWords,u).rgb*1.25;
 else{
  // One symbol per cell: how bright the picture is there decides how full the symbol is, and it shines in the picture's own colour.
  vec2 cell=vec2(uCell*.62*.5625,uCell),id=floor(u/cell),q=fract(u/cell);vec3 a=art((id+.5)*cell),fine=art(u);
  float l=max(a.r,max(a.g,a.b)),g=clamp(floor(pow(l,.42)*uPrintGrid.z),0.,uPrintGrid.z-1.);
  float ink=min(1.,textureLod(tPrint,(vec2(g,0.)+clamp(q,.04,.96))/uPrintGrid.xy,0.).r*1.4);
  c=pow(mix(a,fine,.65),vec3(.78))*2.5*uGain*mix(.5,1.3,ink)+vec3(.010,.009,.018);
 }
 // Lit from behind: a slow band of refresh, and a blink when the picture changes.
 float roll=fract(u.y+uTime*.11);c*=1.+.10*smoothstep(.08,0.,abs(roll-.5));c*=1.+.5*uCut;
 gl_FragColor=vec4(c*uPower,${CLOTH_ALPHA.toFixed(2)});}`

export function createBillboards({THREE, parentGroup, arenaWorld, bytesOf = null, lean = false}) {
  const root = new THREE.Group(); root.name = 'billboards'; parentGroup.add(root)
  const box = new THREE.BoxGeometry(1, 1, 1), sheet = new THREE.PlaneGeometry(1, 1), blank = new THREE.DataTexture(new Uint8Array([20, 16, 34, 255]), 1, 1); blank.needsUpdate = true
  const steel = new THREE.MeshStandardMaterial({color: '#7a7590', emissive: '#2c2940', roughness: .55, metalness: .5}); tagAsciiMaterial(steel, 'metal')
  const lampMat = new THREE.MeshStandardMaterial({color: '#fff1cf', emissive: '#ffe2a8', emissiveIntensity: 2}); tagAsciiMaterial(lampMat, 'metal')
  const screens = [], heads = [], towers = arenaWorld.getCitySkyscrapers?.() ?? [], o = new THREE.Object3D()
  let ads = [], names = [], round = 0, clock = 0, night = true

  const bars = (g, list, mat) => { const m = new THREE.InstancedMesh(box, mat, list.length); list.forEach(([x, y, z, a, b, c, r = 0], i) => { o.position.set(x, y, z); o.rotation.set(0, 0, r); o.scale.set(a, b, c); o.updateMatrix(); m.setMatrixAt(i, o.matrix) }); m.castShadow = !lean; m.frustumCulled = false; g.add(m) }
  function screen({x, y, z, yaw, w, tower = null, big = false, low = 0, ground = 0}) {
    const h = w * .5625, t = Math.max(.18, w * .012), g = new THREE.Group(); g.position.set(x, y, z); g.rotation.y = yaw; root.add(g)
    const mat = new THREE.ShaderMaterial({vertexShader: VERT, fragmentShader: FRAG, uniforms: {tArt: {value: blank}, tWords: {value: blank}, tPrint: PRINT.tPrint, uPrintGrid: PRINT.uPrintGrid, uFrame: {value: 0}, uCell: {value: 1 / 60}, uGain: {value: 1}, uPower: {value: 1}, uTime: {value: 0}, uCut: {value: 0}}})
    const face = new THREE.Mesh(sheet, mat); face.scale.set(w, h, 1); face.position.z = .22; g.add(face)
    const list = [[0, 0, 0, w + t * 2, h + t * 2, .3], [0, h / 2 + t / 2, .25, w + t * 2, t, .5], [0, -h / 2 - t / 2, .25, w + t * 2, t, .5], [-w / 2 - t / 2, 0, .25, t, h, .5], [w / 2 + t / 2, 0, .25, t, h, .5]]
    // A walkway with lamps under the picture, and for the free-standing ones a truss down to the ground.
    const deck = -h / 2 - t * 2 - 1.05, lamps = []; list.push([0, deck, 1, w, .12, 1.3], [0, deck + 1, 1.6, w, .06, .06])
    for (let i = 0; i < 5; i++) { const lx = (i / 4 - .5) * w * .9; list.push([lx, deck + .5, 1.6, .07, 1, .07]); lamps.push([lx, deck + .2, 1.9, t * 2.2, t, t]) }
    if (low) {
      const top = -h / 2, tall = y - h / 2 - ground, n = big ? 4 : 2, r = big ? .55 : .3, bays = n - 1, gap = w * .8 / bays, floors = Math.max(1, Math.round(tall / gap)), rise = tall / floors, len = Math.hypot(gap, rise), a = Math.atan2(rise, gap)
      for (let i = 0; i < n; i++) list.push([-w * .4 + gap * i, top - tall / 2, -.6, r, tall, r], [-w * .4 + gap * i, top - tall / 2 + h * .3, -3.2, r, tall + h * .6, r])
      for (let i = 0; i < bays; i++) for (let f = 0; f < floors; f++) { const cx = -w * .4 + gap * (i + .5), cy = top - tall + rise * (f + .5); list.push([cx, cy, -.6, len, r * .5, r * .5, a], [cx, cy, -.6, len, r * .5, r * .5, -a], [cx, cy + rise / 2, -.6, gap, r * .5, r * .5]) }
    }
    bars(g, list, steel); bars(g, lamps, lampMat)
    const front = {x: Math.sin(yaw), z: Math.cos(yaw)}, head = {x: x + front.x * 1.5, y, z: z + front.z * 1.5, power: big ? .7 : .4, colour: new THREE.Color('#000'), on: false}
    // Neighbours never show the same thing at the same moment.
    screens.push({group: g, mat, w, h, x, y, z, front, tower, big, head, offset: screens.length * (3.71 + AD_SECONDS), shown: -1, cut: 0}); heads.push(head)
  }
  for (const {x, z, side, up} of WALLS) {
    const tw = [...towers].sort((a, b) => Math.hypot(a.cx - x, a.cz - z) - Math.hypot(b.cx - x, b.cz - z))[0]; if (!tw) continue
    const s = side[0] === '+' ? 1 : -1, z0 = side[1] === 'z', w = Math.min(14, (z0 ? tw.w : tw.d) * .92), ground = arenaWorld.ground(tw.cx, tw.cz)
    screen({x: tw.cx + (z0 ? 0 : s * (tw.w / 2 + .45)), z: tw.cz + (z0 ? s * (tw.d / 2 + .45) : 0), y: ground + (tw.topY - ground) * up, yaw: z0 ? (s > 0 ? 0 : Math.PI) : s * Math.PI / 2, w, tower: tw})
  }
  for (const s of STANDS) { const ground = arenaWorld.ground(s.x, s.z); screen({...s, y: ground + s.low + s.w * .28125, ground}) }
  const light = new THREE.PointLight('#fff', 0, 46, 1.35); root.add(light)

  /** The words, on one plain colour taken from the picture. */
  function words(name, tint) {
    const c = document.createElement('canvas'), W = c.width = 1024, H = c.height = 576, x = c.getContext('2d'), [head, sub, foot] = AD_TEXT[name], at = head.indexOf(':') + 1
    const hsl = tint.getHSL({}), rich = Math.max(.45, Math.min(.72, hsl.s * 1.2)), back = new THREE.Color().setHSL(hsl.h, rich, .045), ink = '#' + new THREE.Color().setHSL(hsl.h, rich, .52).getHexString()
    const font = size => { x.font = `800 ${Math.floor(size)}px Glyph, monospace` }
    const line = (text, y, size, fill) => { font(size); font(size * Math.min(1, (W - 90) / x.measureText(text).width)); x.fillStyle = fill; x.fillText(text, W / 2, y) }
    const wrap = (text, y, size, gap, fill) => { font(size); const rows = ['']; for (const word of text.split(' ')) { const next = `${rows.at(-1)} ${word}`.trim(); if (rows.at(-1) && x.measureText(next).width > W - 110) rows.push(word); else rows[rows.length - 1] = next } rows.forEach((t, i) => line(t, y + (i - (rows.length - 1) / 2) * gap, size, fill)) }
    x.fillStyle = '#' + back.getHexString(); x.fillRect(0, 0, W, H); x.textAlign = 'center'; x.textBaseline = 'middle'
    line(head.slice(0, at), 100, 118, ink); wrap(head.slice(at).trim(), 236, 62, 68, '#fffaf0'); wrap(sub, 398, 32, 42, '#e9e2ff')
    x.fillStyle = ink; x.fillRect(0, H - 92, W, 92); line(foot, H - 45, 36, '#120c22')
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8
    return t
  }
  async function load(name) {
    const image = await createImageBitmap(new Blob([bytesOf('ad-' + name)], {type: 'image/jpeg'})), full = document.createElement('canvas'), small = document.createElement('canvas')
    full.width = image.width; full.height = image.height; full.getContext('2d').drawImage(image, 0, 0); image.close()
    small.width = 48; small.height = 9; const x = small.getContext('2d', {willReadFrequently: true}); x.drawImage(full, 0, 0, 48, 9)
    // The colour of each frame's light: its bright parts count, the dark ones do not shine.
    const px = x.getImageData(0, 0, 48, 9).data; let mean = 0; for (let i = 0; i < px.length; i += 4) mean += Math.max(px[i], px[i + 1], px[i + 2]) / 255 / 432
    const glow = [0, 1, 2].map(f => {
      let r = 0, g = 0, b = 0
      for (let i = 0; i < 144; i++) { const k = (Math.floor(i / 16) * 48 + f * 16 + i % 16) * 4, w = Math.max(px[k], px[k + 1], px[k + 2]) ** 2; r += px[k] * w; g += px[k + 1] * w; b += px[k + 2] * w }
      const top = Math.max(r, g, b, 1); return new THREE.Color().setRGB(r / top, g / top, b / top, THREE.SRGBColorSpace)
    })
    const art = new THREE.CanvasTexture(full); art.colorSpace = THREE.SRGBColorSpace; art.anisotropy = 8
    // A dark picture is turned up, a bright one is left alone.
    return {art, gain: Math.min(2.2, Math.max(1, .30 / mean)), words: words(name, glow[2]), glow: [...glow, glow[2]]}
  }
  const drop = list => { for (const a of list) { a?.art.dispose(); a?.words.dispose() } }

  return {
    root, screens, heads, get names() { return names },
    setBiome(id) {
      const mine = ++round; drop(ads); ads = []; names = lifeOf(id).ads
      for (const s of screens) { s.shown = -1; s.mat.uniforms.tArt.value = s.mat.uniforms.tWords.value = blank }
      if (!bytesOf || typeof document === 'undefined') return
      names.forEach(async (name, i) => { await document.fonts?.load('800 40px Glyph'); const ad = await load(name); if (mine === round) ads[i] = ad; else drop([ad]) })
    },
    setTimeOfDay(isNight) { night = isNight },
    /** eye: in the city's own metres. px: how many pixels one metre covers from one metre away. */
    update(dt, eye, px = 700) {
      clock += dt
      let near = null, best = 70
      for (const s of screens) {
        const idx = s.tower?.sampleIdx, alive = idx === undefined || !arenaWorld.pieces?.state || arenaWorld.pieces.state[idx] === 0
        const {ad, frame} = adAt(clock + s.offset, names.length || 1), it = ads[ad], u = s.mat.uniforms, key = ad * 4 + frame
        s.group.visible = alive; s.head.on = alive && !!it; if (!alive) continue
        if (it && key !== s.shown) { s.shown = key; u.tArt.value = it.art; u.tWords.value = it.words; u.uFrame.value = frame; u.uGain.value = it.gain; s.cut = 1; s.head.colour.copy(it.glow[frame]) }
        s.cut = Math.max(0, s.cut - dt * 9); u.uCut.value = s.cut; u.uTime.value = clock; u.uPower.value = night ? 1 : 1.35
        // Symbols keep about one size on the glass, in steps, like everywhere else.
        const d = Math.max(4, Math.hypot(eye.x - s.x, eye.y - s.y, eye.z - s.z)); u.uCell.value = Math.min(1 / 24, Math.max(1 / 90, 2 ** (Math.round(Math.log2(9 * d / px / s.h) * 2) / 2)))
        const reach = d / (s.big ? 2.2 : 1)
        if (it && reach < best && (eye.x - s.x) * s.front.x + (eye.z - s.z) * s.front.z > 0) { best = reach; near = s }
      }
      // One lamp for the street, always at the screen that matters most to whoever looks.
      light.intensity = near ? (night ? 9 : 3) * near.w * (1 + near.cut * .5) : 0
      if (near) { light.color.copy(near.head.colour); light.position.set(near.x + near.front.x * near.w * .35, near.y - near.h * .35, near.z + near.front.z * near.w * .35) }
    },
    dispose() { round++; drop(ads); for (const s of screens) s.mat.dispose(); for (const d of [box, sheet, blank, steel, lampMat]) d.dispose(); root.removeFromParent() },
  }
}
