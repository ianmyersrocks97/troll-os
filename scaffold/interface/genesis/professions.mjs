// Focus 18. Fields come from the signed-in coordinator's role pack. All form values stay in this panel.
import {el, p, h, row, button, fileButton, fileActionsAllowed, download} from './controls.mjs'
import {createScope} from './focus17-panels.mjs'
import {sha256} from './photo-ops.mjs'

const modes = [['do', 'Do it'], ['show', 'Show me'], ['teach', 'Teach me']]
const sentences = {
  403: 'Open a private user session to use these studios.',
  409: 'The session changed. Start a new draft.',
  423: 'Stop is active. Resume before making another draft.',
  413: 'Shorten the input to fit the local request limit.',
}
const reason = e => sentences[e.status] || (e.status === 400
  ? e.message === 'out_of_lane' ? 'Use the listed choices, valid dates or exact amounts. This studio only organizes information.' : e.message
  : 'Unable to check this draft. Check the local coordinator and try again.')

function readout(result, inputs) {
  const a = result.artifact
  const list = items => el('ul', {}, ...items.map(s => el('li', {}, s)))
  const table = (head, rows) => el('table', {},
    el('thead', {}, el('tr', {}, ...head.map(k => el('th', {scope:'col'}, k)))),
    el('tbody', {}, ...rows.map(r => el('tr', {}, ...r.map(s => el('td', {}, String(s)))))))
  const text = s => el('pre', {}, String(s))
  switch (result.studio) {
    case 'brand': return [
      el('img', {className:'pro-logo', alt:inputs.name, src:'data:image/svg+xml;charset=UTF-8,' + encodeURIComponent(a.svg)}),
      p(a.provenance, 'quiet')]
    case 'video': return [table(['Clip', 'Start (s)', 'End (s)'], a.cuts.map(c => [c.id, c.in_sec, c.out_sec]))]
    case 'audio': return [p('Target ' + a.target_lufs + ' LUFS · Estimated peak ' + a.predicted_peak + ' dBTP')]
    case 'game': return [p(a.project.levels[0].name + ' · ' + a.playtest.difficulty_band),
      p('Collectibles within reach ' + a.playtest.collectibles_reachable + ' / ' + a.playtest.collectibles_total)]
    case 'tutor': return [el('details', {}, el('summary', {}, 'Check your answer'), text('x = ' + a.answer))]
    case 'research': return [el('blockquote', {}, a.quote), text('SHA-256  ' + a.sha256)]
    case 'executive': return [table(['Start','End','Agenda'], a.schedule.map(s => [s.start, s.end, s.item]))]
    case 'bookkeeping': return [p('Expected balance ' + (a.expected_cents / 100).toFixed(2) + ' · ' + a.count + ' entries')]
    case 'data': {
      const chart = el('canvas', {width:720, height:210, role:'img', 'aria-label': 'Measurements in entry order. Low ' + a.minimum + ', high ' + a.maximum})
      const g = chart.getContext('2d')
      const point = (v,i) => [16 + i * 688 / Math.max(1, a.count-1), a.minimum === a.maximum ? 105 : 190 - 170 * (v-a.minimum)/(a.maximum-a.minimum)]
      g.strokeStyle = '#73c6c4'; g.lineWidth = 3; g.beginPath()
      a.series.forEach((v,i) => g.lineTo(...point(v,i)))
      g.stroke()
      a.series.forEach((v,i) => {
        const marked = a.flagged_rows.includes(i+1)
        g.fillStyle = marked ? '#f1ae5a' : '#73c6c4'
        g.beginPath(); g.arc(...point(v,i), marked ? 7 : 3, 0, Math.PI*2); g.fill()
      })
      return [chart, p('Range ' + a.minimum + ' to ' + a.maximum + ' · Flagged rows ' + (a.flagged_rows.join(', ') || 'none'))]
    }
    case 'marketing': return [text(a.draft), p(a.word_count + ' words', 'quiet')]
    case 'project': return [p('Critical path · ' + a.critical_path.join(' → ')), table(['Task','Finish day'], a.order.map(t => [t, a.finish_days[t]]))]
    case 'software': return [text('− ' + a.patch.remove + '\n+ ' + a.patch.insert), p('Rollback included in the saved draft.', 'quiet')]
    case 'it': return [table(['Time (UTC)','Recorded event'], a.timeline.map(e => [e.time, e.event]))]
    case 'cad': return [table(['Dimension', 'Low (mm)', 'High (mm)'], a.limits_mm.map(([l,u],i) => [['Width','Depth','Height'][i],l,u]))]
    case 'legal': return [p(a.original + ' → ' + a.revised + ' · ' + a.topic), list(a.questions)]
    case 'health': return [table(['Date','Event'], a.timeline.map(e => [e.day,e.event])), list(a.questions)]
    default: return []
  }
}

function renderResult(result, inputs, live) {
  const nodes = [h('Your draft'), p(result.summary), ...readout(result, inputs)]
  if (result.steps.length) nodes.push(h('How it works'), el('ol', {}, ...result.steps.map(step => el('li', {}, step))))
  if (result.lesson) nodes.push(el('details', {}, el('summary', {}, result.lesson.question), p(result.lesson.answer)))
  nodes.push(p(result.checks.join(' · '), 'quiet'))
  const a = result.artifact
  if (result.privacy === 'P0') return [...nodes, p('Private draft · cleared when you leave this studio.', 'quiet')]
  const save = (label, name, data, mime) => fileButton(label, () => { if (live()) download(name, data, mime) })
  const json = (name, data) => save('Save ' + name, name + '.json', JSON.stringify(data, null, 2), 'application/json')
  const actions = [json(result.studio + '-draft', result)]
  if (result.studio === 'brand') actions.push(save('Save wordmark', 'wordmark.svg', a.svg, 'image/svg+xml'))
  if (result.studio === 'game') actions.push(json('game-project', a.project))
  if (result.studio === 'video') actions.push(json('edit-list', a.edl))
  if (result.studio === 'marketing') actions.push(save('Save text', 'offer.txt', a.draft, 'text/plain'))
  nodes.push(row(...actions))
  return nodes
}

export function createProfessionPanel({coordinator: api} = {}) {
  const section = el('section', {id:'hgProfessions','aria-label':'Profession Studios'})
  const scope = createScope()
  let serial = 0
  function clear(reason) {
    scope.bump(reason)
    serial++
    section.querySelectorAll('input,textarea,select').forEach(field => { field.value = '' })
    section.replaceChildren()
  }
  function display(studios, selected) {
    clear('selection')
    const token = scope.capture()
    const studio = studios.find(x => x.id === selected) || studios[0]
    const chooser = el('select', {id:'hgProStudio', 'aria-label':'Choose a profession'})
    for (const s of studios) chooser.add(new Option(s.name, s.id))
    chooser.value = studio.id
    chooser.onchange = () => {
      if (!scope.live(token)) return
      display(studios, chooser.value)
      section.querySelector('select').focus()
    }
    const inputs = {}
    const flash = p('', 'quiet')
    flash.setAttribute('role','status')
    const result = el('section', {id:'hgProResult', 'aria-live':'polite', tabIndex:-1})
    const actions = row()
    const busy = (value, message) => {
      for (const b of actions.children) b.disabled = value
      flash.textContent = message
    }
    const changed = () => {
      if (!scope.live(token)) return
      serial++
      result.replaceChildren()
      for (const b of actions.children) b.removeAttribute('aria-pressed')
      busy(false, '')
    }
    const editor = el('div', {className:'pro-fields'})
    for (const spec of studio.fields) {
      const attrs = {id:'hgPro-' + spec.name, 'aria-label':spec.label, autocomplete:'off', spellcheck:false}
      let control
      if (spec.choices.length) {
        control = el('select', attrs)
        for (const key of spec.choices) control.add(new Option(key, key))
      } else if (spec.lines > 1) control = el('textarea', {...attrs, rows:spec.lines, maxLength:16384})
      else {
        const type = ['first','visit','original','revised'].includes(spec.name) ? 'date' : spec.name === 'color' ? 'color' : 'text'
        control = el('input', {...attrs, type, maxLength:16384})
      }
      inputs[spec.name] = control
      control.value = spec.example
      control.oninput = changed
      editor.append(el('label', {}, el('span', {}, spec.label), control))
      if (spec.name === 'source' && ['audio','video'].includes(studio.id) && fileActionsAllowed()) {
        const pick = el('input', {type:'file', hidden:true, 'aria-label':'Fingerprint original media'})
        let activation = null
        const choose = button('Choose file · up to 64 MiB', () => {
          if (!scope.live(token)) return
          changed()
          activation = serial
          pick.value = ''
          pick.click()
        })
        pick.onchange = async () => {
          const file = pick.files?.[0]
          const selected = activation
          if (!file || !scope.live(token) || selected !== serial) return
          pick.value = ''
          control.value = ''
          if (file.size > 64 * 1024 * 1024 || file.size === 0) {
            busy(false, 'Choose a nonempty file up to 64 MiB or paste its fingerprint.')
            return
          }
          busy(true, 'Computing the fingerprint on this device…')
          try {
            const digest = await sha256(await file.arrayBuffer())
            if (!scope.live(token) || selected !== serial) return
            control.value = digest
            busy(false, 'Only the fingerprint goes to the local coordinator.')
          } catch {
            if (scope.live(token) && selected === serial) busy(false, 'Unable to read this file.')
          }
        }
        editor.append(row(choose, pick))
      }
    }
    async function run(mode) {
      if (!scope.live(token)) return
      const ticket = ++serial
      const live = () => scope.live(token) && ticket === serial
      const values = Object.fromEntries(Object.entries(inputs).map(([k,e]) => [k,e.value]))
      result.replaceChildren()
      for (const b of actions.children) b.setAttribute('aria-pressed', String(b.dataset.mode === mode))
      busy(true, 'Checking locally…')
      try {
        const draft = await api.f18Draft({studio:studio.id, mode, inputs:values})
        if (!live()) return
        if (!draft.ok || draft.studio !== studio.id || draft.privacy !== studio.privacy ||
            draft.mode !== mode || !draft.local_only || draft.tier !== 1 || draft.paid_usd !== 0 ||
            !Array.isArray(draft.effects) || draft.effects.length) throw Error('Invalid response')
        result.replaceChildren(...renderResult(draft, values, live))
        busy(false, 'Draft checked locally.')
        result.focus({preventScroll:true})
      } catch(e) {
        if (live()) busy(false, reason(e))
      }
    }
    for (const [mode,label] of modes) {
      const b = button(label, () => run(mode))
      b.dataset.mode = mode
      actions.append(b)
    }
    const add = button('Add roles to Pantheon', async () => {
      if (!scope.live(token)) return
      add.disabled = true
      try {
        const roles = await api.f18LoadRoles()
        if (scope.live(token)) add.textContent = roles.loaded.length + ' roles available'
      } catch(e) {
        if (scope.live(token)) { add.disabled = false; flash.textContent = reason(e) }
      }
    })
    section.append(el('label', {className:'pro-picker'}, 'Choose a profession', chooser),
      p(studio.goal), p((studio.privacy === 'P0' ? 'Private · ' : '') + 'Local only · Example values shown. Edit them before running.', 'quiet'),
      editor, actions, flash, result, el('details', {}, el('summary', {}, 'Optional roles'),
        p('Adds the read-only profession roles to this device. Form contents stay out of the role pack.'), add))
  }
  async function open() {
    clear('open')
    const token = scope.capture()
    if (!api?.isLive?.()) {
      section.append(p('Open the local HIVE coordinator to use the 16 profession studios. Nothing has been submitted.'))
      return
    }
    section.append(p('Opening local studios…'))
    try {
      const info = await api.f18Professions()
      if (scope.live(token)) display(info.studios)
    } catch (e) {
      if (scope.live(token)) section.replaceChildren(p(reason(e)), button('Retry', () => { if (scope.live(token)) void open() }))
    }
  }
  return {
    panel() { void open(); return [section] },
    dispose() { clear('leave') },
    reset(reason) {
      clear(reason)
      if (section.isConnected) {
        const token = scope.capture()
        section.append(p('Studio cleared.'), button('Open studios', () => { if (scope.live(token)) void open() }))
      }
    },
  }
}
