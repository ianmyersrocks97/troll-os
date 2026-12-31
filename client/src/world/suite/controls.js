import style from './controls.css?inline'
import {glyphLimits} from '../../../../scaffold/interface/genesis/arena/ascii/profiles.mjs'
import {modules} from './index.js'
import {materials} from '../../../../scaffold/interface/genesis/arena/ascii/semantic.mjs'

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
const modes = [
  ['standard','Standard'], ['realistic','AAA Realistic'], ['ascii','ASCII Multi-Scale'], ['paper','Ripped Paper'],
  ['pixel','3D Pixel Art'], ['hybrid','Hybrid Mask']
]
const materialNames = materials.map(({name, aliases},row) => ({
  row, name, id: String(row+1), search: [name,...(aliases ?? [])].join(' ').toLowerCase()
}))
const pixelDefaults = {
  pixelHeight:270,supersample:2,featureStrength:.85,texels:24,celBands:3,pixelPalette:'off',dither:false,
  aaaShadows:.85,aaaReflections:.78,aaaAtmosphere:.75,motionBlur:.55,
  dofStrength:0,dofFocus:10,dofRange:12,dofAutoFocus:true,
}
const percent = value => `${Math.round(100*Number(value))}%`
const meters = value => `${Number(value).toFixed(1)}m`
const action = (id,label,hint='') => `<button type="button" data-action="${id}" title="${label}${hint?' · '+hint:''}" aria-label="${label}">${icon(id)}<span>${label}</span>${hint?' <kbd>'+hint+'</kbd>':''}</button>`

/** Shadow DOM confines the panel to its host, including keyboard events and theme styles. */
export function installSuiteControls({suite,canvas,standalone=false,hostSymbols=false,gore=null,step,cameraToggle,cameraStatus,cameraRig=null,onCameraChange=null,onToggle,onPanel,anchor='right',dayToggle}) {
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
        <button type="button" data-action="tune" aria-label="Effects" aria-expanded="false" aria-controls="fx-panel" aria-keyshortcuts="F7" title="Rendering and spell controls · F7">${icon('tune')}<span>Effects</span></button>
      </div>
      <section id="fx-panel" class="panel" aria-label="Spellcraft controls" hidden>
        <div class="heading"><h2 id="effects-title">Effects</h2>${action('close','Close')}</div>
        <div class="modes" role="group" aria-label="Rendering mode">
          ${modes.map(([id,label])=>`<button type="button" data-mode="${id}" aria-pressed="false">${label}</button>`).join('')}
        </div>
        <div class="settings tuning" data-tuning="realistic">
          <h3>AAA Realistic tuning</h3>
          <label>Shadows &amp; AO <input type="range" data-setting="aaaShadows" min="0" max="1" step=".02"><output></output></label>
          <label>Reflections <input type="range" data-setting="aaaReflections" min="0" max="1" step=".02"><output></output></label>
          <label>Atmosphere <input type="range" data-setting="aaaAtmosphere" min="0" max="1" step=".02"><output></output></label>
          <label>Motion blur <input type="range" data-setting="motionBlur" min="0" max="1" step=".02"><output></output></label>
        </div>
        <div class="settings tuning" data-optics>
          <h3>Camera &amp; Depth of Field</h3>
          ${cameraRig?`<div class="perspective-row" role="group" aria-label="Camera perspective">
            <button type="button" data-perspective="first" aria-pressed="true">1st Person</button>
            <button type="button" data-perspective="third" aria-pressed="false">3rd Person</button>
          </div>
          <label>Action pullback <input type="range" data-camera-setting="pullback" min=".6" max="1.8" step=".05"><output></output></label>
          <label class="switch"><input type="checkbox" data-camera-setting="dynamicFraming"><span>Center action in frame</span><i></i></label>`:''}
          <label>Depth of field <input type="range" data-setting="dofStrength" min="0" max="1" step=".02"><output></output></label>
          <label class="switch"><input type="checkbox" data-setting="dofAutoFocus"><span>Auto-focus action</span><i></i></label>
          <label>Focus distance <input type="range" data-setting="dofFocus" min="1.5" max="60" step=".5"><output></output></label>
          <label>Focus range <input type="range" data-setting="dofRange" min="2" max="40" step=".5"><output></output></label>
        </div>
        <div class="settings tuning" data-for="paper">
          <h3>Paper tuning</h3>
          <label>Palette<select data-setting="palette"><option value="parchment">Parchment</option><option value="eclipse">Eclipse</option><option value="fjord">Fjord</option></select></label>
          <label>Depth layers <input type="range" data-setting="bands" min="5" max="8" step="1"><output></output></label>
          <label>Fiber width <input type="range" data-setting="fiber" min="2" max="5" step=".5"><output></output></label>
        </div>
        <div class="settings tuning" data-tuning="ascii">
          <h3>ASCII tuning</h3>
          <label>Type size <input type="range" data-setting="cell" min="5" max="9"><output></output></label>
          <label class="switch"><input type="checkbox" data-setting="fineSymbols"><span>Fine symbols</span><i></i></label>
          <label>Material pattern mix <input type="range" data-setting="structuralMix" min="0" max="1" step=".05"><output></output></label>
          <p class="field-note">At zero, use fine strokes or uncheck for the classic grid. Raising the mix switches to surface patterns.</p>
        </div>
        <details class="settings material-tuning" data-material-tuning>
          <summary>Material overrides <span data-override-count></span></summary>
          <label class="stacked" for="material-search">Find material<input id="material-search" type="search" autocomplete="off" spellcheck="false" placeholder="Name or ID, e.g. #42" data-material-search></label>
          <label class="stacked" for="material-row">Material<select id="material-row" data-material-row></select></label>
          <p class="field-note" data-material-status role="status"></p>
          <div data-material-fields>
            <label>Glyph scale (m) <input type="range" data-glyph="scale" min=".12" max=".264" step=".001"><output></output></label>
            <label>Glyph density <input type="range" data-glyph="density" min="0" max="1" step=".01"><output></output></label>
            <label data-tuning="hybrid">Hybrid layer <select data-hybrid-layer><option value="auto">Automatic</option><option value="ascii">ASCII</option><option value="paper">Ripped paper</option><option value="pixel">3D pixel art</option><option value="standard">Standard</option></select></label>
          </div>
          <div class="material-actions">
            <button type="button" data-action="reset-glyph">Reset material</button>
            <button type="button" data-action="reset-glyphs">Reset all glyphs</button>
          </div>
        </details>
        <div class="settings tuning" data-tuning="pixel">
          <h3>Pixel art tuning</h3>
          <label>Virtual resolution<select data-setting="pixelHeight" data-number><option value="270">480×270</option><option value="360">640×360</option></select></label>
          <label>Supersampling<select data-setting="supersample" data-number><option value="2">2×</option><option value="4">4×</option></select></label>
          <label>Feature preservation <input type="range" data-setting="featureStrength" min="0" max="1" step=".01"><output></output></label>
          <label>Texels per meter <input type="range" data-setting="texels" min="16" max="32" step="1"><output></output></label>
          <label>Cel bands<select data-setting="celBands" data-number><option value="3">3</option><option value="4">4</option></select></label>
          <label>Palette<select data-setting="pixelPalette"><option value="off">Off</option><option value="32">32 colors</option><option value="64">64 colors</option></select></label>
          <label>Cloud shadows <input type="range" data-setting="cloudShadowStrength" min="0" max="1" step=".01"><output></output></label>
          <label class="switch"><input type="checkbox" data-setting="orthoSnap"><span>Snap orthographic camera</span><i></i></label>
          <label class="switch"><input type="checkbox" data-setting="dither"><span>Dither</span><i></i></label>
        </div>
        <p class="eyebrow">INTERACTION</p>
        ${modules.filter(id=>id!=='ascii' && id!=='paper').map((id,i)=>`${i===4?'<p class="eyebrow">SCENE</p>':''}<label class="switch"><input type="checkbox" data-switch="${id}"><span>${id==='ascii'&&hostSymbols?'Material patterns':labels[id]}</span><i></i></label>`).join('')}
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
        ${gore?`<details class="settings material-tuning gore-lab" data-gore-panel>
          <summary>Gore physics <span data-gore-status role="status">Off</span></summary>
          <p class="field-note">Aim and press C to punch or E to slice. Turn on Grab, then hold a limb and pull, or drag across the floor. Carve works on the dummy and the block beside it. For crew, use Slice below. With Track hand on, pinch and pull. Only the dummy relays HIVE impacts.</p>
          <button type="button" data-gore="actors" aria-pressed="false">Monsters &amp; NPCs</button>
          <div class="material-actions">
            <button type="button" data-gore="spawn">Spawn dummy</button>
            <button type="button" data-gore="off" disabled>Clear &amp; stop</button>
          </div>
          <div class="gore-actions" hidden>
            ${[['grab','Grab'],['slice','Slice'],['tear','Tear'],['gib','Fracture'],['carve','Carve'],['splatter','Splatter']].map(([key,name])=>`<button type="button" data-gore="${key}">${name}</button>`).join('')}
          </div>
          <div data-haunt-panel hidden>
            <strong>Pair with HAUNT</strong> <span role="status" data-haunt-status></span>
            <p class="field-note">Start Case File on this PC. Use its console code to share dummy impacts during a live round.</p>
            <div class="material-actions">
              <input type="password" data-haunt-code autocomplete="off" maxlength="128" aria-label="HAUNT pairing code" placeholder="Pairing code" style="min-width:0;width:100%">
              <button type="button" data-haunt-pair>Pair</button>
            </div>
          </div>
        </details>`:''}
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
  const modeButtons=all('[data-mode]')
  const materialTuning=el('[data-material-tuning]'), picker=el('[data-material-row]')
  const materialStatus=el('[data-material-status]'), materialFields=el('[data-material-fields]')
  const glyphScale=el('[data-glyph=scale]'), glyphDensity=el('[data-glyph=density]')
  const layer=el('[data-hybrid-layer]'), overrideCount=el('[data-override-count]')
  const resetMaterial=el('[data-action=reset-glyph]'), resetMaterials=el('[data-action=reset-glyphs]')
  let timer, lastCharge = false, lastCamera = false, busy = false
  const say = msg=>{
    if(!msg) return
    clearTimeout(timer)
    toast.textContent = msg
    toast.hidden = false
    timer = setTimeout(()=>{toast.hidden=true},2100)
  }
  function filterMaterials(value) {
    const query=value.toLowerCase().trim()
    const id=query.match(/^(?:#|id\s*)?0*(\d+)$/)?.[1]
    const terms=query.split(/\s+/)
    const matches=materialNames.filter(material=>id ? material.id===id : terms.every(term=>material.search.includes(term)))
    const prior=picker.value
    picker.replaceChildren(...matches.map(({row,name,id})=>new Option(`#${id} · ${name}`,String(row))))
    if(matches.some(material=>String(material.row)===prior)) picker.value=prior
    picker.disabled=matches.length===0
  }
  function syncMaterial(st) {
    const row=picker.selectedIndex<0 ? -1 : Number(picker.value)
    const material=materials[row], override=st.glyphOverrides?.[row]
    const count=Object.keys(st.glyphOverrides ?? {}).length
    materialFields.hidden=!material
    resetMaterial.disabled=!override
    resetMaterials.disabled=!count
    overrideCount.textContent=count ? `${count} active` : ''
    const status=material ? (override ? 'Custom glyph settings' : 'Catalog glyph settings') : 'No matching materials'
    if(materialStatus.textContent!==status) materialStatus.textContent=status
    if(!material) return
    const limits=glyphLimits(row)
    glyphScale.min=limits.min
    glyphScale.max=limits.max
    glyphDensity.min=limits.minDensity
    glyphScale.value=override?.scale ?? material.glyphScale ?? .24
    glyphDensity.value=override?.density ?? material.density ?? 1
    glyphScale.nextElementSibling.textContent=Number(glyphScale.value).toFixed(3)
    glyphDensity.nextElementSibling.textContent=percent(glyphDensity.value)
    layer.value=st.hybridLayers?.[row] ?? 'auto'
  }
  function syncGore() {
    if(!gore)return
    const st=gore.status, spawn=el('[data-gore=spawn]')
    const actors=el('[data-gore=actors]')
    el('[data-haunt-panel]').hidden=!st.active || !!st.actors || st.busy
    el('[data-haunt-code]').hidden=!!st.paired
    if (!st.active || st.actors) el('[data-haunt-code]').value=''
    el('[data-haunt-pair]').textContent=st.paired?'Disconnect':'Pair'
    el('[data-haunt-status]').textContent=st.pairLabel || ''
    actors.disabled=st.busy
    actors.setAttribute('aria-pressed',String(!!st.actors))
    actors.textContent=st.actors?'Monsters & NPCs · On':'Monsters & NPCs'
    spawn.disabled=st.busy
    spawn.textContent=st.active && !st.actors?'New dummy':'Spawn dummy'
    el('[data-gore=off]').disabled=!st.active && !st.busy
    const actions=el('.gore-actions'), reveal=actions.hidden && st.active && !st.busy
    actions.hidden=!st.active || st.busy
    el('[data-gore=grab]').setAttribute('aria-pressed',String(!!st.grabbing))
    // Activation adds two rows below the spawn button. Keep those new
    // controls in view without moving the panel on later impacts.
    if(reveal && !panel.hidden && el('[data-gore-panel]').open) {
      actions.scrollIntoView({block:'nearest',inline:'nearest'})
    }
    el('[data-gore-status]').textContent=st.feedback
  }
  function sync() {
    syncGore()
    const st=suite.state
    const mode=st.mode ?? (st.hybrid ? 'hybrid' : st.pixelArt ? 'pixel' : st.realistic ? 'realistic' : st.ascii ? 'ascii' : st.paper ? 'paper' : 'standard')
    for(const b of modeButtons) b.setAttribute('aria-pressed',String(b.dataset.mode===mode))
    for(const b of all('[data-switch]')) b.checked = st[b.dataset.switch]
    for(const b of all('[data-for]')) b.hidden = !(st[b.dataset.for] || (b.dataset.for==='paper' && mode==='hybrid'))
    const hybrid=mode==='hybrid' || !!st.hybrid
    const ascii=mode==='ascii' || hybrid || !!st.ascii
    el('[data-tuning=realistic]').hidden=!(mode==='realistic' || st.realistic)
    el('[data-tuning=ascii]').hidden=!ascii
    el('[data-tuning=hybrid]').hidden=!hybrid
    el('[data-tuning=pixel]').hidden=!(mode==='pixel' || hybrid || st.pixelArt)
    materialTuning.hidden=!ascii
    for(const b of all('[data-setting]')) {
      const k=b.dataset.setting
      if(k==='fineSymbols') b.disabled=st.structuralMix>0
      if(k==='dofFocus') b.disabled=!!st.dofAutoFocus
      const value=k==='piece' ? st.wizard?.piece : st[k] ?? pixelDefaults[k]
      if(b.type==='checkbox') b.checked=!!value
      else if(value!=null) b.value=value
      if(b.nextElementSibling?.tagName==='OUTPUT') {
        const pctKeys=['structuralMix','featureStrength','aaaShadows','aaaReflections','aaaAtmosphere','motionBlur','dofStrength']
        const mKeys=['dofFocus','dofRange']
        b.nextElementSibling.textContent=pctKeys.includes(k) ? percent(b.value) : mKeys.includes(k) ? meters(b.value) : b.value
      }
    }
    if(cameraRig) {
      const persp=cameraRig.perspective
      for(const b of all('[data-perspective]')) b.setAttribute('aria-pressed',String(b.dataset.perspective===persp))
      for(const b of all('[data-camera-setting]')) {
        const k=b.dataset.cameraSetting
        const value=cameraRig[k]
        if(b.type==='checkbox') b.checked=!!value
        else if(value!=null) b.value=value
        if(b.nextElementSibling?.tagName==='OUTPUT') b.nextElementSibling.textContent=`${Number(b.value).toFixed(2)}×`
      }
    }
    syncMaterial(st)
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
    const returnFocus=!open && panel.contains(dom.activeElement)
    panel.hidden=!open
    onPanel?.(open)
    toggle.setAttribute('aria-expanded',String(open))
    if(open) {
      closeRing(); sync()
      panel.scrollTop=0
      el('[data-mode][aria-pressed=true]')?.focus({preventScroll:true})
    } else if(returnFocus && !host.hidden) toggle.focus({preventScroll:true})
  }
  const focus = ()=>{ if(document.pointerLockElement===canvas) document.exitPointerLock() }
  function run(id) {
    if(id==='tune') return show(panel.hidden)
    if(id==='close') { show(false);closeRing();return }
    if(id==='reset') {
      suite.disable()
      gore?.stop()
      closeRing()
      onToggle?.(suite.enabled,{mode:'standard',ascii:false})
      sync()
      return
    }
    if(id==='reset-glyph') return configure({resetGlyph:Number(picker.value)})
    if(id==='reset-glyphs') return configure({resetGlyph:'all'})
    if(id==='day') {
      el('[data-action=day]').textContent=dayToggle()?'Daybreak':'Nightfall'
      return
    }
    if(id==='camera') {
      if(busy) return
      busy=true
      sync()
      Promise.resolve().then(()=>cameraToggle()).then(()=>{
        if(cameraStatus?.() && !suite.enabled.spells && !gore?.active) configure({spells:true})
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
    const mode=e.target.closest('[data-mode]')
    const persp=e.target.closest('[data-perspective]')
    const fx=e.target.closest('[data-gore]')
    if (e.target.closest('[data-haunt-pair]') && gore) {
      const input=el('[data-haunt-code]'), code=input.value.trim()
      input.value=''
      gore.pair(code)
    }
    else if(fx && gore) {e.preventDefault();gore.action(fx.dataset.gore)}
    else if(persp && cameraRig) {
      e.preventDefault()
      cameraRig.setPerspective(persp.dataset.perspective)
      onCameraChange?.({perspective:cameraRig.perspective})
      sync()
    }
    else if(b) { e.preventDefault();run(b.dataset.action) }
    else if(mode) configure({mode:mode.dataset.mode})
    e.stopPropagation()
  },opts)
  dom.addEventListener('input',e=>{
    const b=e.target
    if(b===picker) syncMaterial(suite.state)
    else if('materialSearch' in b.dataset) { filterMaterials(b.value); syncMaterial(suite.state) }
    else if(b.dataset.glyph) configure({glyphOverride:{row:Number(picker.value),scale:Number(glyphScale.value),density:Number(glyphDensity.value)}})
    else if(b===layer) configure({hybridLayer:{row:Number(picker.value),layer:b.value}})
    else if(b.dataset.switch) configure({[b.dataset.switch]:b.checked})
    else if(b.dataset.cameraSetting && cameraRig) {
      const k=b.dataset.cameraSetting
      const val=b.type==='checkbox' ? b.checked : Number(b.value)
      cameraRig[k]=val
      onCameraChange?.({[k]:val})
      sync()
    }
    else if(b.dataset.setting==='piece') { suite.wizard?.setPiece(b.value); sync() }
    else if(b.dataset.setting) {
      const numeric=b.type==='range'||'number' in b.dataset
      configure({[b.dataset.setting]:b.type==='checkbox' ? b.checked : numeric ? Number(b.value) : b.value})
    }
  },opts)
  dom.addEventListener('keydown',e=>{
    if(/^F1[3-6]$/.test(e.code)) return
    if(panel.contains(e.target)) e.stopPropagation()
  },opts)
  for(const type of ['pointerdown','pointerup','wheel','contextmenu']) dom.addEventListener(type,e=>e.stopPropagation(),opts)
  const keys = {Digit1:'palm',Digit2:'wand',Digit3:'hammer',Digit4:'summon',Digit5:'charge',Digit6:'flash',KeyF:'place',KeyR:'restyle',KeyU:'undo',KeyB:'piece',KeyI:'impact'}
  window.addEventListener('keydown',e=>{
    if(/^F1[3-6]$/.test(e.code)) return
    if(host.hidden||e.altKey||e.metaKey||e.ctrlKey||e.repeat) return
    const code=e.code
    if(code==='Escape' && (!panel.hidden || !radial.hidden)) {e.preventDefault();e.stopImmediatePropagation();run('close');return}
    if(code!=='F7' && e.composedPath().includes(panel)) return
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
  for(const section of all('details'))section.addEventListener('toggle',()=>{
    if(section.open && !panel.hidden) section.scrollIntoView({block:'nearest'})
  },opts)
  filterMaterials('')
  sync()
  return {
    run,host,say,configure,sync,syncGore,
    get busy() { return !radial.hidden || !panel.hidden },
    get radial() { return !radial.hidden },
    tick() { if(lastCharge!==!!suite.wizard?.getState().charging || lastCamera!==!!cameraStatus?.()) sync() },
    set visible(on) {host.hidden=!on; if(!on) run('close')},
    dispose(){ac.abort();clearTimeout(timer);host.remove()}
  }
}
