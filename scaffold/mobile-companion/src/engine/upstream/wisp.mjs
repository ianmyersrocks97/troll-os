// A lit spirit drawn as one silhouette. Its face and wake use only curves.
const TAU = Math.PI * 2

function ellipse(g, x, y, rx, ry, color) {
  g.fillStyle = color
  g.beginPath(); g.ellipse(x, y, rx, ry, 0, 0, TAU); g.fill()
}

function expression(g, pose, look, time) {
  const {mood = 'happy', blinking, mouthOpen} = pose ?? {}
  const surprised = mood === 'shock' || mood === 'yay'
  const happyEyes = mood === 'grin' || mood === 'proud' || mood === 'love'
  const tight = mood === 'angry' || mood === 'effort'
  const sad = mood === 'cry'
  const x = look[0] * .05, y = -.06 + look[1] * .05
  g.lineCap = 'round'; g.lineJoin = 'round'; g.lineWidth = .047
  g.strokeStyle = '#f3e8ff'; g.shadowColor = '#cf9dff'; g.shadowBlur = 6
  for (const sign of [-1, 1]) {
    const ex = x + sign * .31
    if (blinking || mood === 'sleep' || (mood === 'wink' && sign < 0) || happyEyes) {
      g.beginPath(); g.moveTo(ex - .105, y)
      g.quadraticCurveTo(ex, y + (happyEyes ? -.17 : .065), ex + .105, y); g.stroke()
    } else {
      const rh = tight ? .11 : surprised ? .17 : mood === 'dizzy' && sign > 0 ? .19 : .142
      ellipse(g, ex, y - .024, .115, rh, '#f4eaff')
      g.save(); g.shadowBlur = 0
      ellipse(g, ex + look[0] * .044, y - .018 + look[1] * .041, .047, rh * .53, '#412066')
      ellipse(g, ex + look[0] * .044 - .015, y - .05 + look[1] * .041, .015, .023, '#fff')
      if (tight) {
        g.strokeStyle = '#573087'; g.lineWidth = .05; g.beginPath(); g.moveTo(ex - .14, y - .18 - sign * .05)
        g.lineTo(ex + .14, y - .18 + sign * .05); g.stroke()
      }
      if (sad) ellipse(g, ex + sign * .06, y + .2, .035, .073, '#b9caff')
      g.restore()
    }
  }
  const my = y + .36
  g.shadowBlur = 0; g.strokeStyle = '#f5dfff'; g.lineWidth = .053
  if (mouthOpen || surprised) {
    const opening = mouthOpen ? .08 + .028 * Math.sin(time * 14) : .077
    ellipse(g, x, my, surprised ? .095 : .125, opening, '#281343')
    ellipse(g, x, my + opening * .39, .052, opening * .25, '#f4a4e9')
  } else {
    g.beginPath(); g.moveTo(x - .14, my)
    g.quadraticCurveTo(x, my + (sad || tight ? -.12 : mood === 'deadpan' ? .01 : .15), x + .14, my)
    g.stroke()
  }
}

export function paintWisp(g, x, y, width, height, {time, look, mood, stir, calm}) {
  const curl = calm ? .24 : .27 + .30 * Math.sin(time * 1.8) + stir * .12
  const peak = calm ? -.34 : -.34 + .10 * Math.sin(time * 1.3)
  g.save(); g.translate(x, y); g.scale(width, height)
  const halo = g.createRadialGradient(0, .14, .18, 0, .23, 1.59)
  halo.addColorStop(0, 'rgba(111,51,202,.43)'); halo.addColorStop(.64, 'rgba(120,54,235,.23)')
  halo.addColorStop(1, 'rgba(132,78,248,0)')
  g.fillStyle = halo; g.fillRect(-1.65, -1.45, 3.3, 3.3)

  const light = g.createRadialGradient(-.46, -.55, .04, -.13, -.12, 1.52)
  light.addColorStop(0, '#e7bdff'); light.addColorStop(.28, '#ad6bf2')
  light.addColorStop(.62, '#773bc7'); light.addColorStop(1, '#301052')
  g.beginPath(); g.moveTo(peak, -1.1)
  g.bezierCurveTo(-.24, -.66, .69, -.96, .96, -.30)
  g.bezierCurveTo(1.30, .51, .48, .82, curl + .52, 1.08)
  g.bezierCurveTo(curl + .54, 1.36, curl + .18, 1.52, curl - .22, 1.43)
  g.bezierCurveTo(curl + .13, 1.28, curl - .48, 1.19, -.48, .84)
  g.bezierCurveTo(-1.12, .59, -1.16, .14, -.94, -.38)
  g.bezierCurveTo(-.78, -.78, -.55, -.66, peak, -1.1); g.closePath()
  g.fillStyle = light; g.fill()
  g.strokeStyle = 'rgba(41,11,83,.74)'; g.lineWidth = .047; g.stroke()

  g.save(); g.clip()
  const core = g.createRadialGradient(.12, .09, 0, .12, .09, .85)
  core.addColorStop(0, 'rgba(40,10,82,.55)'); core.addColorStop(1, 'rgba(81,16,139,0)')
  g.fillStyle = core; g.fillRect(-1.1, -.8, 2.3, 1.8)
  g.strokeStyle = 'rgba(243,210,255,.72)'; g.lineWidth = .043; g.lineCap = 'round'
  g.beginPath(); g.moveTo(-.85, -.20); g.bezierCurveTo(-.72, -.66, -.37, -.48, -.28, -.76); g.stroke()
  g.strokeStyle = 'rgba(191,134,255,.38)'; g.lineWidth = .032
  g.beginPath(); g.moveTo(.82, .39); g.bezierCurveTo(.74, .64, .20, .69, curl + .24, 1.09); g.stroke()
  g.restore()
  expression(g, mood, look, time)

  if (!calm) {
    for (let i = 0; i < 4; i++) {
      const age = (time * (.29 + i * .025) + i / 4) % 1
      const r = .016 + .016 * (1 - age), fade = Math.sin(age * Math.PI) * (.56 + .3 * stir)
      ellipse(g, curl + Math.sin(i * 2.2 + age * 6) * (.23 + age * .42), 1.04 + age * .49,
        r, r * 1.08, `rgba(214,174,255,${fade})`)
    }
  }
  g.restore()
}
