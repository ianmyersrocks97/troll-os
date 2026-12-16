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
    recording.setAttribute('aria-pressed','false')
    back.disabled=next.disabled=true
    caption.textContent=''
    canvas.setAttribute('aria-label','Synthetic ASCII street scene')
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
  return {driver,renderer,grid,layout,gl,box,show,draw}
}
window.cardReady=start().catch(e=>{document.querySelector('output').value=e.message; throw e})
