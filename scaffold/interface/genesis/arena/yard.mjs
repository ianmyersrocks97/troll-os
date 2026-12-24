// The building yard: things really computed on this PC, with scaffolding while they are made. A finished one stands in the world until he clears it.
import * as THREE from 'spatial-three'
import {createBuildQueue} from './forge/queue.mjs'
import {estimateSec, speedFrom} from './forge/bake.mjs'
import {catalogItem} from './forge/catalog.mjs'
import {PLOTS} from './layout.mjs'

export function meshOf(result) {
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(result.positions, 3)); g.setAttribute('normal', new THREE.BufferAttribute(result.normals, 3))
  g.setAttribute('color', new THREE.BufferAttribute(result.colors, 4, true)); g.setIndex(new THREE.BufferAttribute(result.indices, 1))
  const m = new THREE.MeshStandardMaterial({roughness: .82})
  // rgb is the baked colour and shade, the fourth number is how much it glows.
  m.onBeforeCompile = s => {
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 color;varying vec4 vBaked;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvBaked=color;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec4 vBaked;').replace('#include <color_fragment>', 'vec3 baked=pow(max(vBaked.rgb,0.),vec3(2.2))*1.3;diffuseColor.rgb=baked;').replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance+=baked*max(vBaked.a,0.)*2.6;')
  }
  return new THREE.Mesh(g, m)
}

export async function createYard({stage, store, fx, workerSource, onQueue, onDone, say}) {
  const {scene, world, lean} = stage, group = new THREE.Group(), built = new Map(), url = URL.createObjectURL(new Blob([workerSource], {type: 'text/javascript'}))
  let worker = null, speed = await store.get('speed', 'here').catch(() => null), job = null, frame = null, clock = 0
  world.place.add(group)
  function open() {
    if (worker) return worker
    worker = new Worker(url)
    worker.onmessage = ({data}) => {
      if (data.type === 'speed') { speed = data.samplesPerSec; store.put('speed', 'here', speed).catch(() => {}); queue.tick(); return }
      if (!job || data.jobId !== job.id) return
      if (data.type === 'progress') { job.k = data.progress; job.onProgress(data.progress) }
      else { const j = job; job = null; if (data.type === 'done') { if (data.result.ms > 0) { speed = speedFrom({id: j.catalogId}, data.result); store.put('speed', 'here', speed).catch(() => {}) } j.done({result: data.result}) } else j.fail(Error(data.reason ?? 'Stopped')) }
    }
    worker.onerror = e => { e.preventDefault(); job?.fail(Error('The workshop stopped: ' + e.message)); job = null; worker.terminate(); worker = null }
    return worker
  }
  const run = (item, {onProgress, signal}) => new Promise((done, fail) => {
    job = {id: item.id, catalogId: item.catalogId, onProgress, done, fail, k: 0}
    signal.addEventListener('abort', () => { open().postMessage({type: 'cancel', jobId: item.id}); if (job?.id === item.id) job = null; fail(Error('Stopped')) })
    open().postMessage({type: 'bake', jobId: item.id, spec: {id: item.catalogId, seed: item.seed, detail: item.detail}})
  })
  // Poles, planks and a cross-brace, as big as the thing inside.
  const wood = new THREE.MeshStandardMaterial({color: '#9a7350', roughness: .9}), stick = new THREE.BoxGeometry(1, 1, 1)
  function scaffold(item) {
    frame?.group.removeFromParent()
    frame = null
    if (!item) return
    const [w, h, d] = catalogItem(item.catalogId).size, g = new THREE.Group(), y = world.ground(item.placement.x, item.placement.z), W = w / 2 + .45, D = d / 2 + .45, H = h + .8, levels = Math.max(1, Math.ceil(H / 1.9))
    const put = (x, yy, z, a, b, c, rz = 0, rx = 0) => { const m = new THREE.Mesh(stick, wood); m.position.set(x, yy, z); m.scale.set(a, b, c); m.rotation.set(rx, 0, rz); m.castShadow = !lean; g.add(m) }
    for (const x of [-W, W]) for (const z of [-D, D]) put(x, H / 2, z, .09, H, .09)
    for (let i = 1; i <= levels; i++) { const at = H * i / levels - .1; for (const z of [-D, D]) put(0, at, z, W * 2 + .3, .07, .3); for (const x of [-W, W]) put(x, at, 0, .3, .07, D * 2 + .3) }
    for (const z of [-D, D]) put(0, H / 2, z, .06, Math.hypot(H, W * 2), .06, Math.atan2(W * 2, H) * Math.sign(z))
    g.position.set(item.placement.x, y, item.placement.z); group.add(g)
    frame = {id: item.id, group: g, size: [w, h, d], item}
  }
  function place(id, result, spot, catalogId) {
    if (result.heights) world.patch(result.heights, result.n, result.size[0], spot.x, spot.z)
    const mesh = meshOf(result)
    mesh.castShadow = mesh.receiveShadow = !lean
    mesh.position.set(spot.x, world.ground(spot.x, spot.z) - .05, spot.z); mesh.rotation.y = result.heights ? 0 : Math.atan2(-spot.x + 20, 10 - spot.z)
    // Land keeps its own level: its props were laid on height zero.
    if (result.heights) mesh.position.y = world.heights[Math.round(spot.z + 120) * 241 + Math.round(spot.x + 120)] - result.heights[(result.n >> 1) * result.n + (result.n >> 1)]
    group.add(mesh); built.set(id, {id, mesh, spot, catalogId, land: !!result.heights, relief: result.heights && {heights: result.heights, n: result.n, size: result.size[0]}, r: catalogItem(catalogId).foot, alive: true})
    return mesh
  }
  let queue = null
  queue = createBuildQueue({run, estimate: spec => speed ? estimateSec(spec, speed) : null, saved: await store.get('queue', 'now').catch(() => null),
    onUpdate(items) {
      store.put('queue', 'now', queue?.snapshot() ?? {version: 1, items}).catch(() => {})
      const now = items.find(i => i.status === 'BUILDING')
      if ((frame?.id ?? null) !== (now?.id ?? null)) scaffold(now)
      onQueue(items)
    },
    onCompleted(item, {result}) {
      const mesh = place(item.id, result, item.placement, item.catalogId)
      fx.burst(mesh.position.clone().add(new THREE.Vector3(0, 1.5, 0)), 140, '#ffd98a', {force: 8, life: 1.6})
      store.put('builds', item.id, {id: item.id, catalogId: item.catalogId, name: item.name, spot: item.placement, result}).catch(() => say('This build could not be saved: the browser storage is full.'))
      onDone(item, result)
    }})
  for (const b of await store.all('builds').catch(() => [])) { try { place(b.id, b.result, b.spot, b.catalogId) } catch { /* a damaged save is left out */ } }
  if (!speed) open().postMessage({type: 'measure'})
  const beat = setInterval(() => queue.tick(), 30_000)
  const free = () => PLOTS.find(([x, z]) => ![...built.values()].some(b => Math.hypot(b.spot.x - x, b.spot.z - z) < 4) && !queue.getSnapshot().some(i => ['QUEUED', 'BUILDING'].includes(i.status) && Math.hypot(i.placement.x - x, i.placement.z - z) < 4))
  return {
    queue, group, built,
    get speed() { return speed }, get at() { return frame },
    order(catalogId, {detail = 'draft', overnight = false, count = 1} = {}) {
      const made = []
      for (let i = 0; i < count; i++) {
        const spot = free()
        if (!spot) { say('The yard is full. Clear something first.'); break }
        made.push(queue.enqueue({catalogId, detail, overnightBatch: overnight, placement: {x: spot[0], y: 0, z: spot[1]}}))
      }
      return made
    },
    async clear(id) {
      const b = built.get(id)
      if (!b) return
      b.mesh.geometry.dispose(); b.mesh.material.dispose(); b.mesh.removeFromParent(); built.delete(id)
      await store.remove('builds', id); queue.remove(id)
      return b.land
    },
    async copy(id) { const b = (await store.all('builds')).find(b => b.id === id); return b ? meshOf(b.result) : null },
    /** A blow can knock a build to pieces too; Reset puts it back. */
    struck({at, r, force}) { if (force < 6) return; for (const b of built.values()) if (b.alive && !b.land && Math.hypot(b.spot.x - at.x, b.spot.z - at.z) < r * .7 + b.r) { b.alive = false; b.mesh.visible = false; const c = b.mesh.geometry.attributes.color, p = b.mesh.geometry.attributes.position, v = new THREE.Vector3(), o = new THREE.Vector3(), t = new THREE.Color(); for (let i = 0; i < 240; i++) { const n = Math.floor(Math.random() * p.count); b.mesh.localToWorld(v.fromBufferAttribute(p, n)); o.subVectors(v, at).setLength(4 + Math.random() * 9); o.y = Math.abs(o.y) + 3; t.setRGB(c.getX(n), c.getY(n), c.getZ(n)); fx.spark(v, o, t, {life: 1.8, size: .5, fall: 15}) } } },
    /** After the ground was laid anew: put his own hills and ponds back into it. */
    relay() { for (const b of built.values()) if (b.relief) world.patch(b.relief.heights, b.relief.n, b.relief.size, b.spot.x, b.spot.z) },
    reset() { for (const b of built.values()) { b.alive = true; b.mesh.visible = true } },
    update(dt) {
      clock += dt
      if (frame && job && clock > .09) { clock = 0; const [w, h, d] = frame.size, y = frame.group.position.y + .1 + h * job.k; for (let i = 0; i < 4; i++) fx.spark(new THREE.Vector3(frame.group.position.x + (Math.random() - .5) * w, y, frame.group.position.z + (Math.random() - .5) * d), new THREE.Vector3(0, .5, 0), i % 2 ? '#ffd98a' : '#6ff0da', {life: 1.1, size: .3, fall: 0}) }
    },
    dispose() { clearInterval(beat); worker?.terminate(); URL.revokeObjectURL(url); group.removeFromParent(); wood.dispose(); stick.dispose(); for (const b of built.values()) { b.mesh.geometry.dispose(); b.mesh.material.dispose() } },
  }
}
