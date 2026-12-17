import {guideStream,guideCard} from './guide.mjs'
import {createAsciiRenderer} from 'city/renderer/index.ts'
import {buildFixture} from 'city/renderer/fixtures.ts'
import {captureLayout} from 'city/renderer/grid.ts'
import {Grid} from '../widgets.mts'

async function start() {
  const canvas=document.querySelector('canvas')
  const status=document.querySelector('output')
  const button=document.querySelector('#toggle')
  const recording=document.querySelector('#recording')
  const back=document.querySelector('#back'), next=document.querySelector('#next')
  const caption=document.querySelector('#caption')
  const frames=__CAPTIONS__
  const panel={x:3,y:3,w:58,h:10}
  let cursor=-1
  const gl=canvas.getContext('webgl2',{antialias:false,alpha:false})
  const ext=gl?.getExtension('WEBGL_debug_renderer_info')
  const driver=ext && gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)
  if(!/SwiftShader/i.test(driver)) throw Error('Open with Chromium SwiftShader only')
  const renderer=createAsciiRenderer({canvas,quality:'full',stability:0})
  const width=960,height=540
  renderer.setCapture({width,height})
  await renderer.ready
  const {scene,camera,tick}=buildFixture('wet',width/height)
  const layout=captureLayout(width,height)
  const {cols,rows}=layout
  const grid=new Grid(cols,rows)
  const box={x:3,y:3,w:37,h:7}
  function paint(){
    const border='+'+'-'.repeat(box.w-2)+'+'
    const lines=[border,'HEXGENIE OS    /    LOCAL REPLAY','','CITY OF INVISIBLE WALLS','WO-05a   [##########]   READY','SYNTHETIC   /   EFFECTS OFF',border]
    lines.forEach((s,i)=>{
      grid.text(box.x,box.y+i,i===0||i===6?s:'| '+s.padEnd(box.w-4)+' |',{fg:[6,8,8,7,8,3,6][i],bg:1})
    })
  }
  function draw(t=0) {
    tick(t)
    renderer.setTime(t,t)
    renderer.render(scene,camera)
  }
  let visible=true
  function show(value) {
    if(cursor>=0) grid.clear(panel)
    cursor=-1
    document.querySelector('#guide').disabled=false
    recording.setAttribute('aria-pressed','false')
    back.disabled=next.disabled=true
    caption.textContent=''
    canvas.setAttribute('aria-label',value?'Offline ASCII city with a test card':'Synthetic ASCII street scene')
    visible=value
    if(value) paint()
    else grid.clear(box)
    draw()
    status.value=value?'Offline fixture | card visible':'Offline fixture | city only'
  }
  renderer.setInterface(grid)
  show(true)
  button.onclick=()=>show(!visible)
  function seek(index){
    if(index<0||index>=frames.length)return
    cursor=index
    const {task,blocker,artifact,stamp}=frames[index]
    const heading='FRAME '+(index+1)+' / '+frames.length+'     '+task.toUpperCase()
    const border='+'+'-'.repeat(panel.w-2)+'+'
    const lines=[border,'SESSION 15    /    VERIFIED REPLAY',heading,'',blocker,artifact,'',stamp,'G1 BLOCKED     /     REDACTED     /     EFFECTS OFF',border]
    lines.forEach((line,i)=>{
      if(line!==border&&line.length>panel.w-4)throw Error('Caption overflow')
      grid.text(panel.x,panel.y+i,line===border?line:'| '+line.padEnd(panel.w-4)+' |',{fg:[6,6,7,8,8,8,8,3,6,6][i],bg:1})
    })
    draw()
    button.disabled=true
    document.querySelector('#guide').disabled=true
    recording.setAttribute('aria-pressed','true')
    back.disabled=index===0
    next.disabled=index===frames.length-1
    canvas.setAttribute('aria-label','Synthetic city behind a redacted Session 15 replay')
    status.value='Session 15  /  G1 blocked  /  '+(index+1)+' of '+frames.length
    caption.textContent=[__REPLAY_LABEL__,heading+'    '+stamp,blocker,artifact].join('\n')
  }
  recording.onclick=()=>{
    if(cursor<0)seek(0)
    else {button.disabled=false;show(visible)}
  }
  back.onclick=()=>seek(cursor-1)
  next.onclick=()=>seek(cursor+1)
  let time=0
  document.querySelector('#step').onclick=()=>draw(time+=0.5)
  const guide=document.querySelector('#guide')
  const advance=document.querySelector('#advance')
  const cancel=document.querySelector('#cancel')
  let active=null
  // The caller feeds an ordered C1 stream. No window message or transport is opened.
  function attachGuide(simulated=false) {
    if(active || cursor>=0) return null
    const receive=guideStream()
    const token={}
    active=token
    button.disabled=recording.disabled=true
    guide.setAttribute('aria-pressed','true')
    advance.disabled=cancel.disabled=!simulated
    return event=>{
      if(active!==token || simulated && event.truth!=='simulated')return false
      const lines=receive(event)
      if(!lines)return false
      guideCard(grid,box,lines)
      const state=lines[1].replace(/^[!X] /,'')
      const marker=lines[2].replace(/^>> /,'Current step: ')
      const progress=lines[3].replace(/^\[[#.]+\] /,'Progress ')
      caption.textContent=[lines[0],state,marker,progress,lines[4]].join('\n')
      status.value=lines[0]+' / '+state
      canvas.setAttribute('aria-label','ASCII Guide preview')
      if(['cancelled','failed','done'].includes(event.state)) {
        if([advance,cancel].includes(document.activeElement)) guide.focus()
        advance.disabled=cancel.disabled=true
      }
      draw()
      return true
    }
  }
  function detachGuide() {
    active=null
    guide.setAttribute('aria-pressed','false')
    button.disabled=recording.disabled=false
    advance.disabled=cancel.disabled=true
    show(visible)
  }
  let preview,seq,done
  function sample(state){
    preview({source:'demo',run:'guide',task:'preview',attempt:1,seq,state,truth:'simulated',
      kind:['render','verify','handoff'][seq],progress:{done,total:3}})
  }
  guide.onclick=()=>{
    if(active){detachGuide();return}
    preview=attachGuide(true)
    if(preview){done=seq=0;sample('running')}
  }
  advance.onclick=()=>{done++;seq++;sample(seq===3?'done':'running')}
  cancel.onclick=()=>{seq++;sample('cancelled');guide.focus()}
  document.addEventListener('keydown',event=>{
    if(event.key!=='Escape' || event.defaultPrevented || event.isComposing || !active || cancel.disabled)return
    event.preventDefault()
    cancel.click()
  })
  let lastForge=0, lastText=''
  function disconnectForge(){
    canvas.style.display='none'
    caption.textContent='Disconnected. Waiting for a verified Forge checkpoint.'
    status.value='Disconnected'
  }
  function restoreForge(){
    canvas.style.display=''
    caption.textContent=lastText
    status.value=lastForge?'Local Store / event '+lastForge:'Waiting for a Forge job'
  }
  function forgeSnapshot(event){
    if(active || cursor>=0 || event.source!=='forge' || event.truth!=='live' || event.seq<=lastForge)return false
    // Every poll carries the whole checked snapshot, including after a gap or lease change.
    const lines=guideStream()(event)
    if(!lines)return false
    lastForge=event.seq
    const heading='POSEIDON / LIVE / CPU'
    guideCard(grid,box,[heading,...lines.slice(1)])
    lastText=[heading,...lines.slice(1),'Event '+lastForge+' / models off'].join('\n')
    restoreForge()
    canvas.setAttribute('aria-label','Live Forge checkpoint over a synthetic city')
    draw()
    return true
  }
  return {driver,renderer,grid,layout,gl,box,show,draw,attachGuide,forgeSnapshot,disconnectForge,restoreForge}
}
window.cardReady=start().catch(e=>{document.querySelector('output').value=e.message; throw e})
