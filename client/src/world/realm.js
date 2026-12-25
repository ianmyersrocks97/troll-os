// Level 1, a god's realm: the god at the anvil in the middle, the queue as standing slabs round it,
// each step of a job a small stone, plus a panoramic CharacterDiorama wall strictly outside the columns (r >= 9.05).
import {THREE, detail, createPlace, setPlaceSky, label} from './stage.js'
import {GODS, loadGod, colourOf} from './gods.js'
import {THEMES, DEFAULT_THEME, normalizeTheme} from './themes.js'
import {createRealmBackdrop} from './realms/index.js'

const SLABS = 7, STONES = 24
export const FILL = {queued: '#7d6f9c', running: '#ffc27a', done: '#6ff0da', failed: '#ff5d7c', cancelled: '#4c4460'}
export function createRealm({lean, initialTheme = DEFAULT_THEME}) {
  const place = createPlace('realm', lean), {scene} = place, tint = {value: new THREE.Color('#fff')}
  let currentTheme = normalizeTheme(initialTheme)
  const stone = detail(new THREE.MeshStandardMaterial({color: '#8d86a6', roughness: 0.8}), {uniforms: {uTint: tint, uTime: place.time}, fragment: `
float r=length(vAt.xz),a=atan(vAt.z,vAt.x);vec2 tile=vec2(floor(r/1.1),0.);tile.y=floor(a*(tile.x+1.)*1.6);vec2 f=vec2(fract(r/1.1),fract(a*(tile.x+1.)*1.6));
float joint=smoothstep(.0,.05,min(min(f.x,1.-f.x),min(f.y,1.-f.y)));diffuseColor.rgb*=(.55+.6*h21(tile))*mix(.35,1.,joint)*(.7+.6*fbm(vAt.xz*3.+vAt.y));
float ring=smoothstep(.05,.0,abs(r-6.1))+smoothstep(.05,.0,abs(r-2.1));totalEmissiveRadiance+=uTint*ring*(.8+.3*sin(a*12.+uTime*2.))*step(-.2,vAt.y);`})
  const mesh = (g, m = stone) => { const x = new THREE.Mesh(g, m); x.castShadow = x.receiveShadow = !lean; scene.add(x); return x }
  mesh(new THREE.CylinderGeometry(9.4, 7, 1.6, 48, 2)).position.y = -0.8
  const col = new THREE.CylinderGeometry(0.42, 0.52, 6.4, 14, 1), cap = new THREE.BoxGeometry(1.4, 0.4, 1.4), columns = []
  for (let i = 0; i < 12; i++) {
    const a = i / 12 * 6.283 + 0.26, x = Math.sin(a) * 8.3, z = Math.cos(a) * 8.3
    const c = mesh(col); c.position.set(x, 3.2, z)
    const top = mesh(cap); top.position.set(x, 6.6, z); top.rotation.y = a
    columns.push([c, top])
  }
  const backdrop = createRealmBackdrop(THREE, {godId: 'golem', theme: currentTheme, lean})
  scene.add(backdrop.group)

  const slabs = Array.from({length: SLABS}, () => {
    const group = new THREE.Group(), tex = label('', {w: 512, h: 640, size: 46})
    const body = new THREE.Mesh(new THREE.BoxGeometry(1.5, 2.3, 0.22), stone)
    const face = new THREE.Mesh(new THREE.PlaneGeometry(1.32, 1.65), new THREE.MeshBasicMaterial({map: tex, toneMapped: false}))
    body.position.y = 1.3; body.castShadow = !lean; face.position.set(0, 1.52, 0.12)
    const bar = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.12, 0.06), new THREE.MeshBasicMaterial()); bar.position.set(0, 0.42, 0.13)
    const steps = new THREE.InstancedMesh(new THREE.BoxGeometry(0.13, 0.13, 0.13), new THREE.MeshStandardMaterial({roughness: 0.4}), STONES)
    steps.position.set(-0.62, 0.06, 0.5); steps.count = 0; steps.frustumCulled = false
    group.add(body, face, bar, steps); scene.add(group)
    return {group, tex, bar, steps, body, was: ''}
  })
  let actor = null, god = null, coming = 0, shown = []
  // The middle place is the god's: slabs stand to the left and right of him.
  const spread = i => (i % 2 ? 1 : -1) * (0.42 + Math.floor(i / 2) * 0.36)
  const eye = {yaw: 0, pitch: 0.16, far: 9.5}, now = {...eye, far: 15}, o = new THREE.Object3D(), c = new THREE.Color(), ray = new THREE.Raycaster(), at = new THREE.Vector3(0, 1.7, -0.8)

  function applyTheme(themeId) {
    currentTheme = normalizeTheme(themeId)
    const cfg = THEMES[currentTheme]
    setPlaceSky(place, cfg.sky, cfg.fogDensity)
    stone.color.set(currentTheme === 'steampunk' ? '#8c7e70' : '#8d86a6')
    backdrop.setTheme(currentTheme)
  }
  applyTheme(currentTheme)

  return {
    scene, place, eye,
    get god() { return god },
    get jobs() { return shown },
    get theme() { return currentTheme },
    setTheme: applyTheme,
    setBackdropScene(index) { return backdrop.setScene(index) },
    nextBackdropScene(delta = 1) {
      const info = backdrop.getInfo()
      const next = ((info.sceneIndex - 1 + delta) % info.total + info.total) % info.total + 1
      return backdrop.setScene(next)
    },
    getBackdropInfo() { return backdrop.getInfo() },
    async enter(id) {
      if (id === god && actor) return
      const mine = ++coming
      god = id; actor?.dispose(); actor = null; tint.value.set(colourOf(id)); place.sun.color.set('#ffdcb4').lerp(tint.value, 0.35)
      backdrop.setGod(id)
      const n = 6 + GODS.indexOf(id) % 4 * 2; columns.forEach(([x, y], i) => { x.visible = y.visible = i % (12 / Math.min(12, n)) < 1 })
      eye.yaw = 0; eye.far = 9.5; now.far = 17
      const a = await loadGod(id, lean).catch(e => { console.warn(e); return null })
      if (mine !== coming) { a?.dispose(); return }
      if (a) { a.root.position.set(0, 0, 0); scene.add(a.root) }
      actor = a
    },
    list(jobs) {
      shown = jobs.slice(0, SLABS)
      slabs.forEach((s, i) => {
        const j = shown[i]; s.group.visible = !!j
        if (!j) return
        const a = Math.PI - spread(i); s.group.position.set(Math.sin(a) * 5, 0, Math.cos(a) * 5); s.group.rotation.y = a + Math.PI
        const mark = [j.id, j.state, Math.round(j.progress * 100), j.steps.length].join()
        s.bar.scale.x = Math.max(0.02, j.state === 'done' ? 1 : j.progress); s.bar.position.x = -0.65 * (1 - s.bar.scale.x); s.bar.material.color.set(FILL[j.state]).multiplyScalar(1.3)
        if (mark === s.was) return
        s.was = mark
        const words = j.title.split(' '), lines = ['']; for (const w of words) { if ((lines.at(-1) + w).length > 15) lines.push(''); lines[lines.length - 1] += w + ' ' }
        s.tex.write(...lines.slice(0, 3), j.state + (j.state === 'running' ? ' ' + Math.round(j.progress * 100) + ' %' : ''), j.source === 'hive' ? 'HIVE' : 'workshop')
        s.steps.count = Math.min(STONES, j.steps.length)
        for (let k = 0; k < s.steps.count; k++) { o.position.set(k % 8 * 0.175, 0, Math.floor(k / 8) * 0.2); o.updateMatrix(); s.steps.setMatrixAt(k, o.matrix); s.steps.setColorAt(k, c.set(FILL[j.steps[k].state] ?? FILL.queued)) }
        s.steps.instanceMatrix.needsUpdate = true; if (s.steps.instanceColor) s.steps.instanceColor.needsUpdate = true
      })
    },
    pick(x, y, camera) { ray.setFromCamera({x, y}, camera); const h = ray.intersectObjects(slabs.filter(s => s.group.visible).map(s => s.body))[0]; return h ? shown[slabs.findIndex(s => s.body === h.object)] : null },
    tags: () => shown.map((j, i) => { const g = slabs[i].group.position; return {x: g.x, y: 2.75, z: g.z, text: j.title, small: j.state === 'running' ? `${Math.round(j.progress * 100)} %` : j.state, colour: FILL[j.state], bad: j.state === 'failed', far: 60} }),
    dive(job) { const i = shown.indexOf(job); if (i >= 0) { eye.yaw = -spread(i) * 0.5; eye.far = 6 } },
    back() { eye.far = 9.5 },
    update(dt, camera, {frozen, working}) {
      place.time.value += frozen ? 0 : dt
      const k = 1 - Math.exp(-dt * 4); now.yaw += (eye.yaw - now.yaw) * k; now.pitch += (eye.pitch - now.pitch) * k; now.far += (eye.far * Math.max(1, 0.9 / camera.aspect) - now.far) * k
      camera.position.set(Math.sin(now.yaw) * Math.cos(now.pitch), Math.sin(now.pitch), Math.cos(now.yaw) * Math.cos(now.pitch)).multiplyScalar(now.far).add(at); camera.lookAt(at)
      if (!frozen) actor?.pose(dt, working ? null : 'meditate', working ? 1 : 0)
      backdrop.update(place.time.value, frozen)
    },
    dispose() {
      place.envTarget?.dispose?.()
      place.envTarget = null
      actor?.dispose()
      backdrop.dispose()
    },
  }
}
