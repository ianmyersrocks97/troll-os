// Charter: 3B offline / M4 stop / R7 + Q-H + Q-J (HANDSFREE_LEVEL = H0).
// Stage 1A, "the orb you can hold". Wires the living window (interaction 1),
// the owner's six touch-physics boards (2), the trail tool (3), connected cards (18), the
// four motion modes and the accessible paths (ability 9) into the existing
// engine through one hook object. Needs no language model and no network.
import {HOLD} from './hold-settings.mjs'
import {createSkin,BOARD_MATERIALS} from './touch-skin.mjs'
import {createLivingWindow} from './living-window.mjs'
import {MODES,MODE_LABELS,createGovernor,createPoseCache,poseKey,poseTime,shifter} from './motion-modes.mjs'
import {createArc,cropFrame,planTool,paintTool,frameShares} from './trail-tool.mjs'
import {createCards} from './card-springs.mjs'
import {el,p,h,row,button,choice,store,restored,say} from './controls.mjs'

const READING=['plain','standard'],TARGETS=['standard','large','largest']
const fallback={mode:'full3d',reading:'standard',target:'standard',haptic:true,shift:HOLD.tilt.shift,tilt:true,material:'jelly'}
export function readHoldPrefs(s){
  const v=JSON.parse(s)
  if(!MODES.includes(v?.mode)||!READING.includes(v.reading)||!TARGETS.includes(v.target)||typeof v.haptic!=='boolean'||!HOLD.tilt.shifts.includes(v.shift))
    throw Error('Invalid hold settings')
  // tilt (Stage 1B, Local control) & material (Focus 2): absent in earlier saved settings.
  if(Object.hasOwn(v,'tilt')&&typeof v.tilt!=='boolean')throw Error('Invalid hold settings')
  if(Object.hasOwn(v,'material')&&!BOARD_MATERIALS.includes(v.material))throw Error('Invalid hold settings')
  const out={mode:v.mode,reading:v.reading,target:v.target,haptic:v.haptic,shift:v.shift}
  if(Object.hasOwn(v,'tilt'))out.tilt=v.tilt
  if(Object.hasOwn(v,'material'))out.material=v.material
  return out
}
// Reading level changes the words, never the controls.
const COPY={
  standard:{
    intro:'Tilt the phone, or move the pointer on a computer, to look around the orb. Press, pull and release it; the jelly answers at once and snaps back with one tick.',
    keys:'Keyboard: focus the Genie. Arrow keys press and pull, Shift with an arrow flings, Enter releases. Every gesture also has a button below.',
    trace:'Trace an arc through the orb. Its letters leave along the arc and line up as a crop frame.',
    cards:'Pull a card. Its neighbours give a little and every card springs home when you let go. Arrow keys pull a focused card.',
    modes:'Motion modes change how the orb moves, never which controls you have.'},
  plain:{
    intro:'Tip the phone or move the mouse to look around the ball. Press it, pull it, let go.',
    keys:'Keys: pick the Genie. Arrows pull. Shift and an arrow throws. Enter lets go. Buttons below do the same.',
    trace:'Draw a line across the ball. Its letters make a frame for cropping.',
    cards:'Pull a card. The ones next to it move too. Let go and they go back.',
    modes:'Pick how much the ball moves. The buttons stay the same.'}
}
// Own-property lookups only: a key named "constructor" must not reach Object.prototype.
const DIRS=Object.freeze(Object.assign(Object.create(null),{ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}))
const dirOf=key=>Object.hasOwn(DIRS,key)?DIRS[key]:null
const CARDS=[['Tilt','Look around the orb'],['Press','Jelly with weight'],['Trace','An arc becomes a tool'],['Cards','A connected surface'],['Modes','3D, lean, 2.5D, still']]

export function createHold({doc=globalThis.document,view=globalThis,skin:given=null}={}){
  const prefs=restored('hold',readHoldPrefs,{...fallback})
  const knobs={...HOLD,tilt:{...HOLD.tilt,shift:prefs.shift}}
  const governor=createGovernor({chosen:prefs.mode==='still'?'still':prefs.mode})
  const poses=createPoseCache()
  const skin=given||createSkin({provider:prefs.material||'jelly'});skin.haptic=prefs.haptic
  let jellyLive=false,engine=null,api=null,tracing=false,planPending=false,tool=null,toolPoints=null,toolStale=false,toolStart=0,shares=null,live=null
  // The hold page is the only place the window, the jelly and the tool run.
  const onHold=()=>api?.state.page==='hold'
  const calm=()=>!!api?.state.reduced
  const active=()=>onHold()&&!calm()
  const arc=createArc(),scratch={}
  const win=createLivingWindow({view,doc,onChange:()=>engine?.wake(),allow:()=>prefs.tilt!==false})
  const save=()=>{const ok=store('hold',prefs);if(!ok)say('Hold settings apply to this session only.');return ok}
  const announce=text=>{if(live)live.textContent=text}
  function applyAccess(){
    const html=doc?.documentElement
    if(!html)return
    html.dataset.hgReading=prefs.reading
    html.dataset.hgTarget=prefs.target
    html.dataset.hgMotionMode=governor.active
  }
  // Engine hooks: called by engine.mjs each frame.
  const hooks={
    time(s){
      // Every hook checks page and motion itself, so stale state cannot draw.
      jellyLive=active()&&(skin.step(performance.now()),skin.live())
      return governor.active==='authored25d'?poseTime(s):s
    },
    input(events){
      // These are only events of the current generation (engine.mjs drops the
      // rest), and on Hold every one of them came through genie().
      if(!events.length||!onHold())return
      // Reduced motion and still: no jelly ripples or trail (they would never
      // move), so the skin is not fed. Tracing still works, drawn at once.
      if(!calm())skin.input(events)
      if(!tracing)return
      for(const e of events){
        if(e.type==='down'){arc.clear();arc.add(e.x,e.y)}
        else if(e.type==='move')arc.add(e.x,e.y)
        else if(e.type==='up'){planPending=true;tracing=false;syncTrace()}
        else if(e.type==='cancel')arc.clear()
      }
    },
    displace(x,y,sample){
      if(!jellyLive||!active()||governor.active==='still')return
      if(skin.displace(x,y,sample,-.6-win.x*.4,-.8-win.y*.4,scratch)===true)writes++
    },
    bake(ctx){
      if(governor.active!=='authored25d'||ctx.live||planPending)return null
      if(skin.live()||skin.trailLive())return null
      return poseKey({...ctx,character:ctx.shape,pose:Math.round(ctx.t*HOLD.poses.fps)%HOLD.poses.cycle})
    },
    poses,
    paint(cells,ctx){
      // Other pages never see the tool or the gash; the tool is re-planned on return.
      if(!onHold()){if(tool)toolStale=true;return}
      skin.unit=ctx.radius*ctx.cw
      // The board's lit gash, drawn in the orb's own glyphs at full light.
      if(!ctx.reduced&&!calm()&&skin.trailCount()){writes++;gash.cells=cells;gash.ctx=ctx;skin.eachTrail(paintGash);gash.cells=gash.ctx=null}
      if(planPending){
        planPending=false
        toolPoints=arc.points
        tool=planTool(toolPoints,cells,ctx,ctx);toolStale=false
        toolStart=ctx.now
        shares=frameShares(tool?.frame)
        refreshReadout(tool?null:'Trace a longer arc to make a crop frame.')
      }else if(tool&&(toolStale||tool.cols!==ctx.cols||tool.rows!==ctx.rows)){
        // New page visit or a new grid size: take the letters again from this
        // pass, on this grid, and show the frame finished.
        tool=planTool(toolPoints,cells,ctx,ctx);toolStale=false
        toolStart=ctx.now-HOLD.trail.flightMs
        refreshReadout()
      }
      if(tool&&++writes)paintTool(tool,cells,ctx.reduced?1:(ctx.now-toolStart)/HOLD.trail.flightMs,ctx.cols,ctx.rows)
    },
    shifter(ctx){
      win.step(ctx.now)
      return shifter(governor.active,{x:win.x,y:win.y},ctx,knobs)
    },
    frame(ms,now){
      // The governor runs on Hold with motion on only. Under reduced motion
      // nothing animates, so frame times say nothing about motion load; other
      // pages run at the chosen mode (sync() restores it on leaving Hold).
      if(!active())return
      const before=governor.active,after=governor.frame(ms,now)
      if(after!==before){
        applyAccess()
        announce('Motion: '+MODE_LABELS[after]+(MODES.indexOf(after)>MODES.indexOf(governor.chosen)?' · stepped down under frame pressure.':' · recovered.'))
        showMotion(false)
      }
    },
    get lean(){return governor.active==='lean3d'},
    get material(){return skin.provider},
    get page(){return api?.state.page??null},
    get still(){return governor.chosen==='still'},
    get stats(){
      return {mode:governor.chosen,active:governor.active,steps:governor.steps.length,...poses.stats,
        skin:skin.stats,view:{x:win.x,y:win.y,source:win.source,running:win.running,attached:win.attached,frozen:win.frozen,recentres:win.recentres},
        owner,pulling:owner==='keys',cardLoop:!!cardRaf,transient:transient(),resets:{...resets},writes,cards:cardNodes.map(n=>n.style.transform||''),motionNow:motionLine(),
        tool:shares?{...shares,letters:tool?.flights.length??0,grid:tool?tool.cols+'x'+tool.rows:null,
          cells:tool?(()=>{let a=Infinity,b=-Infinity,c=Infinity,d=-Infinity;for(const [x,y] of tool.edge){a=Math.min(a,x);b=Math.max(b,x);c=Math.min(c,y);d=Math.max(d,y)}return {c0:a,c1:b,r0:c,r1:d}})():null}:null,status:HOLD.status}
    }
  }
  // The gash painter, allocated once (no per-frame closures or arrays).
  const gash={cells:null,ctx:null}
  function paintGash(x,y,width){
    if(width<=0)return
    const {cells,ctx}=gash
    const c=Math.round(ctx.midX+x*ctx.radius-.5),r=Math.round(ctx.midY+y*ctx.radius/ctx.scale-.5)
    if(r<0||r>=ctx.rows)return
    const w=Math.max(1,Math.round(width*ctx.radius))
    for(let dc=-w;dc<=w;dc++){
      if(c+dc<0||c+dc>=ctx.cols)continue
      const i=c+dc+r*ctx.cols
      cells[i]=ctx.item(cells[i]?cells[i]%ctx.stride:ctx.literal('*'),7)
    }
  }
  // What motion is in force right now, and which control set it.
  function motionLine(){
    if(api?.state.reduced&&governor.chosen!=='still')return 'Motion: Reduced, set by Settings → Motion (or the system). The motion mode below applies when motion is on.'
    return 'Motion: '+MODE_LABELS[governor.active]+'.'
  }
  const describe=(s,n)=>'Crop frame · left '+Math.round(s.left*100)+'%, top '+Math.round(s.top*100)+'%, '+
    Math.round(s.width*100)+'% × '+Math.round(s.height*100)+'% of the stage · '+n+' letters from the orb.'
  let readout=null,traceButton=null
  function refreshReadout(note=null){if(readout)readout.textContent=note||(shares?describe(shares,tool?.flights.length??0):'No tool yet.')}
  function syncTrace(){if(traceButton){traceButton.setAttribute('aria-pressed',String(tracing));traceButton.textContent=tracing?'Tracing… drag on the Genie':'Trace a crop frame'}}
  function makeTool(points){arc.clear();for(const [x,y] of points)arc.add(x,y);planPending=true;engine?.wake()}

  // The Genie has one owner at a time: idle, pointer, keys or tap. Every
  // Genie event on Hold goes through genie(), which decides the transition.
  // A down from a new owner cancels the old owner's gesture (its contact, its
  // timer, its pull) first; events from anyone but the owner are dropped.
  let owner='idle',tapTimer=0
  const pos={x:0,y:0}
  function genie(e,from,gen=engine.generation){
    if(!onHold())return false
    if(e.type==='down'){
      if(owner!=='idle')engine.contact({type:'cancel'})
      clearTimeout(tapTimer);tapTimer=0;pos.x=pos.y=0
      owner=from
    }else if(owner!==from)return false
    // pointercancel is an exit like any other.
    if(e.type==='cancel'&&from==='pointer'){rest('pointercancel');return true}
    if(e.type==='up'||e.type==='cancel'){owner='idle';clearTimeout(tapTimer);tapTimer=0;pos.x=pos.y=0}
    engine.contact(e,gen)
    return true
  }
  // Gestures by key or switch: the same events a finger sends.
  const press=()=>{if(owner!=='keys')genie({type:'down',x:0,y:0},'keys')}
  const pull=(dx,dy)=>{press();pos.x=Math.max(-1.2,Math.min(1.2,pos.x+dx));pos.y=Math.max(-1.2,Math.min(1.2,pos.y+dy))
    genie({type:'move',x:pos.x,y:pos.y,axisX:pos.x,axisY:pos.y,pinch:0},'keys')}
  const release=(vx=0,vy=0)=>{if(owner==='keys')genie({type:'up',vx,vy},'keys')}
  // A switch or Enter on the Genie (main.mjs onclick): a short press. Its up
  // carries the generation it began in, so a reset in between makes it stale.
  function tap(){
    if(!genie({type:'down',x:0,y:-.24},'tap'))return
    const gen=engine.generation
    tapTimer=setTimeout(()=>{tapTimer=0;genie({type:'up',vy:2},'tap',gen)},230)
  }
  // The one reset path. Every exit comes here: page change, motion or mode
  // change, the tab hiding, blur, pointercancel, a width resize, a settings
  // rebuild. It brings every piece of transient hold state to rest wherever it
  // lives (this file, the engine's contact and queue, the skin, the window,
  // the cards) and cancels every timer and loop.
  // The made tool is not transient: it stays, and paint() re-plans it.
  const resets=Object.create(null)
  let writes=0 // displaced cells and painted layers, for tests: none may happen off Hold
  function rest(reason){
    resets[reason]=(resets[reason]||0)+1
    owner='idle';clearTimeout(tapTimer);tapTimer=0;pos.x=pos.y=0
    // The engine's contact lets go, its queue is dropped and the generation
    // moves on: events of any gesture begun before now are stale (main.mjs
    // pointer handlers, the tap timer, anything queued this frame).
    engine?.cancel()
    skin.reset();jellyLive=false
    win.freeze(false)
    for(const g of grips)g.start=g.last=g.key=null
    cards.reset()
    if(cardRaf){cancelAnimationFrame(cardRaf);cardRaf=0}
    cardLast=0
    for(const n of cardNodes)n.style.transform=''
    planPending=false;arc.clear()
    if(tracing){tracing=false;syncTrace()}
  }
  // Everything that must be at rest after an exit (tests read this). It reads
  // the real state wherever it lives, including the engine's.
  function transient(){
    const t=engine?.touch??{down:false,queued:0}
    return {owner,tapTimer:!!tapTimer,keysPull:!!(pos.x||pos.y),
      contactDown:t.down,queued:t.queued,
      down:skin.down,pending:skin.pending,ripples:skin.stats.ripples,trail:skin.trailCount(),jellyLive,
      frozen:win.frozen,cardHeld:cards.held>=0,cardGrip:grips.some(g=>!!(g.start||g.key)),cardLoop:!!cardRaf,cardsMoved:cardNodes.some(n=>!!n.style.transform),
      tracing,planPending}
  }
  const showMotion=(both=true)=>{
    const line=motionLine()
    if(both&&live&&live.isConnected)live.textContent=line
    doc?.querySelectorAll?.('.hold-motion-now').forEach(n=>n.textContent=line)
  }
  let wasOn=false,wasCalm=false,wasMode=governor.chosen
  // Called by main.mjs whenever the page or the motion setting changes.
  function sync(){
    const on=onHold(),quiet=calm(),mode=governor.chosen
    // Leaving Hold: other pages run at the chosen mode, not a stepped-down one.
    if(wasOn&&!on&&governor.active!==mode){governor.choose(mode);applyAccess()}
    if(on&&!quiet)win.attach();else win.detach()
    cards.still=quiet
    if(wasOn!==on||(on&&(wasCalm!==quiet||wasMode!==mode)))rest(wasOn!==on?'page':wasMode!==mode?'mode':'motion')
    wasOn=on;wasCalm=quiet;wasMode=mode
    showMotion()
  }
  const beats={
    press:()=>press(),
    drag:()=>pull(.45,-.12),
    fling:()=>{if(owner!=='keys')pull(.3,0);release(3.2,-1)},
    speaking:()=>api.signal('speak','Speaking · art test sequence.',{rate:16}),
    listening:()=>api.signal('listen','Listening · art test sequence.'),
    correction:()=>api.signal('failure','Correction · art test sequence.'),
    return:()=>{release();api.signal('rest','Back to the orb.')}
  }
  function keys(e){
    if(!onHold())return
    const dir=dirOf(e.key)
    if(dir){
      e.preventDefault()
      if(e.shiftKey){if(owner!=='keys')pull(dir[0]*.25,dir[1]*.25);release(dir[0]*3.5,dir[1]*3.5)}
      else pull(dir[0]*.15,dir[1]*.15)
    }else if((e.key==='Enter'||e.key===' ')&&owner==='keys'){e.preventDefault();e.stopPropagation();release()}
  }

  const cards=createCards(CARDS.length)
  let cardNodes=[],cardRaf=0,cardLast=0
  const grips=CARDS.map(()=>({start:null,last:null,key:null}))
  function cardLoop(now){
    cardRaf=0
    const dt=cardLast?(now-cardLast)/1000:0;cardLast=now
    const moving=cards.step(dt)
    cardNodes.forEach((n,i)=>{const o=cards.offset(i);n.style.transform=o.x||o.y?'translate('+o.x.toFixed(1)+'px,'+o.y.toFixed(1)+'px)':''})
    // Reduced or still: one frame per change, never a running loop.
    if(moving||(cards.held>=0&&!calm()))cardRaf=requestAnimationFrame(cardLoop);else cardLast=0
  }
  const wakeCards=()=>{cards.still=calm();if(!cardRaf)cardRaf=requestAnimationFrame(cardLoop)}
  function cardSurface(){
    const nodes=CARDS.map(([title,line],i)=>{
      const n=el('button',{type:'button',className:'hold-card'},el('b',{},title),el('span',{},line))
      n.setAttribute('aria-describedby','holdCardHelp')
      // This card's gesture lives in grips[i], so rest() and transient() reach it.
      const g=grips[i]
      n.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();n.setPointerCapture?.(e.pointerId);g.start=g.last={x:e.clientX,y:e.clientY,t:e.timeStamp};cards.pull(i,0,0);wakeCards()}
      n.onpointermove=e=>{
        if(!g.start)return
        const dt=Math.max(.008,(e.timeStamp-g.last.t)/1000)
        cards.pull(i,e.clientX-g.start.x,e.clientY-g.start.y,(e.clientX-g.last.x)/dt,(e.clientY-g.last.y)/dt)
        g.last={x:e.clientX,y:e.clientY,t:e.timeStamp};wakeCards()
      }
      n.onpointerup=n.onlostpointercapture=()=>{if(!g.start)return;g.start=g.last=null;cards.release();wakeCards()}
      n.onpointercancel=()=>{if(g.start)rest('pointercancel')}
      n.onkeydown=e=>{
        const d=dirOf(e.key)
        if(!d)return
        e.preventDefault()
        g.key=g.key||{x:0,y:0}
        g.key.x+=d[0]*HOLD.cards.keyStep;g.key.y+=d[1]*HOLD.cards.keyStep
        cards.pull(i,g.key.x,g.key.y,d[0]*HOLD.cards.keyStep*8,d[1]*HOLD.cards.keyStep*8);wakeCards()
      }
      n.onkeyup=e=>{if(g.key&&dirOf(e.key)){g.key=null;cards.release();wakeCards()}}
      // Focus leaving mid-pull lets go, as lifting a finger does.
      n.onblur=()=>{if(g.key||g.start||cards.held>=0||cardRaf)rest('blur')}
      // A switch (or Enter or Space) gives one tug: the card and its
      // neighbours yield at once and spring home.
      n.onclick=e=>{if(e.detail)return;cards.tug(i,HOLD.cards.tugPx,0);wakeCards()}
      return n
    })
    cardNodes=nodes
    return el('div',{className:'hold-cards',id:'holdCards'},...nodes)
  }

  function accessControls(){
    // Reading and target rebuild the cards: that is an exit too (SF-G4-3).
    const pick=(k,v)=>{if(k!=='mode'&&onHold())rest('settings');prefs[k]=v;save();applyAccess();api?.refresh();if(api?.state.page==='hold'||api?.state.page==='settings')api.navigate(api.state.page,false)}
    const haptic=el('input',{type:'checkbox',checked:prefs.haptic})
    haptic.onchange=()=>{prefs.haptic=skin.haptic=haptic.checked;save()}
    return [
      el('p',{className:'quiet hold-motion-now','aria-live':'polite'},motionLine()),
      choice('Motion mode',prefs.mode,MODES.map(m=>[m,MODE_LABELS[m]]),v=>{governor.choose(v);poses.clear();pick('mode',v)}),
      choice('Reading level',prefs.reading,[['standard','Standard'],['plain','Plain']],v=>pick('reading',v)),
      choice('Target size',prefs.target,[['standard','Standard'],['large','Large'],['largest','Largest']],v=>pick('target',v)),
      el('label',{className:'line'},'Tick when the jelly snaps back',haptic)
    ]
  }
  function panel(){
    const c=COPY[prefs.reading]
    live=el('p',{className:'quiet','aria-live':'polite',id:'holdLive'},motionLine())
    readout=el('p',{id:'holdTool','aria-live':'polite'});refreshReadout()
    traceButton=button('',()=>{tracing=!tracing;syncTrace();if(tracing)api.heart?.focus()});syncTrace()
    const frameInputs=['left','top','width','height'].map(k=>{
      const v=Math.round(((shares&&shares[k])??({left:.3,top:.3,width:.4,height:.4})[k])*100)
      const f=el('input',{type:'number',min:0,max:100,step:1,value:v,'aria-label':'Crop '+k+' (% of stage)'})
      return [k,f]
    })
    const fromNumbers=()=>{
      const n=Object.fromEntries(frameInputs.map(([k,f])=>[k,Math.max(0,Math.min(100,+f.value||0))/100]))
      const x0=n.left*2-1,y0=n.top*2-1,x1=x0+n.width*2,y1=y0+n.height*2
      if(!cropFrame([[x0,y0],[x1,y0],[x1,y1]]))return say('Choose a frame inside the stage.')
      makeTool([[x0,y0],[(x0+x1)/2,y0],[x1,y0],[x1,(y0+y1)/2],[x1,y1]])
    }
    const lean=(x,y)=>()=>win.lean(x,y)
    return [
      p(c.intro),p(c.keys,'quiet'),live,
      h('A living window'),
      row(button('Recentre',()=>{win.recentre();announce('View recentred.')}),
        button('Use tilt sensor',async()=>{announce(await win.request()?'Tilt sensor allowed. Tilt to look around.':'Tilt sensor not allowed. The pointer and buttons still work.')}),
        button('Lean left',lean(-1,0)),button('Lean right',lean(1,0)),button('Lean up',lean(0,1)),button('Lean down',lean(0,-1)),button('Centre',lean(0,0))),
      choice('Tilt strength (proposed)',String(prefs.shift),HOLD.tilt.shifts.map(s=>[String(s),(s*100).toFixed(1)+'% of width']),v=>{prefs.shift=knobs.tilt.shift=+v;save()}),
      h('Touch with weight'),
      choice('Physics board',skin.provider,[
        ['jelly','Jelly (wobble)'],['water','Pond (water)'],['paper','Paper (graph sheet)'],
        ['cloth','Quilt (cloth)'],['fire','Wood (fire embers)'],['crystal','Ice (crystal cracks)']
      ],v=>{
        rest('board');prefs.material=v;save()
        skin.setProvider(v).then(()=>engine?.wake())
        announce('Physics board: '+v+'.')
      }),
      p('Art test sequence: each step is also a switch path for the gesture.','quiet'),
      row(...Object.keys(beats).map(k=>button(k==='return'?'Return to orb':k[0].toUpperCase()+k.slice(1),beats[k]))),
      h('A trail that becomes a tool'),p(c.trace,'quiet'),
      row(traceButton,button('Clear tool',()=>{tool=toolPoints=null;shares=null;refreshReadout();engine?.wake()})),
      readout,
      el('fieldset',{className:'hold-frame'},el('legend',{},'Crop frame by numbers'),...frameInputs.map(([k,f])=>el('label',{className:'line'},k[0].toUpperCase()+k.slice(1)+' %',f)),
        button('Make crop frame',fromNumbers)),
      h('A connected surface'),p(c.cards,'quiet'),cardSurface(),
      p('Cards spring home from their own speed.','quiet'),
      h('Motion and access'),p(c.modes,'quiet'),...accessControls(),
      p('All motion numbers on this page are proposed starting values, not measurements.','quiet')
    ]
  }
  return {
    hooks,panel,accessControls,
    bind(a){
      api=a;engine=a.engine
      applyAccess()
      a.heart?.addEventListener('keydown',keys)
      // Focus leaving the Genie mid-pull lets go, as lifting a finger does.
      a.heart?.addEventListener('blur',()=>{if(onHold()&&(owner!=='idle'||skin.down))rest('blur')})
      // Freeze the view while a card is dragged (Master 4). Native pickers
      // can swallow pointerup, so they never freeze it.
      doc.addEventListener('pointerdown',e=>{if(e.target.closest?.('.hold-card'))win.freeze(true)},true)
      for(const type of ['pointerup','pointercancel','lostpointercapture'])doc.addEventListener(type,()=>win.freeze(false),true)
      // Off Hold there is nothing to bring to rest (SF-G4-2).
      doc.addEventListener('visibilitychange',()=>{if(doc.hidden&&onHold())rest('hidden')})
      // A width change (rotation, window resize) is an exit; a height-only
      // change is the phone's address bar and is not.
      let width=view.innerWidth
      view.addEventListener?.('resize',()=>{if(view.innerWidth!==width){width=view.innerWidth;if(onHold())rest('resize')}})
      const help=el('p',{id:'holdCardHelp',hidden:true},COPY.standard.cards)
      doc.body.append(help)
      sync()
    },
    sync,tap,
    // Local control (Stage 1B item 11): stop or allow reading the tilt sensor.
    get tiltAllowed(){return prefs.tilt!==false},
    allowTilt(on){prefs.tilt=!!on;const ok=save();if(!on&&win.source==='sensor'){win.recentre()}return ok},
    // main.mjs sends Genie pointer events here on Hold, with their gesture's generation.
    pointer:(e,gen)=>genie(e,'pointer',gen),
    get still(){return governor.chosen==='still'},
    get stats(){return hooks.stats},
    // The live cell buffer as text (tests and the Text page use engine.text()).
    get text(){return engine?.text()??null}
  }
}
