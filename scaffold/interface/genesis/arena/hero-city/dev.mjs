// Hero City on its own page, for work and for the scripted run. Not shipped: main.mjs does not import it.
//   CITY_ROOT=<city pin> node arena/build-arena.mjs --dev --entry=hero-city/dev.mjs --out=<page.html>
import {GLTFLoader} from 'spatial-loader'
import {createStage} from '../stage.mjs'
import {createTitans} from '../titan.mjs'
import {createHeroCity} from './index.mjs'

const KEYS = {j: 'punch_left', k: 'punch_right', u: 'dodge_left', o: 'dodge_right', l: 'lock', 1: 'blink', 2: 'push', 3: 'dash', 4: 'portal', f: 'fly', p: 'autopilot', e: 'eject', enter: 'drive_out'}
;(async () => {
  try {
    document.querySelectorAll('body>*:not(#view)').forEach(e => { e.style.display = 'none' })
    const canvas = document.getElementById('view'), text = document.body.appendChild(document.createElement('pre')), down = new Set(), said = []
    text.style.cssText = 'position:fixed;left:12px;top:8px;margin:0;font:12px monospace;color:#fff;text-shadow:0 0 4px #000;pointer-events:none;white-space:pre-wrap;max-width:60vw'
    const bytesOf = id => Uint8Array.from(atob(document.getElementById(id).innerHTML), c => c.charCodeAt(0)).buffer
    const lean = location.hash.includes('lean') ? true : null
    let hero = null, scripted = false, info = {calls: 0, triangles: 0}
    const stage = await createStage({canvas, seed: 0, lean, onFrame(dt, real) {
      const i = stage.renderer.info
      i.autoReset = false; info = {calls: i.render.calls, triangles: i.render.triangles, geometries: i.memory.geometries, textures: i.memory.textures, programs: i.programs.length}; i.reset()
      if (!scripted) {
        const k = (a, b) => (down.has(b) ? 1 : 0) - (down.has(a) ? 1 : 0)
        Object.assign(hero.input.move, {x: k('a', 'd'), y: k('s', 'w')}); Object.assign(hero.input.look, {x: k('arrowleft', 'arrowright'), y: k('arrowup', 'arrowdown')})
        Object.assign(hero.input, {boost: down.has('shift'), brake: down.has(' '), up: down.has(' '), down: down.has('c')})
      }
      hero.update(dt, real); stage.world.update(dt, hero.focus)
      const h = hero.hud()
      text.textContent = h.mode ? `${h.mode}  tier ${h.tier} ${h.stage}  heat ${h.heat}  health ${h.health}  score ${h.score}  ${h.speed} km/h  fps ${h.fps}  calls ${info.calls}  things ${h.entities}\n${h.target ? `${h.target.name} ${Math.round(h.target.health * 100)}% ${h.target.distance} m` : h.prompt}\n${h.crimes.map(c => `${c.title} ${c.distance} m ${c.dir}`).join('\n')}\n${said.slice(-2).join('\n')}` : 'left'
    }})
    const titans = createTitans({GLTFLoader, bytesOf, post: stage.post, sunDirection: stage.world.sun.position.clone().normalize(), shared: stage.shared})
    stage.titans = titans
    hero = createHeroCity({stage, titans, bytesOf, seed: Number(/seed=(\d+)/.exec(location.hash)?.[1] ?? 11)})
    hero.on('say', t => said.push(t))
    addEventListener('keydown', e => { const k = e.key.toLowerCase(); if (!down.has(k) && KEYS[k]) hero.act(KEYS[k]); down.add(k); if (k === ' ') e.preventDefault() })
    addEventListener('keyup', e => down.delete(e.key.toLowerCase())); addEventListener('blur', () => down.clear())
    canvas.addEventListener('pointermove', e => { if (e.buttons) hero.look(e.movementX * .005, e.movementY * .004) })
    const before = performance.now()
    hero.enter()
    window.dev = {stage, hero, titans, said, get info() { return info }, get w() { return hero.inside }, set scripted(on) { scripted = on }, text, built: performance.now() - before}
    stage.start(); console.log('built in ' + Math.round(dev.built)); window.ready = true
  } catch (e) { console.error(e.stack); window.failed = true }
})()
