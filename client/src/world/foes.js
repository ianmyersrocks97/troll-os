// Two kinds of trouble, both with a real cause: a glitch sits on a failed job, the Kraken comes when the graphics memory is above 85 %.
import {THREE} from './stage.js'
import {FLOOR} from './room.js'
const REACH = 3.4, BOSS_REACH = 8.5, BODY = 5, KRAKEN = 12

export function createFoes({scene, titans, lean, onSay, onHurt, onBeaten, burst}) {
  const box = new THREE.BoxGeometry(1, 1, 1), mobs = new Map(), v = new THREE.Vector3()
  let boss = null, coming = false, wanted = false, visible = true
  let onGoreHit = null
  const mob = bot => {
    const n = 34, mesh = new THREE.InstancedMesh(box, new THREE.MeshStandardMaterial({color: '#ff3b5c', emissive: '#ff2a50', emissiveIntensity: .7, roughness: .4}), n), cells = Array.from({length: n}, () => new THREE.Vector3((Math.random() - .5) * .9, Math.random() * 1.2, (Math.random() - .5) * .9))
    mesh.castShadow = !lean; mesh.frustumCulled = false; scene.add(mesh)
    mobs.set(bot.id, {bot, mesh, cells, hp: 3, t: 0, wait: 2.4, x: 0, y: 0, z: 0, hurt: 0})
  }
  const gone = m => { m.mesh.dispose(); m.mesh.material.dispose(); m.mesh.removeFromParent(); mobs.delete(m.bot.id) }
  const o = new THREE.Object3D()
  return {
    get boss() { return boss }, mobs,
    setGoreHit(handler) { onGoreHit = handler },
    /** What can be aimed at. */
    list: () => [...mobs.values(), ...(boss && boss.hp > 0 ? [boss.spot] : [])],
    near: p => [...mobs.values()].some(m => Math.hypot(m.x - p.x, m.z - p.z) < 6) || !!boss && boss.hp > 0 && Math.hypot(boss.spot.x - p.x, boss.spot.z - p.z) < 22,
    async summon(p) {
      wanted = true
      if (boss && boss.hp <= 0) { boss.t.dispose(); boss = null }   // the last one is still sinking
      if (boss || coming) return
      coming = true
      try {
        const t = await titans.summon('kraken', 'critical')
        if (!wanted) return t.dispose()                       // the danger passed while it was still being read
        const x = p.x > 32 ? p.x - 13 : p.x + 13, z = Math.max(9, Math.min(55, p.z + 7))
        t.tall *= .52; t.root.scale.setScalar(t.tall); t.root.position.set(x, FLOOR, z); t.now.grow = 0; scene.add(t.blob); t.root.visible = visible
        boss = {t, hp: KRAKEN, wait: 3, act: null, k: 0, spot: {x, y: FLOOR + 2.8, z, tall: true}}
      } finally { coming = false }
    },
    dismiss() { wanted = false; if (boss && boss.hp > 0) { boss.hp = 0; boss.left = true } },
    show(on) { visible = on; if (boss) boss.t.root.visible = on },
    /** One blow from p along f. Returns true when it met something. */
    strike(p, f) {
      let best = null
      for (const m of mobs.values()) { v.set(m.x - p.x, m.y - p.y, m.z - p.z); const d = v.length(); if (d < REACH && v.normalize().dot(f) > .8 && (!best || d < best.d)) best = {d, m} }
      if (best) {
        const m = best.m
        m.hp--; m.hurt = 1
        burst(v.set(m.x, m.y, m.z), '#ff8a9c', 26, 3)
        const killed = m.hp <= 0
        onGoreHit?.(m, killed)
        if (killed) { gone(m); m.bot.broken = true; onBeaten('glitch', m.bot) }
        return true
      }
      if (boss && boss.hp > 0) {
        const s = boss.spot, dx = s.x - p.x, dz = s.z - p.z, d = Math.hypot(dx, dz)
        if (d < BOSS_REACH && (dx * f.x + dz * f.z) / (d * Math.hypot(f.x, f.z) || 1) > .6) {
          boss.hp--; boss.t.now.hurt = 1
          burst(v.set(p.x + f.x * (d - 1.5), p.y + f.y * 2 + .3, p.z + f.z * (d - 1.5)), '#ffd0da', 34, 4)
          const killed = boss.hp <= 0
          onGoreHit?.(boss, killed)
          if (killed) onBeaten('boss')
          return true
        }
      }
      return false
    },
    /** dt is already the slowed time. */
    update(dt, player, {guard, real}) {
      const p = player.p, ground = () => FLOOR
      for (const m of [...mobs.values()]) if (m.bot.state !== 'BLOCKED') gone(m)
      for (const m of mobs.values()) {
        if (m.recoil) { m.hurt = 1; m.recoil = 0 }
        m.t += dt; m.hurt = Math.max(0, m.hurt - dt * 3); const b = m.bot.root.position; m.x = b.x + Math.sin(m.t * .7) * 1.4; m.z = b.z + Math.cos(m.t * .7) * 1.4; m.y = b.y + 1.4 + Math.sin(m.t * 2) * .2
        m.cells.forEach((c, i) => { const j = Math.sin(m.t * 13 + i * 7) > .8 ? .35 : 0; o.position.set(m.x + c.x * (1 + m.hurt) + j, m.y - .6 + c.y, m.z + c.z * (1 + m.hurt) - j); o.scale.setScalar(.13 + .12 * Math.abs(Math.sin(i * 3 + Math.floor(m.t * 6)))); o.rotation.set(0, i, 0); o.updateMatrix(); m.mesh.setMatrixAt(i, o.matrix) }); m.mesh.instanceMatrix.needsUpdate = true
        if (Math.hypot(m.x - p.x, m.z - p.z) < 3 && (m.wait -= dt) < 0) { m.wait = 2.6; if (!guard()) onHurt(m) }
      }
      if (!boss) return
      const {t, spot} = boss, n = t.now
      if (boss.hp <= 0) { if (boss.left) n.grow = Math.max(0, n.grow - dt * .8); else n.shatter = Math.min(1, n.shatter + dt * .5); t.update(ground); if (n.shatter >= 1 || n.grow <= 0) { t.dispose(); boss = null } return }
      if (boss.recoil) { n.hurt = 1; boss.recoil = 0 }
      n.grow = Math.min(1, n.grow + real * .6); n.hurt = Math.max(0, n.hurt - dt * 2.4)
      const dx = p.x - spot.x, dz = p.z - spot.z, d = Math.hypot(dx, dz), turn = Math.atan2(dx, dz)
      t.root.rotation.y += Math.atan2(Math.sin(turn - t.root.rotation.y), Math.cos(turn - t.root.rotation.y)) * Math.min(1, dt * 2)
      if (d < BODY && d > .01) player.push(dx / d * (BODY - d), dz / d * (BODY - d))
      if (!boss.act) {
        const step = d > 7 && d < 40 ? 1.7 * dt : 0; spot.x += dx / (d || 1) * step; spot.z += dz / (d || 1) * step; n.walk += ((step ? 1 : 0) - n.walk) * Math.min(1, dt * 4); n.step += dt * 2.6
        if (d < 8.5 && (boss.wait -= dt) < 0) { boss.act = 'raise'; boss.k = 0; n.side = Math.random() < .5 ? -1 : 1; onSay('It raises an arm. Lean away or guard.') }
      } else {
        boss.k += dt; n.walk *= 1 - Math.min(1, dt * 6)
        if (boss.act === 'raise') { n.raise = Math.min(1, boss.k / 1.1); if (boss.k > 1.25) { boss.act = 'slam'; boss.k = 0 } }
        else { const k = boss.k; n.raise = Math.max(0, 1 - k * 7); n.slam = k < .18 ? k / .18 : Math.max(0, 1 - (k - .5) * 1.6); if (!boss.struck && k > .16) { boss.struck = true; burst(v.set(spot.x + dx / d * 4, FLOOR + .3, spot.z + dz / d * 4), '#ff9aa8', 50, 5); if (d < 9 && !guard()) onHurt(boss) } if (k > 1.2) { boss.act = null; boss.struck = false; boss.wait = 1.6 + Math.random() * 1.6; n.slam = n.raise = 0 } }
      }
      t.root.position.set(spot.x, FLOOR, spot.z); t.update(ground)
    },
    haunt(bots, after = 12) { for (const b of bots) if (b.state === 'BLOCKED' && b.t > after && !b.broken && !mobs.has(b.id) && mobs.size < 3) mob(b); else if (b.state !== 'BLOCKED') b.broken = false },
  }
}
