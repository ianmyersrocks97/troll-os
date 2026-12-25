// Level 0, the World Tree: the agents sit on its branches; a job is a glowing parcel handed from one to another.
// Conductors in the crown, the crafts on three rings, the foundations low at the roots: a place never moves.
import {THREE, detail, createPlace} from './stage.js'
import {GODS, PANTHEON_ROSTER, loadGod, colourOf} from './gods.js'

const V = (x, y, z) => new THREE.Vector3(x, y, z)
export const SEATS = (() => {
  const rings = {CONDUCTOR: [], RING_1: [], RING_2: []}, seats = {}
  for (const g of GODS) rings[PANTHEON_ROSTER[g].ring].push(g)
  const put = (list, y, r, turn) => list.forEach((g, i) => { const a = turn + i / list.length * Math.PI * 2; seats[g] = V(Math.sin(a) * r, y + (i % 2) * .7, Math.cos(a) * r) })
  put(rings.CONDUCTOR, 17.4, 3, 0)
  for (let k = 0; k < 3; k++) put(rings.RING_1.filter((_, i) => i % 3 === k), 13.6 - k * 3.4, 6 + k * 1.1, k * .42 + .3)
  put(rings.RING_2, 2.6, 7.2, .1)
  return Object.freeze(seats)
})()

function limb(path, r0, r1, rough, segments = 26, sides = 10) {
  const g = new THREE.TubeGeometry(path, segments, 1, sides, false), p = g.attributes.position, c = V(), v = V()
  for (let i = 0; i <= segments; i++) {
    path.getPointAt(i / segments, c)
    const r = r0 + (r1 - r0) * Math.pow(i / segments, .8)
    for (let j = 0; j <= sides; j++) { const n = i * (sides + 1) + j; v.fromBufferAttribute(p, n).sub(c); const a = j / sides * Math.PI * 2; v.multiplyScalar(r * (1 + rough * (Math.sin(a * 3 + i * .35) * .5 + Math.sin(a * 7 - i * .6) * .3))).add(c); p.setXYZ(n, v.x, v.y, v.z) }
  }
  g.computeVertexNormals()
  return g
}

export function createTree({lean, onLoaded}) {
  const place = createPlace('tree', lean), {scene} = place, uTime = place.time, uCalm = {value: 1}
  const bark = detail(new THREE.MeshStandardMaterial({color: '#6d4a3c', roughness: .92}), {uniforms: {uTime, uSap: {value: new THREE.Color('#7af5dc')}}, fragment: `
float ridge=vnoise(vec2(atan(vAt.z,vAt.x)*9.,vAt.y*.55)+fbm(vAt.xy*1.3)*1.6),fine=vnoise(vAt.xy*7.+vAt.z*5.);
diffuseColor.rgb*=mix(.34,1.35,smoothstep(.2,.8,ridge))*(.75+.5*fine);diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.25,.4,.2),smoothstep(.55,.85,fbm(vAt.xz*.9+vAt.y*.4))*.55);
float vein=smoothstep(.035,.0,abs(ridge-.32))*smoothstep(.45,.7,fbm(vAt.xy*.6+3.));totalEmissiveRadiance+=uSap*vein*(.5+.5*sin(vAt.y*1.4-uTime*1.5))*1.1;`})
  const parts = new THREE.Group(), add = g => { const m = new THREE.Mesh(g, bark); m.castShadow = m.receiveShadow = !lean; parts.add(m) }
  scene.add(parts)
  add(limb(new THREE.CatmullRomCurve3([V(0, -5, 0), V(.5, 1, .2), V(-.4, 6, -.3), V(.3, 11, .3), V(0, 16.6, 0)]), 3, .7, .22, 70, 40))
  for (let i = 0; i < 11; i++) { const a = i / 11 * 6.283 + .2, r = 8 + i % 3 * 3; add(limb(new THREE.CatmullRomCurve3([V(Math.sin(a) * .8, 1.6, Math.cos(a) * .8), V(Math.sin(a) * 3, -.4, Math.cos(a) * 3), V(Math.sin(a + .15) * r * .7, -1.6, Math.cos(a + .15) * r * .7), V(Math.sin(a + .3) * r, -3.6, Math.cos(a + .3) * r)]), 1, .12, .2, 24, 9)) }
  // The end of a branch bends aside, so its leaves do not stand before the one who sits there.
  const tip = s => { const a = Math.atan2(s.x, s.z) + 1.7 / Math.hypot(s.x, s.z), r = Math.hypot(s.x, s.z) + 1; return V(Math.sin(a) * r, s.y + .35, Math.cos(a) * r) }
  const seat = new THREE.CylinderGeometry(.95, .7, .3, 9), tips = []
  for (const g of GODS) {
    const s = SEATS[g], from = V(0, s.y - 2.2 - s.y * .04, 0)
    add(limb(new THREE.CatmullRomCurve3([from, V(s.x * .35, s.y - 1.5, s.z * .35), V(s.x * .75, s.y - .55, s.z * .75), V(s.x, s.y - .15, s.z), tip(s)]), .5, .07, .16, 22, 9))
    add(seat.clone().translate(s.x, s.y - .12, s.z)); tips.push(tip(s), V(s.x * .62, s.y + 2.5, s.z * .62))
  }
  // Leaves: small bent blades in clumps round the tips and the crown.
  const blade = new THREE.PlaneGeometry(.34, .6, 1, 2); { const p = blade.attributes.position; for (let i = 0; i < p.count; i++) p.setXYZ(i, p.getX(i) * (Math.abs(p.getY(i)) < .1 ? 1 : .25), p.getY(i), Math.abs(p.getY(i)) < .1 ? .07 : 0); blade.computeVertexNormals() }
  for (let i = 0; i < 26; i++) { const a = i * 2.4, r = 2 + i % 5 * 1.3; tips.push(V(Math.sin(a) * r, 19.2 + Math.cos(i * 1.7) * 1.3 - r * .16, Math.cos(a) * r)) }
  const N = lean ? 2600 : 9000, leaves = new THREE.InstancedMesh(blade, detail(new THREE.MeshStandardMaterial({side: THREE.DoubleSide, roughness: .7}), {uniforms: {uTime, uCalm}, vertex: `
float w=sin(uTime*1.3+vAt.x*.8+vAt.y*1.1)*.05*uCalm;transformed.x+=w;`, fragment: `float mid=smoothstep(.02,.0,abs(vIn.x));diffuseColor.rgb*=.7+.55*vnoise(vAt.xy*3.)-mid*.2;totalEmissiveRadiance+=diffuseColor.rgb*.16;`}), N)
  const o = new THREE.Object3D(), c = new THREE.Color(), rand = (() => { let s = 7; return () => (s = s * 16807 % 2147483647) / 2147483647 })()
  for (let i = 0; i < N; i++) {
    const t = tips[i % tips.length], r = (t.y > 18 ? 1.9 : .95) * Math.cbrt(rand()), a = rand() * 6.283, b = Math.acos(2 * rand() - 1)
    o.position.set(t.x + Math.sin(b) * Math.sin(a) * r, t.y + Math.cos(b) * r * .6, t.z + Math.sin(b) * Math.cos(a) * r); o.rotation.set(rand() * 6, rand() * 6, rand() * 6); o.scale.setScalar(.6 + rand() * .7); o.updateMatrix()
    leaves.setMatrixAt(i, o.matrix); leaves.setColorAt(i, c.setHSL(.27 + rand() * .13 + (t.y > 18 ? .5 : 0) * (rand() < .35 ? 1 : 0), .5, .3 + rand() * .2))
  }
  leaves.castShadow = !lean; leaves.frustumCulled = false; scene.add(leaves)
  // An island of turf under the roots, so there is a ground to the picture.
  const isle = new THREE.Mesh(new THREE.CylinderGeometry(17, 9, 5, 60, 6), detail(new THREE.MeshStandardMaterial({color: '#53733f', roughness: .95}), {fragment: `
float up=smoothstep(2.3,2.5,vIn.y);diffuseColor.rgb=mix(vec3(.22,.16,.16)*(.6+.8*fbm(vec2(atan(vAt.z,vAt.x)*8.,vAt.y*1.6))),diffuseColor.rgb*(.5+.9*fbm(vAt.xz*1.1))*(.7+.6*vnoise(vAt.xz*9.)),up);`}))
  { const p = isle.geometry.attributes.position; for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i), z = p.getZ(i), k = 1 + .1 * Math.sin(Math.atan2(z, x) * 5) + (y < 2.4 ? .13 * Math.sin(Math.atan2(z, x) * 11 + y * 2) : 0); p.setXYZ(i, x * k, y, z * k) } isle.geometry.computeVertexNormals() }
  isle.position.y = -4.6; isle.receiveShadow = !lean; scene.add(isle)

  const gods = new Map(), halo = new THREE.TorusGeometry(.98, .035, 6, 40).rotateX(Math.PI / 2), rings = new Map(), hits = []
  for (const g of GODS) {
    const m = new THREE.Mesh(halo, new THREE.MeshBasicMaterial({color: colourOf(g)})); m.position.copy(SEATS[g]).y += .08; scene.add(m); rings.set(g, m)
    const hit = new THREE.Mesh(new THREE.CylinderGeometry(.9, .9, 2.4, 6), new THREE.MeshBasicMaterial({visible: false})); hit.position.copy(SEATS[g]).y += 1.1; hit.userData.god = g; scene.add(hit); hits.push(hit)
  }
  ;(async () => {
    // Front of the tree first; one at a time, so the page stays smooth while they arrive.
    for (const g of [...GODS].sort((a, b) => SEATS[b].z - SEATS[a].z)) {
      try {
        const actor = await loadGod(g, lean), s = SEATS[g]
        actor.root.position.set(s.x, s.y + .03, s.z); actor.root.rotation.y = Math.atan2(s.x, s.z)
        actor.pose(.01, 'sit'); scene.add(actor.root); gods.set(g, actor)
      } catch (e) { console.warn('No body for', g, e.message) }
      await new Promise(r => setTimeout(r, 16))
    }
    onLoaded?.()
  })()

  // Parcels: only real handoffs fly.
  const box = new THREE.BoxGeometry(.34, .34, .34), parcels = [], sparks = new THREE.InstancedMesh(new THREE.OctahedronGeometry(.05), new THREE.MeshBasicMaterial({color: '#ffe6a8'}), 160)
  sparks.frustumCulled = false; sparks.count = 0; scene.add(sparks)
  const eye = {yaw: .35, pitch: .12, far: 31, target: V(0, 9.9, 0)}, now = {yaw: .35, pitch: .12, far: 40, target: V(0, 9.6, 0)}, ray = new THREE.Raycaster()
  return {
    scene, place, eye, gods,
    handoff(from, to, colour, done) {
      if (from === to) from = 'genie' === to ? 'zeus' : 'genie'
      const a = SEATS[from].clone().setY(SEATS[from].y + 1.3), b = SEATS[to].clone().setY(SEATS[to].y + 1.3), mid = a.clone().add(b).multiplyScalar(.5); mid.multiply(V(1.5, 1, 1.5)).y += 2.5
      const mesh = new THREE.Mesh(box, new THREE.MeshStandardMaterial({color: colour, emissive: colour, emissiveIntensity: 2.2})); scene.add(mesh)
      parcels.push({mesh, path: new THREE.QuadraticBezierCurve3(a, mid, b), t: 0, done})
      if (parcels.length > 12) { const p = parcels.shift(); p.mesh.material.dispose(); p.mesh.removeFromParent(); p.done?.() }
    },
    pick(x, y, camera) { ray.setFromCamera({x, y}, camera); const h = ray.intersectObjects([...hits, parts], true)[0]; return h?.object.userData.god ?? null },
    head: (g, out) => out.copy(SEATS[g]).setY(SEATS[g].y + 2.15),
    look(god) { const s = SEATS[god]; eye.yaw = Math.atan2(s.x, s.z); eye.pitch = .1; eye.target.copy(s).setY(s.y + 1); eye.far = 4.5 },
    whole() { eye.target.set(0, 9.9, 0); eye.far = 31; eye.pitch = .12 },
    update(dt, camera, {working, frozen, busy}) {
      uTime.value += frozen ? 0 : dt; uCalm.value = frozen ? 0 : 1
      let turn = Math.atan2(Math.sin(eye.yaw - now.yaw), Math.cos(eye.yaw - now.yaw))
      const k = 1 - Math.exp(-dt * 4); now.yaw += turn * k; now.pitch += (eye.pitch - now.pitch) * k; now.far += (eye.far * Math.max(1, .85 / camera.aspect) - now.far) * k; now.target.lerp(eye.target, k)
      camera.position.set(Math.sin(now.yaw) * Math.cos(now.pitch), Math.sin(now.pitch), Math.cos(now.yaw) * Math.cos(now.pitch)).multiplyScalar(now.far).add(now.target); camera.lookAt(now.target)
      let n = 0
      for (const [g, a] of gods) {
        const near = a.root.position.distanceTo(camera.position), on = working.has(g)
        // Far ones move at a third of the pace of the picture; frozen ones not at all.
        a.wait = (a.wait ?? Math.random() * .1) + dt
        if (!frozen && a.wait > (near > 14 ? on ? .05 : .14 : 0)) { a.pose(a.wait, 'sit', on ? .55 : 0); a.wait = 0 }
        rings.get(g).material.color.set(colourOf(g)).multiplyScalar(on ? 1.8 + Math.sin(uTime.value * 5) * .7 : busy.has(g) ? 1.2 : .45)
      }
      for (let i = parcels.length - 1; i >= 0; i--) {
        const p = parcels[i]; p.t += dt / 1.9
        if (p.t >= 1) { p.mesh.material.dispose(); p.mesh.removeFromParent(); parcels.splice(i, 1); p.done?.(); continue }
        const e = p.t * p.t * (3 - 2 * p.t); p.path.getPoint(e, p.mesh.position); p.mesh.rotation.set(p.t * 5, p.t * 7, 0)
        for (let j = 1; j < 12 && n < 160; j++) { p.path.getPoint(Math.max(0, e - j * .014), o.position); o.position.y += Math.sin(j * 9 + uTime.value * 9) * .05; o.rotation.set(j, 0, 0); o.scale.setScalar(1.3 - j * .1); o.updateMatrix(); sparks.setMatrixAt(n++, o.matrix) }
      }
      sparks.count = n; sparks.instanceMatrix.needsUpdate = true
    },
  }
}
