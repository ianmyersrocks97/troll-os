// Practice feedback only. Screen x is already mirrored. No action dispatch,
// storage, or camera access here. IDs can overlap (a pinch can also be held).
;(() => {
  'use strict'
  const xy = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, (a.z ?? 0) - (b.z ?? 0))
  const valid = p => p && Number.isFinite(p.x) && Number.isFinite(p.y) && Number.isFinite(p.z ?? 0)
  const wrap = angle => Math.atan2(Math.sin(angle), Math.cos(angle))

  // Extend the Arena pose rules with palm-relative directions and finger curl.
  function shape(p) {
    if (!Array.isArray(p) || p.length !== 21 || !Array.from(p).every(valid)) return null
    const [w, k, thumb, tip] = [p[0], p[9], p[4], p[8]]
    const size = dist(w, k)
    if (size < .025) return null
    const fingers = [8, 12, 16, 20]
    const [i, m, r, l] = fingers.map(n => dist(p[n], w) > dist(p[n - 2], w) * 1.12)
    const extended = dist(thumb, p[5]) / size
    const out = extended > .65 && dist(thumb, p[17]) > size
    const pinched = dist(thumb, tip) < .34 * size && (m || r || dist(tip, k) > .62 * size)
    const crossed = (tip.x - p[12].x) * (p[5].x - k.x) + (tip.y - p[12].y) * (p[5].y - k.y) <= 0
    const spread = dist(tip, p[20]) > dist(p[5], p[17]) * 1.45
    const dx = p[12].x - w.x, dy = p[12].y - w.y
    const bent = fingers.filter(n => {
      const base = p[n - 3], pip = p[n - 2], dip = p[n - 1]
      const straight = dist(p[n], base) / (dist(base, pip) + dist(pip, dip) + dist(dip, p[n]))
      return straight > .48 && straight < .94 && dist(p[n], w) > size
    }).length
    let sign = 'rest'
    if (pinched) sign = 'pinch'
    else if (bent >= 3) sign = 'cup'
    else if (i && m && r && l) sign = 'open'
    else if (i && m && !r && !l) sign = crossed && dist(tip, p[12]) < .5 * size ? 'cross' : 'two'
    else if (i && !m && !r) sign = l ? 'horns' : 'point'
    else if (!i && !m && !r && l && out) sign = 'shaka'
    else if (!i && !m && !r && !l && !out) sign = 'fist'
    return {
      w: {...w}, tip: {...tip}, size, sign, out, spread, extended,
      grip: sign === 'pinch' || sign === 'fist',
      down: sign === 'open' && dy > Math.abs(dx) * 1.25,
      sideways: sign === 'open' && !spread && Math.abs(dx) > Math.abs(dy) * 1.25,
      angle: Math.atan2(k.y - w.y, k.x - w.x)
    }
  }

  function observe(h, old, ms, hit) {
    const a = old?.sign === h.sign ? old.start : {...h, ms}
    const travel = xy(h.w, a.w) / a.size
    const duration = ms - a.ms
    const depth = h.size / a.size
    const turn = wrap(h.angle - a.angle)
    const sample = {w: h.w, ms}
    const recent = [...(old?.recent || []), sample].filter(f => ms - f.ms <= 220)
    const fast = recent.some(f => ms - f.ms >= 35 && xy(f.w, h.w) > Math.max(.60 * h.size, (ms - f.ms) * .00086))
    const strike = recent.some(f => ms - f.ms >= 35 && xy(f.w, h.w) > Math.max(1.1 * h.size, (ms - f.ms) * .0014))
    if (strike) hit(40)
    if (fast && h.sign !== 'rest' && duration >= 190 && !a.flick) {
      a.flick = true
      hit(33)
    }
    if (old?.grip && !h.grip && h.sign !== 'rest') {
      if (old.sign === 'pinch' && !old.start.roll && !old.start.depth) {
        if (old.start.drag) hit(9)
        else if (ms - old.start.ms < 550 && !fast && !old.start.moved) hit(7)
      }
      if (fast) hit(36)
      else if (!(h.sign === 'open' && h.spread)) hit(11)
    }
    if (h.grip && old && !old.grip && fast) hit(37)
    if (travel > .35) a.moved = true
    if (h.grip) {
      if (!a.drag && !a.roll && (depth > 1.32 || depth < .75)) a.depth = true
      if (!a.depth && !a.drag && Math.abs(turn) > .56 && travel < .7) a.roll = true
      if (!a.depth && !a.roll && travel > .57) a.drag = true
      if (a.depth) hit(35)
      if (a.roll && Math.abs(turn) > .56) hit(turn > 0 ? 15 : 16)
    }
    switch (h.sign) {
      case 'point':
        hit(1)
        if (xy(a.tip, h.tip) > a.size * .48) hit(6)
        break
      case 'open':
        if (h.spread) {
          hit(2)
          a.spreadStart ??= sample
          if (xy(a.spreadStart.w, h.w) > .4 * h.size) a.spreadStart = sample
          if (ms - a.spreadStart.ms >= 550) hit(12)
        } else a.spreadStart = null
        if (h.sideways) hit(28)
        if (h.down) hit(29)
        if (h.out) hit(30)
        if (depth > 1.32) hit(34)
        break
      case 'fist':
        hit(3)
        if (a.drag) hit(10)
        break
      case 'pinch':
        hit(4)
        if (duration >= 550 && !a.moved && !a.roll && !a.depth) hit(8)
        break
      case 'two':
        hit(5)
        if (Math.abs(a.extended - h.extended) > .35) hit(32)
        break
      case 'horns': hit(17); break
      case 'shaka': hit(18); break
      case 'cross': hit(19); break
      case 'cup': hit(31); break
    }
    return {...h, start: a, recent}
  }

  function together([a, b], prev, pair, ms, hit) {
    const size = (a.size + b.size) / 2
    const gap = xy(a.w, b.w)
    const close = gap < 1.35 * size
    const both = sign => a.sign === sign && b.sign === sign
    const change = start => gap - start
    if (both('pinch')) {
      pair.pinches ??= gap
      if (change(pair.pinches) > .6 * size) hit(13)
      if (change(pair.pinches) < -.6 * size) hit(14)
    } else pair.pinches = null
    if (both('open')) {
      if (gap >= 1.35 * size && gap < 4.6 * size) {
        hit(20)
        pair.frame ??= gap
      }
      if (pair.frame != null && change(pair.frame) > .85 * size) hit(39)
      if (a.down && b.down) hit(23)
    } else pair.frame = null
    if (close) {
      if (pair.near == null) {
        pair.near = ms
        pair.clap = pair.history.some(f => ms - f.ms >= 35 &&
          f.gap - gap > Math.max(.85 * size, .00125 * (ms - f.ms)))
        if (pair.clap) hit(38)
      }
      if (!pair.clap && ms - pair.near >= 420) hit(21)
    } else pair.near = null
    pair.history = [...pair.history, {ms, gap}].filter(f => ms - f.ms <= 260)
    if (both('two') && gap < 2 * size) hit(22)
    if (a.grip && b.grip) {
      if (gap < 2.5 * size && prev.length === 2 && prev[0].grip !== prev[1].grip) hit(24)
      const angle = h => Math.abs(wrap(h.angle - h.start.angle))
      const anchor = h => !h.start.moved && angle(h) < .33
      if ((anchor(a) && b.start.roll && angle(b) > .56) ||
          (anchor(b) && a.start.roll && angle(a) > .56)) hit(25)
    }
  }

  globalThis.createGestureMatcher = () => {
    let prev, pair, time
    function reset() {
      prev = []
      pair = {history: []}
      time = -Infinity
    }
    reset()
    function read(hands, pose, ms) {
      const current = Array.isArray(hands) ? hands.slice(0, 2).map(shape).filter(Boolean) : []
      if (!current.length || !Number.isFinite(ms)) {
        reset()
        return []
      }
      if (ms < time || ms - time > 350 || current.length !== prev.length) reset()
      // MediaPipe may reorder hands between frames. Match by wrist proximity.
      if (prev.length === 2) {
        const cost = (i, j) => xy(prev[0].w, current[i].w) + xy(prev[1].w, current[j].w)
        if (cost(1, 0) < cost(0, 1)) current.reverse()
      }
      if (prev.some((h, i) => xy(h.w, current[i].w) > Math.max(.28, 3.7 * h.size))) reset()
      const hits = new Set()
      const hit = n => hits.add('G' + String(n).padStart(2, '0'))
      const next = current.map((h, i) => observe(h, prev[i], ms, hit))
      if (next.length === 2) {
        together(next, prev, pair, ms, hit)
        const shoulders = [pose?.[11], pose?.[12]]
        if (shoulders.every(p => valid(p) && (p.visibility ?? 1) >= .5)) {
          const y = (shoulders[0].y + shoulders[1].y) / 2
          if (next.every(h => h.w.y < y - .04)) {
            pair.raised = true
            hit(26)
          }
          if (pair.raised && next.every(h => h.w.y > y + .04)) {
            pair.raised = false
            hit(27)
          }
        } else pair.raised = false
      }
      prev = next
      time = ms
      return [...hits].sort()
    }
    return {read, reset}
  }
})()
