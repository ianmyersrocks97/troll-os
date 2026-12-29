import style from './controls.css?inline'
import {modules} from './index.js'

const paths = {
  palm:'M5 12V6a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v6-8a1.5 1.5 0 0 1 3 0v8-5a1.5 1.5 0 0 1 3 0v9l2-3q3-2 3 1l-4 8-4 2H9l-5-6-2-3q0-3 3-1l3 2',
  wand:'M3 21 15 9m-6 5 2 2M17 2l1.2 3.8L22 7l-3.8 1.2L17 12l-1.2-3.8L12 7l3.8-1.2ZM7 3v5M4.5 5.5h5M18 15v5m-2.5-2.5h5',
  hammer:'m4 20 9-10 2 2-9 10-2-2ZM8 6l6-4 7 7-4 5-9-8Zm4-2 7 7',
  summon:'M7 15 4 9l7-6 6 2 3 7-5 4-8-1ZM4 9l8-1 5-3m-5 3 3 8M2 17q9 6 20-1m-15 5h10',
  charge:'M1 13 5 9m14 5 4-4M12 1v3m0 16v3M4 20 18 4M6 6l12 12M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0',
  flash:'M3 8h7l-5 8h5l-2 6L22 9h-8l3-7L9 13h5M1 13h3m-2 6h4',
  tune:'M2 5h9m5 0h6M2 12h4m5 0h11M2 19h10m5 0h5M11 3h5v4h-5ZM6 10h5v4H6Zm6 7h5v4h-5Z',
  camera:'M3 6h12v12H3zm12 4 6-3v10l-6-3',
  truss:'M2 17 12 5l10 12H2m10 0V5m-7 9 7 3 7-3',
  timber:'M4 3h16v18H4ZM4 3l16 18M4 21 20 3M12 3v18',
  stone:'M2 4h20v16H2ZM2 9h20M2 15h20M8 4v5m8 0v6m-7 0v5',
  plaster:'M3 6h18v5H3Zm0 1H2v6h10v3m-1 0h2v6h-2Z',
  restyle:'M12 2 2 7l10 5 10-5ZM2 12l10 5 10-5M2 17l10 5 10-5',
  place:'M12 2 3 7v10l9 5 9-5V7l-9-5ZM3 7l9 5 9-5m-9 5v10',
  undo:'M3 10h11q6 0 6 6v3M3 10l6-6M3 10l6 6',
  close:'M5 5l14 14M5 19 19 5',
  star:'M12 1 15 9 23 12 15 15 12 23 9 15 1 12 9 9ZM12 8v8m-4-4h8'
}
const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]}"/></svg>`
const labels = {build:'Wizard building',spells:'Finger spells',impact:'Impact frames',flash:'Flash-step',clouds:'Mesh clouds',paper:'Ripped paper',ascii:'Symbols'}
const hot = [['palm','Palm'],['wand','Wand'],['hammer','Hammer'],['summon','Summon'],['charge','Charge'],['flash','Step']]
const finishes = [['truss','King-post'],['timber','Timber'],['plaster','Plaster'],['stone','Stone']]
const action = (id,label,hint='') => `<button type="button" data-action="${id}" title="${label}${hint?' · '+hint:''}" aria-label="${label}">${icon(id)}<span>${label}</span>${hint?' <kbd>'+hint+'</kbd>':''}</button>`

/** Shadow DOM confines the panel to its host, including keyboard events and theme styles. */
export function installSuiteControls({suite,canvas,standalone=false,hostSymbols=false,step,cameraToggle,cameraStatus,onToggle,onPanel,anchor='right',dayToggle}) {
  const host = document.createElement('div')
  host.id = 'spellcraft'
  const dom = host.attachShadow({mode:'open'})
  const ac = new AbortController(), opts = {signal:ac.signal}
  const el = q=>dom.querySelector(q)
  const all = q=>Array.from(dom.querySelectorAll(q))
  const loadout = hot.map(([id,label],i)=>action(id,label,standalone?String(i+1):'')).join('')
  dom.innerHTML = `<style>${style}</style>
    <div class="deck ${standalone?'standalone':'overlay'} ${anchor}" data-suite>
      <div class="top">${dayToggle?'<button type="button" data-action="day">Nightfall</button>':''}
        ${cameraToggle?action('camera','Track hand'):''}
        <button type="button" data-action="tune" aria-expanded="false" aria-controls="fx-panel" title="Rendering and spell controls · F7">${icon('tune')}<span>${standalone?'Effects':'Spellcraft'}</span></button>
      </div>
      <section id="fx-panel" class="panel" aria-label="Spellcraft controls" hidden>
        <div class="heading"><h2>Spellcraft</h2>${action('close','Close')}</div>
        <p class="eyebrow">INTERACTION</p>
        ${modules.map((id,i)=>`${i===4?'<p class="eyebrow">SCENE</p>':''}<label class="switch"><input type="checkbox" data-switch="${id}"><span>${id==='ascii'&&hostSymbols?'Material patterns':labels[id]}</span><i></i></label>`).join('')}
        <div class="settings" data-for="paper">
          <label>Palette<select data-setting="palette"><option value="parchment">Parchment</option><option value="eclipse">Eclipse</option><option value="fjord">Fjord</option></select></label>
          <label>Depth layers <input type="range" data-setting="bands" min="5" max="8" step="1"><output></output></label>
          <label>Fiber width <input type="range" data-setting="fiber" min="2" max="5" step=".5"><output></output></label>
        </div>
        <div class="settings" data-for="ascii">
          <label>Glyph size <input type="range" data-setting="cell" min="5" max="18"><output></output></label>
          <label>Pattern mix <input type="range" data-setting="structuralMix" min="${hostSymbols ? .05 : 0}" max="1" step=".05"><output></output></label>
        </div>
        <div class="settings" data-for="impact">
          <label>Accent<select data-setting="accent"><option value="cyan">Cyan</option><option value="crimson">Crimson</option></select></label>
          <label>Impact frames<input type="range" data-setting="frames" min="2" max="4"><output></output></label>
          <button type="button" data-action="impact">Test impact</button>
        </div>
        <div class="settings" data-for="build">
          <label>Blueprint<select data-setting="piece"><option value="stairs">Curved stairs</option><option value="chair">Chair</option><option value="table">Table</option><option value="wall">Wall</option></select></label>
          <div class="mini">${action('restyle','Restyle')}${action('place','Place')}${action('undo','Undo')}</div>
        </div>
        <div class="inline-hot">${loadout}</div>
        <div class="guide" data-for="spells">Raise index, middle and ring to summon. Pinch thumb to index or middle to charge, then flick open to fire.</div>
        <div class="foot"><button type="button" data-action="reset">All off</button><span>${suite.state.lean?'Mobile detail':'Full detail'}</span></div>
      </section>
      ${standalone?`<div class="reticle"></div>
        <nav class="work" aria-label="Construction" data-for="build">
          <button type="button" data-action="piece" title="Next blueprint · B">${icon('place')} <span>Curved stairs</span> <kbd>B</kbd></button>
          ${action('place','Place','F')}${action('restyle','Restyle','R')}${action('undo','Undo','U')}
        </nav>
        <nav class="hot" aria-label="Spells and tools">${loadout}</nav>`:''}
      <div class="radial" role="group" aria-label="Choose surface style" hidden>
        ${finishes.map(([id,label])=>action(id,label)).join('')}${action('close','Cancel')}
      </div>
      <div class="toast" role="status" hidden></div>
    </div>`
  document.body.append(host)
  const panel=el('.panel'),radial=el('.radial'),toggle=el('[data-action=tune]'),toast=el('.toast')
  const piece=el('[data-setting=piece]')
  let timer, lastCharge = false, lastCamera = false, busy = false
  const say = msg=>{
    if(!msg) return
    clearTimeout(timer)
    toast.textContent = msg
    toast.hidden = false
    timer = setTimeout(()=>{toast.hidden=true},2100)
  }
  function sync() {
    const st=suite.state
    for(const b of all('[data-switch]')) b.checked = st[b.dataset.switch]
    for(const b of all('[data-for]')) b.hidden = !st[b.dataset.for]
    for(const b of all('[data-setting]')) {
      const k=b.dataset.setting
      const value=k==='piece' ? st.wizard?.piece : st[k]
      if(value!=null) b.value = value
      if(b.nextElementSibling?.tagName==='OUTPUT') b.nextElementSibling.textContent=k==='structuralMix'?Math.round(b.value*100)+'%':b.value
    }
    if(standalone) el('[data-action=piece] span').textContent=piece.selectedOptions[0].textContent
    for(const b of all('[data-action]')) {
      const id=b.dataset.action
      if(['palm','wand','hammer'].includes(id)) b.setAttribute('aria-pressed',String(st.build && st.wizard?.tool===id))
      if(id==='charge') {
        lastCharge=!!st.wizard?.charging
        b.setAttribute('aria-pressed',String(lastCharge))
        b.querySelector('span').textContent = lastCharge?'Flick':'Charge'
        b.setAttribute('aria-label',lastCharge?'Flick':'Charge')
      }
      if(id==='camera') {
        const on=lastCamera=!!cameraStatus?.()
        b.setAttribute('aria-pressed',String(on))
        b.querySelector('span').textContent=busy?'Starting…':on?'Camera on':'Track hand'
      }
    }
  }
  function configure(changes) { suite.configure(changes); onToggle?.(suite.enabled,changes); sync() }
  function closeRing() {
    suite.wizard?.cancelSurface()
    radial.hidden=true
  }
  function show(open) {
    if(open && document.pointerLockElement===canvas) document.exitPointerLock()
    panel.hidden=!open
    onPanel?.(open)
    toggle.setAttribute('aria-expanded',String(open))
    if(open) {closeRing(); sync()}
  }
  const focus = ()=>{ if(document.pointerLockElement===canvas) document.exitPointerLock() }
  function run(id) {
    if(id==='tune') return show(panel.hidden)
    if(id==='close') { show(false);closeRing();return }
    if(id==='reset') {
      suite.disable()
      closeRing()
      onToggle?.(suite.enabled,{ascii:false})
      sync()
      return
    }
    if(id==='day') {
      el('[data-action=day]').textContent=dayToggle()?'Daybreak':'Nightfall'
      return
    }
    if(id==='camera') {
      if(busy) return
      busy=true
      sync()
      Promise.resolve().then(()=>cameraToggle()).then(()=>{
        if(cameraStatus?.() && !suite.enabled.spells) configure({spells:true})
      }).catch(err=>say(err.message)).finally(()=>{busy=false;sync()})
      return
    }
    if(id==='impact') return suite.impact()
    if(id==='flash') {
      if(!suite.enabled.flash) configure({flash:true})
      if(!step?.()) say('No clear landing here')
    } else if(id==='charge' || id==='summon') {
      if(!suite.enabled.spells) configure({spells:true})
      const wiz = suite.wizard
      if(id==='summon') wiz.summon()
      else if(wiz.getState().charging) wiz.flick()
      else wiz.charge()
    } else if(id==='piece') {
      piece.selectedIndex = (piece.selectedIndex+1)%piece.options.length
      suite.wizard?.setPiece(piece.value)
    } else if(['palm','wand','hammer'].includes(id)) {
      if(!suite.enabled.build) configure({build:true})
      suite.wizard.setTool(id)
    } else if(id==='restyle') {
      if(!suite.enabled.build) return
      if(suite.wizard.selectSurface()) {
        show(false)
        focus()
        radial.hidden=false
        el('.radial button').focus()
      }
    } else if(finishes.some(([key])=>key===id)) {
      suite.wizard?.restyle(id)
      closeRing()
    } else if(id==='place') suite.wizard?.place()
    else if(id==='undo' && !suite.wizard?.undo()) say('Nothing to undo')
    sync()
  }
  dom.addEventListener('click',e=>{
    const b=e.target.closest('[data-action]')
    if(b) { e.preventDefault();run(b.dataset.action) }
    e.stopPropagation()
  },opts)
  dom.addEventListener('input',e=>{
    const b=e.target
    if(b.dataset.switch) configure({[b.dataset.switch]:b.checked})
    if(b.dataset.setting==='piece') { suite.wizard?.setPiece(b.value); sync() }
    else if(b.dataset.setting) configure({[b.dataset.setting]:b.type==='range'?+b.value:b.value})
  },opts)
  for(const type of ['pointerdown','pointerup','wheel','contextmenu']) dom.addEventListener(type,e=>e.stopPropagation(),opts)
  const keys = {Digit1:'palm',Digit2:'wand',Digit3:'hammer',Digit4:'summon',Digit5:'charge',Digit6:'flash',KeyF:'place',KeyR:'restyle',KeyU:'undo',KeyB:'piece',KeyI:'impact'}
  window.addEventListener('keydown',e=>{
    if(host.hidden||e.altKey||e.metaKey||e.ctrlKey||e.repeat) return
    const code=e.code
    if(code==='Escape' && (!panel.hidden || !radial.hidden)) {e.stopImmediatePropagation();run('close');return}
    if(code!=='F7' && /INPUT|SELECT|TEXTAREA/.test(e.composedPath()[0]?.tagName)) return
    if(code==='F7' || (standalone && keys[code])) {
      e.preventDefault()
      e.stopImmediatePropagation()
      run(code==='F7'?'tune':keys[code])
    }
  },{...opts,capture:true})
  canvas.addEventListener('pointerdown',()=>{
    if(!panel.hidden) show(false)
    if(!radial.hidden) closeRing()
  },opts)
  sync()
  return {
    run,host,say,configure,sync,
    get busy() { return !radial.hidden || !panel.hidden },
    get radial() { return !radial.hidden },
    tick() { if(lastCharge!==!!suite.wizard?.getState().charging || lastCamera!==!!cameraStatus?.()) sync() },
    set visible(on) {host.hidden=!on; if(!on) run('close')},
    dispose(){ac.abort();clearTimeout(timer);host.remove()}
  }
}
