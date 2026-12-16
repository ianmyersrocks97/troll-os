import {createAsciiRenderer} from 'city/renderer/index.ts'
import {buildFixture} from 'city/renderer/fixtures.ts'
import {captureLayout} from 'city/renderer/grid.ts'
import {Grid} from '../widgets.mts'

async function start() {
  const canvas=document.querySelector('canvas')
  const status=document.querySelector('output')
  const button=document.querySelector('button')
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
    visible=value
    if(value) paint()
    else grid.clear(box)
    draw()
    status.value=value?'Offline fixture | card visible':'Offline fixture | city only'
  }
  renderer.setInterface(grid)
  show(true)
  button.onclick=()=>show(!visible)
  const step=document.createElement('button')
  step.textContent='Advance scene'
  let time=0
  step.onclick=()=>draw(time+=0.5)
  status.after(step)
  return {driver,renderer,grid,layout,gl,box,show,draw}
}
window.cardReady=start().catch(e=>{document.querySelector('output').value=e.message; throw e})
