// H0 presentation only. UI choices cannot execute a beat, change an edition,
// authorize a role, or start a job. Explicit links use existing Genesis panels.
import {button,el,choice,download,fileButton} from '../controls.mjs'
import {selectedTierId} from '../tiers.mjs'
import {splitAllowed} from '../genie-core.mjs'
import {EMOTIONS,GUIDES,STYLES,PALETTES,LOCAL_PACK,drawPose,loadPair} from './boards.mjs'
import {parseBeat} from './beat.mjs'
import {projectWorld,offlineWorld,resolveAlias,WORLD_THEMES} from './world.mjs'
import {HOME,MEMORY,keyOf,regionNote,labelFor,recordFor,parentOf,description,routesFor,branchLayout,workspaceShot,placeMarkers} from './navigation.mjs'
import {createStage} from './stage.mjs'
import {createPress} from './ink.mjs'
import {makeLens} from './lens.mjs'
import {loadRelief} from './relief-pack.mjs'
import {reelDistance} from './scene-reel.mjs'
import {REST,step as sceneStep} from './scene.mjs'
import {createInputStream} from './input.mjs'
import * as THREE from 'spatial-three'
import {GLTFLoader} from 'spatial-loader'
import {createGodMount,packTemplateId,templatePackBytes} from './god-mount.mjs'
import {plainList,panelTruths,hubRects,godPlacement,nodeBox,HUB,PANEL_TRUTH} from './hub.mjs'
import {createWaitDriver,roleIdentity,waitTruth,waitWords} from './workspace.mjs'

const pad=i=>String(i).padStart(2,'0')
const text=(s,cls='')=>el('span',{className:cls},s)
const block=(cls,...children)=>el('div',{className:cls},...children)
const label=(b,s)=>{b.setAttribute('aria-label',s);b.title=s;return b}
const move=(value,delta,total)=>(value+delta+total)%total
const swatch=(name,selected,fn)=>el('button',{type:'button',onclick:fn,'aria-pressed':String(selected)},name)
const DETAILS=['Fine','Lean','Bold']
const initial={style:'3D',palette:'Engraved',detail:'Fine',guide:'poseidon',emotion:0,scene:4,theme:'plain'}
const validOption=(items,s,fallback)=>items.includes(s)?s:fallback
const readOptions=raw=>{
  const o=JSON.parse(raw)
  const g=GUIDES.find(g=>g.id===o.guide)||GUIDES[0]
  return {
    style:validOption(STYLES,o.style,initial.style),palette:validOption(PALETTES,o.palette,initial.palette),
    detail:validOption(DETAILS,o.detail,initial.detail),theme:validOption(WORLD_THEMES,o.theme,initial.theme),
    guide:g.id,scene:Number.isInteger(o.scene)&&g.frames[o.scene-1]?o.scene:g.first,
    emotion:Number.isInteger(o.emotion)&&EMOTIONS[o.emotion]?o.emotion:0
  }
}

function renderPortrait(press,model){
  const {images,guide,emotion}=model
  const c=press.ctx
  press.resize({cols:90,rows:70,cw:6,ch:9})
  const w=c.canvas.width,h=c.canvas.height
  c.fillStyle='#06050d';c.fillRect(0,0,w,h)
  if(images){
    drawPose(c,images.portrait,guide,emotion,0,0,w,h)
  }
  press.print({palette:model.palette,exposure:1.58,plate:true,contrast:model.contrast})
}
function drawFrame(canvas,image,frame,palette,contrast){
  const press=createPress(canvas)
  press.resize({cols:100,rows:21,cw:6,ch:9})
  press.ctx.drawImage(image,...frame.print,0,0,600,189)
  press.print({palette,contrast,exposure:1.37,plate:true})
}
const sourceLine='ORCHARD DELIVERY\nINVOICE 235'
function pageProof(){
  const url='data:image/jpeg;base64,'+document.getElementById('room-source').content.textContent
  const figure=el('figure',{id:'orchard-scan'},el('img',{src:url,alt:'Page 2. Orchard Delivery, invoice 235.'}),
    el('figcaption',{},'text_then_scan.pdf · page 2'))
  const quote=el('blockquote',{},sourceLine)
  const link=button('Show source',()=>{
    figure.scrollIntoView({block:'nearest'})
    figure.tabIndex=-1
    figure.focus({preventScroll:true})
  })
  return block('roomProof',text('SYNTHETIC EXAMPLE','roomEyebrow'),figure,quote,link)
}

// observeSink: an option only the CALLER of createHomeRoom can pass (a test page that builds its own call). It
// receives the unverified observe function on open and null on close. Page script cannot reach this closure, so the
// product page, whose entry passes no sink, has no observe entry at all. Nothing here can produce a Live label.
export function createHomeRoom({state,coordinator,navigate,home,stop,pageTitle,observeSink=null}){
  // Keep the offline view in this tab. A different tab, or an authenticated
  // room, must not inherit durable device preferences from an older build.
  const viewKey='hexgenie.room.view'
  let options=initial
  if(!coordinator.isLive())try{
    const raw=sessionStorage.getItem(viewKey)
    if(raw)options=readOptions(raw)
  }catch{}
  let model,view,stage,modal,markers,portrait,liveTimer,input,artToken=0,worldToken=0
  let godMount=null,godKey='',uiKey='',uiDirty=true,uiPasses=0,lastWheel=0 // marker pass state, see layoutMarkers
  let lastWork=null,waitDriver=null // H3: the last Z3 cursor, and the read-only wait observer (workspace.mjs)
  let selection=HOME,region=null,zone='Z2',lastFrame=null
  let notice='' // the answer to the last typed command; report() runs every frame and must not wipe it
  let showing='' // 'task' or 'hand' while the stage demonstrates: a picture of work, never a job
  let coming=null // the guide chosen last, while he is still on his way: the room is about model.guide until he takes the stage
  let drawings=null // the pictures of one guide, fetched before the room turns to him
  let playing=false,playTimer=0,stopped=false,pendingTree=false
  // The local view latch contains no identity, task or dialogue. Reopening the
  // panel or reloading this tab cannot implicitly acknowledge the user's Stop.
  const stopKey='hexgenie.room.paused'
  try{stopped=sessionStorage.getItem(stopKey)==='1'}catch{}
  function pauseView(value){
    stopped=value
    try{
      if(value)sessionStorage.setItem(stopKey,'1')
      else sessionStorage.removeItem(stopKey)
    }catch{}
  }
  function syncPause(){
    view.dataset.paused=String(stopped)
    R.motion.hidden=!stopped
    R.connection.hidden=stopped
    for(const group of view.querySelectorAll('.roomLeft,.roomModes,.roomTheatre,.roomInstrument,.roomSymbols,.roomRail,.roomFilm')){
      group.inert=stopped
    }
    if(stopped){
      R.retry.hidden=true
      R.status.textContent='Motion stopped'
    }
    syncWork() // a stopped room offers no way back
  }
  const R={}
  function remember(){
    const {style,palette,detail,emotion,world}=model,guide=coming??model.guide,scene=coming?.first??model.scene
    options={style,palette,detail,guide:guide.id,emotion,scene,theme:world.theme}
    if(!coordinator.isLive())try{sessionStorage.setItem(viewKey,JSON.stringify(options))}catch{}
  }
  function openDialog(title,...content){
    endPerformance()
    if(modal.open)modal.close()
    const x=label(button('[ × ]',()=>modal.close()),'Close '+title)
    modal.replaceChildren(block('roomDialogHead',el('h3',{id:'roomDialogTitle'},title),x),...content)
    modal.showModal()
  }
  function dismiss(){
    if(modal?.open)modal.close()
    modal?.replaceChildren()
  }
  function report(info,anchors){
    const shows=i=>i?.actual+' '+(i?.absent??''),changed=shows(lastFrame)!==shows(info)
    lastFrame=info
    if(changed){                                              // 3D and the drawings show different things, or nothing
      const at=markers.contains(document.activeElement)&&document.activeElement.dataset.anchor
      syncBeacons()
      if(at)Array.from(markers.children).find(b=>b.dataset.anchor===at)?.focus()
    }
    if(coming&&info.actual!=='3D')queueMicrotask(settle)      // nobody can walk in any more
    view.dataset.mode=info.actual;view.dataset.source=info.source
    view.dataset.frames=String(info.frames)
    const grid=info.cols+' × '+info.rows
    const density=' · '+info.distinct+' glyphs'
    if(R.resolution.textContent!==grid)R.resolution.textContent=grid
    if(R.density.textContent!==density)R.density.textContent=density
    const status=model.stopped?'Motion stopped':notice?notice:info.reason?
      info.reason+(info.actual!==model.style?' · showing '+info.actual:''):model.artError?'Sheet unavailable · local forms':''
    if(R.status.textContent!==status)R.status.textContent=status
    R.retry.hidden=!info.reason||model.stopped
    updateShow()
    R.portraitButton.disabled=!!info.absent?.includes('guide')
    R.lens.paint()
    layoutMarkers(anchors)
    syncTruth()
  }
  function beacon(id,title,fn,accessible=title){
    const b=label(button('',fn,'roomBeacon'),accessible)
    b.dataset.anchor=id
    b.append(el('span',{'aria-hidden':'true'},'◇'),text(title))
    return b
  }
  const propTitle=()=>(lastFrame?.actual??model.style)==='3D'?model.guide.carries:model.guide.frames[model.guide.prop-1].title
  function syncBeacons(){uiDirty=true
    if(model.nodes){
      markers.replaceChildren(...model.nodes.map(n=>beacon(n.id,n.title,
        ()=>zone==='Z0'?branch(n.id):select(n.id),n.id.startsWith('slot:')?n.title:n.title+' · '+n.hint)))
    }else if(model.focus!=='wide'||zone==='Z3'){
      markers.replaceChildren()
    }else{
      markers.replaceChildren(...(R.treeLink.disabled?[]:[beacon('tree','World tree',overview,'Explore World tree')]),
        ...(recordFor(model.world,MEMORY)?[beacon('book','Notes',()=>select(MEMORY),'Open Notes')]:[]),
        ...(lastFrame?.absent?.includes('prop')?[]:[beacon('prop',propTitle(),()=>setFocus('prop'),'Inspect '+propTitle())]),
        ...(lastFrame?.absent?.includes('guide')?[]:[beacon('guide',model.guide.name,()=>setFocus('guide'),'Focus on '+model.guide.name)]))
    }
    R.wide.hidden=model.focus==='wide'&&zone!=='Z3'
  }
  function setFocus(which){
    if(model.stopped)return
    settle()
    if(showing==='hand'||which!=='guide')endShow()
    model.focus=which
    if(model.nodes||zone==='Z3'){region=null;zone='Z2';selection=HOME;model.nodes=null}
    visit();sync()
  }
  function fetchDrawings(g){
    if(drawings?.g===g)return drawings
    const mine=drawings={g,pair:loadPair(g),relief:loadRelief(g),images:null}
    mine.pair.then(images=>{mine.images=images},()=>{})
    mine.relief.catch(()=>{})
    return mine
  }
  function loadArtwork(){
    const token=++artToken
    const {pair,relief,images:ready}=fetchDrawings(model.guide)
    drawings=null                    // the room holds them from here
    model.images=ready;model.artError=false;model.relief=null
    view.dataset.art=ready?'ready':'loading'
    view.dataset.relief='loading'
    relief.then(image=>{
      if(!view||token!==artToken)return
      model.relief=image
      view.dataset.relief='ready'
      if(model.style==='2.5D'||lastFrame?.actual==='2.5D')stage.invalidate()
    },()=>{
      if(!view||token!==artToken)return
      view.dataset.relief='missing'
      if(model.style==='2.5D'||lastFrame?.actual==='2.5D')stage.invalidate()
    })
    pair.then(images=>{
      if(!view||token!==artToken||ready)return
      model.images=images
      view.dataset.art='ready'
      syncArt();stage.invalidate()
    },()=>{
      if(!view||token!==artToken)return
      model.artError=true
      view.dataset.art='missing'
      if(model.focus==='scenes'){model.focus='wide';sync()}
      syncArt();stage.invalidate()
    })
  }
  function syncArt({face=true,strip=true}={}){
    const {guide,scene,emotion,images,palette,contrast}=model
    R.inspectScene.disabled=!images
    if(face){
      R.portrait.setAttribute('aria-label',guide.name+' · '+EMOTIONS[emotion]+(emotion?'':' · Calm illustration'))
      renderPortrait(portrait,model)
      R.emotion.value=String(emotion)
      R.poseNote.textContent=emotion===0?'Calm illustration':'Pose '+pad(emotion)+' / 10'
    }
    if(strip){
      R.scene.textContent=guide.frames[scene-1].title
      R.sceneNo.textContent=pad(scene)+' / 10'
      if(images)drawFrame(R.preview,images.prints,guide.frames[scene-1],palette,contrast)
      else R.preview.width=1
    }
    syncTruth()
  }

  function updatePerformance(){
    R.play.disabled=R.emotion.disabled=model.stopped
    R.play.textContent=playing?'End preview':model.reduced||model.calm?'Next pose':'Play poses'
    R.play.setAttribute('aria-pressed',String(playing))
    view.dataset.playing=String(playing)
  }
  // Demonstrations need the 3D guides themselves. Without them the ordinary guide picker is what remains.
  function updateShow(){
    const can=model.style==='3D'&&lastFrame?.actual==='3D'&&/^(glb|loading|scene)/.test(lastFrame.source)
    if(R.showLine.hidden===can)R.showLine.hidden=!can
    if(!can)return
    const still=model.reduced||model.calm,words={task:'Show task',hand:'Hand over',split:'Lightning split'}
    R.task.disabled=model.stopped||still
    R.hand.disabled=model.stopped
    R.split.hidden=model.guide.id!=='genie'&&showing!=='split'
    R.split.disabled=model.stopped||still||!splitAllowed(selectedTierId())
    R.task.title=still?'Motion is off':'A demonstration. No job is started.'
    R.split.title=!splitAllowed(selectedTierId())?'One body at this tier.':still?'Motion is off':'Split Genie into two gods via lightning strike.'
    for(const [kind,name] of Object.entries(words)){
      const b=R[kind],text=showing===kind?'End demo':name
      if(b.textContent===text&&b.ariaPressed)continue
      b.textContent=text
      b.setAttribute('aria-pressed',String(showing===kind))
    }
  }
  function updateShowing(kind){
    showing=kind
    view.dataset.showing=kind
    R.showNote.textContent=kind?'Demonstration · no job is running':''
    updateShow()
  }
  function showOver(kind){
    if(!view)return
    if(showing&&(!kind||kind===showing))updateShowing('')
    offerGodSlice()
  }
  // The stage says when it is over; ending it here shows the settled room at once.
  function endShow(){
    if(!showing)return
    if(view)updateShowing('')
    showing='';stage?.finish()
  }
  function perform(kind,guide){
    if(showing===kind){endShow();return true}
    endPerformance()
    if(!stage.perform(kind,guide))return false
    updateShowing(kind)
    return true
  }
  function showTask(){
    if(!perform('task')&&!model.stopped){notice='The guide is not ready yet.';stage.invalidate()}
    else clearNotice()
  }
  // Without motion, or without a 3D guide to receive it, handing over is simply choosing the other guide.
  function handOver(guide){
    dismiss()
    if(model.focus!=='wide'||zone!=='Z2')toRoom()
    if(perform('hand',guide))fetchDrawings(guide)
    else present(guide,guide.first,model.emotion,'STAGE_INTRO')
  }
  // Lightning Split (M11): Pantheon tier only; splits Genie into two gods (default Loki & Odin, matching 9445.mp4).
  function splitInto(godA,godB){
    dismiss()
    if(!splitAllowed(selectedTierId())){notice='One body at this tier.';stage.invalidate();return false}
    if(model.focus!=='wide'||zone!=='Z2')toRoom()
    const a=typeof godA==='string'?GUIDES.find(g=>g.id===godA):godA??GUIDES.find(g=>g.id==='loki')??GUIDES[0]
    const b=typeof godB==='string'?GUIDES.find(g=>g.id===godB):godB??GUIDES.find(g=>g.id==='odin')??GUIDES[1]
    if(!a||!b||a.id===b.id)return false
    if(perform('split',[a,b])){fetchDrawings(a);clearNotice();return true}
    if(!model.stopped){notice='Select Genie in 3D to demonstrate Lightning split.';stage.invalidate()}
    return false
  }
  // The stage is his now: the name, the pictures and the markers follow in one step.
  function takeOver(guide,kind){
    if(!view||(kind==='hand'&&showing!=='hand'))return
    if(coming===guide)setComing(null)
    if(guide!==model.guide)present(guide,guide.first,model.emotion,'STAGE_INTRO',true)
    remember()
  }
  function setComing(guide){
    coming=guide
    view.dataset.coming=guide?.id??''
    R.count.textContent=guide?'→ '+guide.name:pad(GUIDES.indexOf(model.guide)+1)+' / '+pad(GUIDES.length)
  }
  // Whatever else the user does now concerns the guide he chose, so the room does not wait for the walk.
  function settle(){
    if(coming)takeOver(coming)
  }
  function endPerformance(){
    settle();endDemo()
  }
  function endDemo(){
    endShow()
    if(!playing)return
    playing=false
    clearTimeout(playTimer);playTimer=0
    if(view)updatePerformance()
  }
  function onVisibility(){waitDriver?.hide(document.hidden);if(document.hidden)endPerformance()}
  function previewPoses(){
    if(playing){endPerformance();remember();return}
    if(model.stopped)return
    settle()
    if(model.reduced||model.calm){
      present(model.guide,model.scene,(model.emotion+1)%EMOTIONS.length,'FACE_SWAP')
      return
    }
    const initialPose=model.emotion
    let next=1
    playing=true
    function step(){
      if(!playing||!view||model.stopped||document.hidden||zone!=='Z2')return endPerformance()
      const last=next===EMOTIONS.length
      if(last)endPerformance()
      present(model.guide,model.scene,last?initialPose:next++,'FACE_SWAP',true)
      if(!last)playTimer=setTimeout(step,1550)
    }
    step()
  }
  function present(guide,scene,emotion,action,temporary=false){
    if(!temporary)endDemo()
    const result=parseBeat({version:2,action,god_id:guide.id,room_id:guide.frames[scene-1]?.id,
      emotion_index:emotion,camera_shot:'DESK_MEDIUM',dialogue:'',place:zone},
      {pack:LOCAL_PACK})
    if(!result.ok)return
    const changed=guide!==model.guide,from=model.emotion
    const strip=changed||model.scene!==scene
    Object.assign(model,{guide,scene,emotion:result.beat.emotion_index})
    if(changed)loadArtwork()
    if(!temporary)remember()
    syncArt({face:changed||from!==model.emotion,strip})
    // A new drawing must leave the user's focus, scroll and open seats
    // alone. Only a guide switch changes the names of the room markers.
    if(changed)sync({navigation:false,beacons:true})
    else{syncFrame();stage.invalidate()}
    if(action==='FACE_SWAP')stage.beginPose(from)
  }
  function switchGuide(index){
    dismiss()
    const guide=GUIDES[move(GUIDES.indexOf(coming??model.guide),index,GUIDES.length)]
    endDemo()
    if(stage.bring(guide)){setComing(guide);fetchDrawings(guide);remember();return}
    setComing(null)
    present(guide,guide.first,model.emotion,'STAGE_INTRO')
  }
  function setScene(index){
    settle()
    const delta=reelDistance(model.scene,index)
    dismiss();present(model.guide,index,model.emotion,'CHANGE_ROOM')
    stage.turn(delta)
  }
  function offerGodSlice(){
    if(!godMount||!model||showing==='hand'||coming||stage.cast.moving)return     // it opens the pack a second time: not while somebody walks
    const key=model.guide.id+'-'+model.detail
    if(key===godKey)return
    godKey=key
    const bytes=templatePackBytes(packTemplateId(model.guide.id,model.detail))
    godMount.offer(bytes,{god:model.guide.id,quality:model.detail==='Lean'?'lean':'full'}).then(state=>{
      if(!view||godKey!==key)return
      syncTruth()
    })
  }
  function style(name){
    if(!view||stopped||!STYLES.includes(name))return
    if(name!==model.style)settle()
    if(name==='3D'){
      stage.retry()
      if(godMount?.state.path!=='webgl2')godKey=''
    }else endShow()
    model.style=name
    remember();sync({navigation:false,beacons:true})
  }
  function palette(name){
    model.palette=name
    remember();syncArt();sync({navigation:false})
  }
  function saveText(){
    if(!lastFrame)return
    download('pantheon-'+model.guide.id+'.txt',stage.text())
  }

  function showFrames(){
    const {guide,images,scene}=model
    const buttons=guide.frames.map(f=>{
      const b=swatch('',scene===f.index,()=>setScene(f.index))
      b.append(text(pad(f.index)+'  '+f.title))
      if(images){
        const c=el('canvas',{'aria-hidden':'true'})
        drawFrame(c,images.prints,f,model.palette,model.contrast)
        b.prepend(c)
      }
      return b
    })
    openDialog(guide.name+' · Scenes & objects',block('roomGallery',...buttons))
  }
  function showReceivers(){
    if(showing==='hand')endShow()
    else showGuides('Hand the work to',handOver)
  }
  function showGuides(title,choose){
    const giving=typeof choose==='function'
    const buttons=GUIDES.map((g,i)=>{
      const b=swatch('',g===model.guide,()=>giving?choose(g):switchGuide(i-GUIDES.indexOf(model.guide)))
      b.disabled=giving&&g===model.guide
      b.append(text(pad(i+1),'roomEyebrow'),block('roomLine',el('strong',{},g.name),text(g.title)))
      return b
    })
    openDialog(giving?title:'Choose a guide',...(giving?[el('p',{},'A demonstration on the stage. No job is started or moved.')]:[]),block('roomPickers',...buttons))
  }
  function showDisplay(){
    const knobs=block('roomKnobs',
      choice('Symbol set',model.palette,PALETTES,palette),
      choice('Detail',model.detail,[['Fine','Fine'],['Lean','Lean 3D'],['Bold','Large glyphs']],x=>{
        model.detail=x;remember();stage.invalidate();offerGodSlice()
      }),
      choice('Map labels',model.world.theme,WORLD_THEMES,x=>refreshWorld(x)),
      el('p',{},'Drag the stage or use the arrow keys to look around. Home resets the view.'),
      fileButton('Save ASCII text',saveText),
      button('Reading settings',()=>navigate('settings')))
    openDialog('Display',knobs)
  }

  function routeButtons(id){
    return block('roomRoutes',...routesFor(id).filter(pageTitle).map(k=>button(pageTitle(k)+' ↗',()=>navigate(k))))
  }
  function showPlaces(){
    if(R.places.disabled)return
    // The list is data (hub.mjs plainList); this only draws it.
    const plain=plainList(model.world)
    const list=block('roomPlaceList')
    for(const group of plain.sections){
      const section=el('section',{},el('h4',{},group.label))
      for(const r of group.items){
        const b=button('',()=>select(r.id),r.child?'roomChild':'')
        b.dataset.slot=r.id
        b.append(text(keyOf(r.id)),text(r.title))
        if(r.plain!==r.title)b.append(text(r.plain,'roomPlain'))
        section.append(b)
      }
      list.append(section)
    }
    const controls=block('roomRoutes')
    for(const c of plain.controls){
      const b=button(c.label,c.id==='stop'?()=>{dismiss();stop()}:()=>select(c.placeId))
      b.dataset.control=c.id
      controls.append(b)
    }
    controls.append(button('Arcane Arena',openArena,'roomArena'),button('World Tree',openWorld,'roomArena'))
    openDialog('All places',list,controls)
  }
  // The arena is a place with its own page. The OS kiosk ships one page, so it has no door there.
  function openArena(){
    if(stopped||document.documentElement.hasAttribute('data-hg-kiosk'))return false
    location.href=location.protocol==='file:'?'Arena.local.html':'/arena'
    return true
  }
  function openWorld(){
    if(stopped||document.documentElement.hasAttribute('data-hg-kiosk'))return false
    location.href=location.protocol==='file:'?'../../../client/WorldTree.local.html':'/world'
    return true
  }
  function toRoom(){
    endPerformance()
    dismiss();selection=HOME;region=null;zone='Z2';model.focus='wide';model.nodes=null
    visit();sync()
  }
  function overview(){
    if(!view||stopped)return
    if(R.treeLink.disabled){
      pendingTree=R.connection.dataset.truth==='Connecting'
      return
    }
    endPerformance()
    dismiss();region=null;zone='Z0';model.focus='wide'
    model.nodes=branchLayout(model.world)
    visit();sync()
  }
  function branch(id){
    if(!model.world.regions.includes(id))return
    region=id;zone='Z1';model.focus='wide';model.nodes=branchLayout(model.world,id)
    visit();sync()
  }
  function select(id){
    endPerformance()
    const r=recordFor(model.world,id)
    if(!r)return
    if(r.id===HOME){toRoom();return}
    dismiss();selection=r.id;region=r.region;zone='Z3';model.focus='wide';model.nodes=null
    visit();sync()
  }
  // A new view or a new command answers the old notice; the frame this asks for rewrites the status line.
  function clearNotice(){if(notice){notice='';stage?.invalidate()}}
  function visit(){clearNotice();stage.visit()}
  function jump(s){
    if(!view||['stop','pause','cancel'].includes(s))return false
    clearNotice()
    if(stopped&&(['places','arena','world tree','notes','room home','backup_history','kernel_drivers'].includes(s)||
      resolveAlias(model.world,s)||/^[pd]\d\d$/.test(s))){
      R.motion.focus()
      return true
    }
    if(s==='places'){showPlaces();return true}
    if(s==='arena')return openArena()
    if(s==='world tree')return openWorld()
    if(s==='notes'){select(MEMORY);return true}
    if(s==='room home'){toRoom();return true}
    if(s==='split'){splitInto();return true}
    const resolved=resolveAlias(model.world,s)
    if(resolved){select(resolved.domainId||resolved.placeId);return true}
    const id=/^p\d\d$/.test(s)?'slot:place:'+s.toUpperCase():/^d\d\d$/.test(s)?'slot:domain:'+s.toUpperCase():''
    if(recordFor(model.world,id)){select(id);return true}
    if(['backup_history','kernel_drivers'].includes(s)||id){
      notice=R.status.textContent='Destination unavailable in this view.'
      return true
    }
    return false
  }
  function listSeats(container,place){
    const seats=model.world.positions.filter(p=>p.parent===place.id)
    if(!seats.length)return
    const d=el('details',{},el('summary',{},'Positions · '+seats.length))
    for(const s of seats)d.append(block('roomSeat',el('strong',{},s.title),
      text(s.job),text(s.lock+(s.advanced?' · advanced':''),'roomEyebrow')))
    container.append(d)
  }
  function updateLocation(){
    const w=model.world,side=R.location
    const record=recordFor(w,selection)
    const onTree=zone==='Z0'||zone==='Z1'
    R.guidePanel.hidden=zone!=='Z2'
    side.hidden=zone==='Z2'
    side.replaceChildren()
    R.trail.textContent=zone==='Z2'?'Home Room':zone==='Z0'?'World tree':zone==='Z1'?labelFor(region):record.title
    R.treeLink.textContent=zone==='Z2'?'World tree':'Home Room'
    R.treeLink.setAttribute('aria-label',R.treeLink.textContent)
    if(onTree){
      side.append(text(zone==='Z0'?'THE FOUR BRANCHES':regionNote(region),'roomEyebrow'),
        el('h3',{},zone==='Z0'?'World tree':labelFor(region)))
      const items=model.nodes.map(n=>{
        const b=button('',()=>zone==='Z0'?branch(n.id):select(n.id))
        b.append(el('strong',{},n.title),text(n.hint))
        return b
      })
      side.append(block('roomPickers',...items))
      if(region!==null)side.append(button('← World tree',overview))
    }else if(zone==='Z3'){
      const parent=recordFor(w,parentOf(w,record.id))
      side.append(text(keyOf(record.id)+' / '+labelFor(parent.region),'roomEyebrow'),
        el('h3',{},record.title))
      if(record.plain!==record.title)side.append(text(record.plain))
      side.append(el('p',{},description(record.id)))
      if(record.id===MEMORY)side.append(pageProof())
      if(record.parent)side.append(button('← '+parent.title,()=>select(parent.id)))
      else{
        const kids=w.domains.filter(d=>d.parent===parent.id)
        if(kids.length)side.append(block('roomPickers',...kids.map(d=>button(d.title+' →',()=>select(d.id)))))
      }
      side.append(routeButtons(record.id))
      listSeats(side,parent)
      side.append(button('← '+labelFor(parent.region),()=>branch(parent.region)))
    }
    side.append(R.workTruth);syncWait();syncWork()
    document.getElementById('place').textContent=R.trail.textContent.toUpperCase()
    R.panel.dataset.zoom=zone
    R.panel.dataset.slot=zone==='Z3'||zone==='Z2'?selection:''
    if(zone!=='Z2')side.scrollTop=0
  }

  function syncFrame(){
    const title=model.guide.frames[model.scene-1].title
    view.dataset.pose=EMOTIONS[model.emotion]
    view.dataset.scene=String(model.scene)
    R.scene.setAttribute('aria-label',title+' · Choose backdrop')
    R.canvas.setAttribute('aria-label',model.guide.name+' · '+EMOTIONS[model.emotion]+' · '+title)
    updatePerformance()
  }
  function sync({navigation=true,beacons=navigation}={}){
    const g=model.guide
    R.name.textContent=g.name
    R.role.textContent=g.title
    setComing(coming)
    R.symbol.textContent=model.palette
    view.style.setProperty('--room-light',g.light)
    view.style.setProperty('--room-shadow',g.shadow)
    view.dataset.guide=g.id
    view.dataset.focus=model.focus
    view.dataset.style=model.style
    model.workspace=zone==='Z3'?workspaceShot(selection):null;if(zone==='Z3')lastWork={selection,region}
    R.canvas.dataset.tilt=model.style==='3D'||model.style==='2.5D'?'yes':'no'
    for(const b of R.modes.children)b.setAttribute('aria-pressed',String(b.textContent===model.style))
    R.symbols.hidden=model.style!=='Extreme ASCII'
    R.lens.enable(!R.symbols.hidden&&!model.stopped)
    for(const b of R.symbols.querySelectorAll('[data-ink]'))b.setAttribute('aria-pressed',String(b.dataset.ink===model.palette))
    R.center.hidden=model.style==='2D'||model.style==='Extreme ASCII'
    R.inspectScene.hidden=zone!=='Z2'||model.focus==='scenes'
    R.inspectScene.disabled=!model.images
    R.instructions.textContent=model.style==='Extreme ASCII'?'Tap or use arrow keys to inspect symbols':model.style==='2D'?
      'Select a marker to explore':'Drag or use arrow keys to look around'
    if(model.focus==='scenes'&&model.style!=='Extreme ASCII')R.instructions.textContent='Select another scene to bring it forward'
    R.guideLink.textContent=routes[g.role??g.id][1]+' ↗'
    R.guideLink.hidden=R.places.disabled
    syncFrame()
    syncPause()
    if(navigation)updateLocation()
    if(beacons)syncBeacons()
    offerGodSlice()
    stage.invalidate()
  }
  function status(s){
    R.connection.textContent=s
    R.connection.setAttribute('aria-label',s)
    R.connection.dataset.truth=s;syncTruth()
  }
  async function refreshWorld(theme){
    const request=++worldToken
    clearTimeout(liveTimer)
    if(!coordinator.isLive()){
      model.world=offlineWorld(theme||options.theme)
      status('Local map')
    }else{
      status('Connecting')
      let done=false
      const fail=()=>{
        if(!view||request!==worldToken||done)return
        done=true
        // Never substitute a complete Pantheon menu for a failed authorized
        // read. Keep only the local Home view and retry affordance.
        const basic=offlineWorld('plain','butler')
        model.world={...basic,places:basic.places.filter(p=>p.id===HOME),
          domains:[],positions:[],controls:{}}
        pendingTree=false
        status('Map unavailable')
        R.places.disabled=R.treeLink.disabled=true
        toRoom()
      }
      liveTimer=setTimeout(fail,4000)
      try{
        const data=await coordinator.getSlotsWorld(theme)
        if(!view||request!==worldToken||done)return
        model.world=projectWorld(data)
        done=true
        clearTimeout(liveTimer)
        status('HIVE connected')
      }catch{fail();return}
    }
    R.places.disabled=R.treeLink.disabled=false
    if(!recordFor(model.world,selection)){
      selection=HOME
      if(zone==='Z3'){remember();toRoom();return}
    }
    if(pendingTree){pendingTree=false;remember();overview();return}
    if(zone==='Z0'||zone==='Z1')model.nodes=branchLayout(model.world,region)
    remember();sync()
  }
  const routes={image:['photo','Photo tool'],model3d:['pipeline3d','3D pipeline'],device:['mesh','Device mesh'],
    plan:['planning','Planning'],sound:['audio','Audio studio'],craft:['forge','Forge'],
    hera:['controls','Controls'],loki:['nle','Video studio'],
    genie:['onboarding','Welcome'],zeus:['workorders','Work orders'],brigid:['docs','Notes and docs'],ganesh:['office','Office'],
    thoth:['learning','Learning'],odin:['memory','Memory'],golem:['studio3d','3D studio'],pele:['gameforge','Game forge'],
    merlin:['inspect','Inspect'],iris:['comms','Mail and calendar'],sun_wukong:['work','Work'],anubis:['coverage','Coverage'],
    cerberus:['tiers','Tiers'],prometheus:['models','Model seats'],gaia:['setup','First steps'],atlas:['resources','Resources']}
  function reset(reason){
    endPerformance()
    if(reason==='stop'){pauseView(true);waitDriver?.observe({type:'stop_watching'});clearNotice()}
    pendingTree=false
    ++worldToken;clearTimeout(liveTimer)
    if(reason!=='stop'){
      options=initial;lastWork=null
      selection=HOME;region=null;zone='Z2'
    }
    if(!view)return
    dismiss()
    if(reason==='stop'){
      model.stopped=true
      R.lens.enable(false)
      stage.finish()
      stage.pause()
      updatePerformance()
      syncPause()
      return
    }
    // Genesis Home leaves this panel synchronously and disposes its stage.
    home()
  }
  function refresh(){
    if(!view)return
    Object.assign(model,{reduced:state.reduced,calm:state.calm,contrast:state.contrast})
    if(model.reduced||model.calm)endPerformance()
    updatePerformance()
    syncArt();stage.invalidate()
  }
  function close(){
    endPerformance();waitDriver?.stop();waitDriver=null
    pendingTree=false
    document.removeEventListener('visibilitychange',onVisibility)
    ++artToken;++worldToken
    clearTimeout(liveTimer);dismiss();clearNotice()
    godMount?.dispose();godMount=null;godKey=''
    stage?.dispose();stage=null;model=null;observeSink?.(null)
    view=null;markers=null;modal=null;lastFrame=null;portrait=null;input=null
    for(const k in R)delete R[k]
  }

  function resumeView(){
    if(!view||!stopped)return
    pauseView(false)
    model.stopped=false
    stage.resume();sync();refreshWorld(coordinator.isLive()&&R.places.disabled?undefined:model.world.theme)
  }
  // H4 input side: the InputSignal stream reaches the room only as view events
  // through the same navigation functions as the buttons. Proposals are counted
  // on the view's dataset and go nowhere.
  const INPUT_KEYS=['+','=','-','Pause','BrowserStop','MediaStop']
  function applyInput(out){
    if(!view)return
    view.dataset.proposals=String(input.proposals)
    if(out.type!=='event')return
    const {event,arg}=out
    if(event==='stop')return stop()
    if(event==='resume_view')return resumeView()
    if(stopped)return
    if(event==='input')return stage.invalidate()
    if(event==='jump')return select(arg.domainId||arg.placeId)
    let next=sceneStep({...REST,place:zone},event)?.place
    // A branch needs a chosen region; without one, zoom passes through it.
    if(next==='Z1'&&!region)next=event==='zoom_in'?'Z2':'Z0'
    if(!next||next===zone)return
    if(next==='Z0')overview()
    else if(next==='Z1')branch(region)
    else if(next==='Z2')toRoom()
    else if(selection!==HOME)select(selection)
  }
  function onInputKey(e){
    // Behind the stage and dialog handlers: only keys nobody else took.
    if(e.defaultPrevented||e.repeat||e.isComposing||e.ctrlKey||e.metaKey||e.altKey||!INPUT_KEYS.includes(e.key)||
      ['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return
    e.preventDefault()
    input.push('key','press',{key:e.key})
  }
  function open(){
    if(view)return view
    const live=coordinator.isLive()
    const world=offlineWorld(options.theme,live?'butler':'pantheon')
    selection=HOME;zone='Z2';region=null
    if(live){
      world.places=world.places.filter(p=>p.id===HOME)
      world.domains=[];world.positions=[];world.controls={}
    }
    const guide=GUIDES.find(g=>g.id===options.guide)??GUIDES[0]
    model={...options,world,guide,images:null,focus:'wide',stopped,
      reduced:state.reduced,contrast:state.contrast,calm:state.calm,
      nodes:null}
    R.connection=button(live?'Connecting':'Local map',()=>refreshWorld(),'roomStatus')
    if(!live)R.connection.title='Map from the saved HIVE catalog'
    else R.connection.title='Refresh the HIVE map'
    R.connection.dataset.truth=R.connection.textContent
    R.treeLink=button('World tree',()=>zone==='Z2'?overview():toRoom())
    R.places=label(button('All places',showPlaces),'All places');buildWork()
    R.places.disabled=R.treeLink.disabled=live
    R.trail=text('Home Room','roomTrail')
    R.modes=block('roomModes',...STYLES.map(n=>swatch(n,model.style===n,()=>style(n))))
    R.modes.setAttribute('role','group')
    R.modes.setAttribute('aria-label','View')
    R.canvas=el('canvas',{id:'roomCanvas',tabIndex:0,role:'img','aria-describedby':'room-instructions'})
    R.godHost=el('div',{id:'godSlice'})
    R.godHost.hidden=true
    R.godHost.style.cssText=HUB.css.godHost
    R.godLabel=el('span',{id:'godSliceLabel',role:'status',className:'roomMessage'})
    R.godLabel.style.cssText=HUB.css.godLabel
    R.wide=button('← Full room',()=>setFocus('wide'),'roomWide')
    markers=block('roomAnchors')
    R.resolution=text('')
    R.density=text('','roomDensity')
    R.grid=el('span',{className:'roomGrid'},R.resolution,R.density)
    for(const k of ['stage','guide','scene','work'])R[k+'Truth']=text('','roomTruth')
    R.status=el('span',{role:'status',className:'roomMessage'})
    R.retry=button('Retry 3D',()=>style('3D'))
    R.motion=button('Resume view',resumeView,'roomResume')
    R.retry.hidden=R.motion.hidden=true
    R.center=button('Recenter',()=>stage.centre())
    R.inspectScene=button('View scene',()=>setFocus('scenes'),'roomInspect')
    R.symbol=button(model.palette,showDisplay)
    R.symbol.title='Display and text export'
    R.symbol.setAttribute('aria-label','Display settings')
    R.sceneNo=text('','roomSequence')
    R.scene=button('',showFrames,'roomSceneName')
    R.preview=el('canvas',{'aria-hidden':'true'})
    const preview=label(button('',showFrames,'roomPreview'),'Browse scenes and objects')
    preview.append(R.preview)
    const previous=label(button('‹',()=>setScene(move(model.scene-1,-1,10)+1)),'Previous scene')
    const next=label(button('›',()=>setScene(move(model.scene-1,1,10)+1)),'Next scene')
    const strip=block('roomFilm',preview,block('roomFilmText',
      block('roomEyebrow',text('SCENE'),R.sceneNo),R.scene,R.sceneTruth),previous,next)
    R.instructions=el('small',{id:'room-instructions'})
    R.showNote=el('span',{role:'status',className:'roomShowNote'})
    const theatre=block('roomTheatre',R.canvas,markers,R.godHost,R.godLabel,R.wide,R.showNote)
    R.lensReadout=text('','roomLensReadout')
    R.lensReadout.setAttribute('role','status')
    R.glass=button('Lens',()=>R.lens.toggle())
    R.lens=makeLens(R.canvas,theatre,(...args)=>stage?.inspect(...args),s=>{
      R.lensReadout.textContent=s
      R.glass.setAttribute('aria-pressed',String(Boolean(s)))
      R.glass.textContent=s?'Close lens':'Lens'
    })
    R.canvas.onclick=e=>{
      if(!model||model.stopped||R.lens.point(e))return
      const anchor=stage.pick(e)
      if(model.focus==='scenes'&&anchor?.startsWith('scene:')){
        setScene(Number(anchor.slice(6)))
        return
      }
      if(anchor)Array.from(markers.children).find(b=>b.dataset.anchor===anchor)?.click()
    }
    const inks=PALETTES.map(name=>{
      const b=swatch(name,model.palette===name,()=>palette(name))
      b.dataset.ink=name
      return b
    })
    R.symbols=block('roomSymbols',...inks,R.glass,R.lensReadout,fileButton('Save .txt',saveText))
    R.symbols.setAttribute('role','group')
    R.symbols.setAttribute('aria-label','Extreme ASCII tools')
    const screen=block('roomScreen',theatre,
      block('roomInstrument',R.grid,R.stageTruth,R.instructions,R.inspectScene,R.center,R.symbol),
      R.symbols,
      block('roomAlert',R.status,R.retry,R.waitBox)) // the wait note sits under the stage, in view on a phone too
    R.portrait=el('canvas',{role:'img'})
    portrait=createPress(R.portrait)
    const portraitButton=R.portraitButton=label(button('',()=>setFocus('guide'),'roomPortrait'),'Inspect guide')
    portraitButton.append(R.portrait)
    R.name=button('',showGuides,'roomName')
    R.role=text('','roomRole')
    R.count=text('','roomSequence')
    const listButton=button('GUIDE',showGuides)
    const who=block('roomWho',block('roomEyebrow',listButton,R.count,
      label(button('‹',()=>switchGuide(-1)),'Previous guide'),
      label(button('›',()=>switchGuide(1)),'Next guide')),R.name,R.role)
    R.emotion=el('select',{'aria-label':'Expression',onchange:e=>present(model.guide,model.scene,+e.target.value,'FACE_SWAP')})
    EMOTIONS.forEach((title,i)=>R.emotion.add(new Option(title,String(i))))
    R.poseNote=text('','roomPoseNote')
    R.play=button('Play poses',previewPoses,'roomPlay')
    R.task=button('Show task',showTask,'roomPlay')
    R.hand=button('Hand over',showReceivers,'roomPlay')
    R.split=button('Lightning split',()=>splitInto(),'roomPlay');R.split.hidden=true
    R.showLine=block('poseLine roomShow',R.task,R.hand,R.split);R.showLine.hidden=true
    R.guideLink=button('',()=>navigate(routes[model.guide.role??model.guide.id][0]),'roomOpen')
    R.guidePanel=block('roomProfile',portraitButton,who,block('roomMood',
      el('label',{},text('EXPRESSION','roomEyebrow'),R.emotion),block('poseLine',R.poseNote,R.play),R.showLine),R.guideLink,R.guideTruth)
    R.location=block('roomLocation')
    const aside=el('aside',{className:'roomRail','aria-label':'Guide and workspace'},R.guidePanel,R.location)
    R.panel=block('roomComposition',screen,aside)
    const nav=el('nav',{className:'roomNav','aria-label':'Home Room navigation'},
      block('roomLeft',R.treeLink,R.places,button('Arena',openArena,'roomArena'),R.resumeWork),R.modes,block('roomRight',R.connection,R.motion,label(button('Stop',stop,'roomStop'),'Stop')))
    modal=el('dialog',{'aria-labelledby':'roomDialogTitle',className:'roomDialog'})
    modal.onclose=e=>{
      // A dismissed place list can contain household labels. Do not keep it
      // in the document, or clear a newer dialog opened in the same turn.
      if(!e.currentTarget.open)e.currentTarget.replaceChildren()
    }
    modal.onkeydown=e=>{if(e.key==='Escape')e.stopPropagation()}
    modal.onclick=e=>{if(e.target===modal){
      const r=modal.getBoundingClientRect()
      if(e.clientX<r.left||e.clientY<r.top||e.clientX>r.right||e.clientY>r.bottom)dismiss()
    }}
    view=el('section',{id:'homeRoom','aria-label':'Pantheon'},
      nav,R.panel,strip,modal)
    stage=createStage(R.canvas,()=>model,report,{onTaken:takeOver,onShow:showOver})
    godMount=createGodMount({host:R.godHost,labelEl:R.godLabel,view,THREE,GLTFLoader,onState:()=>syncTruth()})
    input=createInputStream({world:()=>model?.world??null,onOutput:applyInput})
    view.dataset.proposals='0'
    view.addEventListener('keydown',onInputKey);R.canvas.addEventListener('wheel',onWheel,{passive:false})
    document.addEventListener('visibilitychange',onVisibility)
    observeSink?.(e=>api.observe(e));sync();loadArtwork()
    if(!stopped)refreshWorld(live?undefined:options.theme)
    document.fonts.ready.then(()=>{uiDirty=true;stage?.invalidate()})
    return view
  }
  // Every panel says what its content is: live, fixture or unavailable. Panels
  // that already show their own words (the map status, the god slice label) only
  // get the machine-readable pair. Text is written only when it changes.
  function syncTruth(){
    if(!view||!R.stageTruth)return
    const t=panelTruths({map:R.connection.dataset.truth,art:view.dataset.art,frame:lastFrame,god:view.dataset.godSlice,zone})
    const hosts={map:R.connection,stage:R.stageTruth,guide:R.guideTruth,scene:R.sceneTruth,workspace:R.workTruth,godslice:R.godLabel}
    for(const [panel,host] of Object.entries(hosts)){
      const {truth,note}=t[panel]
      if(host.dataset.panelTruth!==truth)host.dataset.panelTruth=truth
      host.dataset.panel=panel
      if(host.classList.contains('roomTruth')){
        const words=PANEL_TRUTH[truth]+' · '+note
        if(host.textContent!==words)host.textContent=words
      }
    }
  }
  // The pointer twin of + and -: the wheel zooms one level, only while the stage
  // has focus so page scrolling is never taken, and at most 3 times a second.
  function onWheel(e){
    if(!input||stopped||document.activeElement!==R.canvas||e.ctrlKey||!e.deltaY)return
    e.preventDefault()
    const t=performance.now()
    if(t-lastWheel<300)return
    lastWheel=t
    input.push('pointer','wheel',{dy:Math.sign(e.deltaY)})
  }
  // The marker pass reads layout, so it runs only when something it depends on
  // changed. An actor-only frame repaints the picture and skips it. The floor is
  // the bottom of the reading band (hub.mjs), which a marker may not enter.
  function layoutMarkers(anchors){
    const labels=Array.from(markers.children),w=markers.clientWidth,h=markers.clientHeight
    const key=w+'x'+h+'|'+labels.map(b=>b.dataset.anchor+'='+b.textContent+'@'+(anchors[b.dataset.anchor]||[.5,.5]).map(n=>Math.round(n*1e3)).join(',')).join(';')
    if(!uiDirty&&key===uiKey)return
    uiDirty=false;uiKey=key;uiPasses++
    const measured=labels.map(b=>({point:anchors[b.dataset.anchor]||[.5,.5],w:b.offsetWidth,h:b.offsetHeight}))
    const layout=placeMarkers(measured,w,h,hubRects(w,h).reading.h)
    labels.forEach((b,i)=>{b.style.left=layout[i].x+'px';b.style.top=layout[i].y+'px';b.dataset.at=measured[i].point.map(n=>n.toFixed(4))})
    // The god slice takes the first corner no marker needs (hub.mjs godPlacement); none free: it is hidden, its label stays.
    const at=godPlacement(w,h,[...layout.map(p=>({x:p.x-p.hw,y:p.y-p.hh,w:2*p.hw,h:2*p.hh})),...measured.map(m=>nodeBox(m.point,w,h))])
    R.godHost.dataset.fit=at?'yes':'no'
    if(at)Object.assign(R.godHost.style,{right:'auto',bottom:'auto',left:at.x+'px',top:at.y+'px',width:at.w+'px',height:at.h+'px'})
  }
  // H3. Return to the last workspace: the cursor (place and its region) survives a pass through
  // the Home Room and comes back with the "Back to" button. + still stays in the Home Room (room.browser.test.mjs).
  // It is only ever a view move, through the same select() as the list.
  function enterWork(){
    const id=selection!==HOME?selection:lastWork?.selection
    if(id&&recordFor(model.world,id))select(id)
  }
  function syncWork(){
    if(!view||!R.resumeWork)return
    const r=lastWork&&recordFor(model.world,lastWork.selection)
    if(lastWork&&!r)lastWork=null // the remembered place left the world: forget it, no dead control
    R.resumeWork.hidden=zone!=='Z2'||!r||model.stopped||stopped
    if(r)R.resumeWork.textContent='Back to '+r.title
  }
  // H3 wait corridor, read-only. observe() takes what a harness reports about a surface:
  // {type:'utterance_end'|'launch'|'surface'|'surface_failed'|'stop_watching', role?, source?}.
  // The only things it can change are the words and the label in the Z3 panel.
  // TRUST: api.observe is page-reachable (the test hook, a future caller) so what it reports is never
  // verified and is labelled Fixture whatever its `source` says. observeVerified is the ONE place a
  // future authenticated bridge supplies verified observations; nothing calls it yet, so nothing is Live.
  function observeVerified(e){return view&&!stopped?waitDriver.observe(e,true):false} // H1a kiosk bridge goes here
  function buildWork(){
    R.resumeWork=button('Back',()=>enterWork(),'roomResumeWork');R.resumeWork.hidden=true
    const words=el('p',{className:'roomWaitWords'}),role=text('','roomEyebrow'),truth=text('','roomTruth')
    const done=button('Dismiss',()=>waitDriver.observe({type:'stop_watching'}))
    R.waitBox=block('roomWait',role,words,truth,done);R.waitBox.hidden=true;R.waitBox.setAttribute('aria-live','polite')
    Object.assign(R,{waitWords:words,waitRole:role,waitTruth:truth,waitDone:done})
    waitDriver=createWaitDriver({clock:()=>performance.now(),setTimer:(f,ms)=>setTimeout(f,ms),clearTimer:clearTimeout,onView:()=>syncWait()})
  }
  function syncWait(){
    if(!view||!R.waitBox||!waitDriver)return
    const v=waitDriver.view(),shown=zone==='Z3'&&v.phase!=='idle'&&v.phase!=='launching'&&!(v.phase==='ready'&&!v.corridorShown) // a fast surface flashes nothing
    view.dataset.wait=v.phase
    R.waitBox.hidden=!shown
    if(!shown)return
    const who=v.role===null?null:roleIdentity(v.role),t=waitTruth(v,{connected:coordinator.isLive()})
    R.waitBox.dataset.phase=v.phase
    R.waitWords.textContent=waitWords(v,who)
    R.waitRole.textContent=who?'Role · '+who.label:''
    R.waitRole.hidden=!who
    R.waitTruth.dataset.panel='wait';R.waitTruth.dataset.panelTruth=t.truth
    R.waitTruth.textContent=PANEL_TRUTH[t.truth]+' · '+t.note
    R.waitDone.hidden=!['chip','aborted','ready'].includes(v.phase)
    R.waitDone.textContent=v.phase==='chip'?'Stop watching':'Dismiss'
  }
  const api={open,close,reset,refresh,style,overview,jump,split:splitInto,
    observe:e=>view&&!stopped?waitDriver.observe(e):false,
    input:(source,kind,value,confidence)=>input?.push(source,kind,value,confidence)??null,
    get stats(){return lastFrame?{...lastFrame,idle:stage.idle&&!playing,asleep:stage.asleep&&!playing,showing,...stage.cast,uiPasses,wait:{phase:waitDriver.view().phase,timer:waitDriver.pending}}:null}}
  return api
}
