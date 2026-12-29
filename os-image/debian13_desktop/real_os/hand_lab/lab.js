'use strict'
;(() => {
const el = id => document.getElementById(id)
const {groups,functions} = JSON.parse(el('guide').textContent)
const project = el('project'), exercise = el('exercise'), marks = [...document.querySelectorAll('.mark')]
const video = document.querySelector('video'), canvas = document.querySelector('canvas'), ctx = canvas.getContext('2d')
const rows = groups.Everywhere, names = Object.fromEntries(rows.map(([key,name]) => [key,name]))
const matcher = createGestureMatcher(), history = []
const extra = {G27:'Raise both hands above your shoulders first.',G32:'Move your thumb in and out while holding two fingers up.',G37:'Close your hand as it moves.'}
for (const group of Object.keys(groups)) project.add(new Option(group,group))
for (const [id,name] of rows) exercise.add(new Option(id+'  '+name,id))
let stream, generation=0, last=-1, frame=0, hit=false, observed=new Set(), active=false, started=0, consecutive=0
const show = (key,text) => {el(key).textContent=text}
function choose(){
  const [id,name,how,result,guard,codes]=groups[project.value][exercise.selectedIndex]
  show('name',name); show('how',how+'. '+(extra[id]||'')); show('result',result);show('guard',guard);show('codes',codes)
  matcher.reset(); hit=false; observed.clear(); consecutive=0; started=performance.now()
  show('trial',active?'Try the movement now':'Ready for practice');el('trial').classList.remove('hit')
  show('hits','Waiting for movement');marks.forEach(b=>b.disabled=true)
}
project.onchange=exercise.onchange=el('retry').onclick=choose
for(const [id,n] of [['prev',-1],['next',1]])el(id).onclick=()=>{exercise.selectedIndex=(exercise.selectedIndex+n+40)%40;choose()}
function score(){
  el('save').disabled=el('undo').disabled=!history.length
  show('score',history.length+' trials / '+new Set(history.map(x=>x.target)).size+' of 40 gestures tried')
}
for(const b of marks)b.onclick=()=>{
  history.push({project:project.value,target:exercise.value,action:el('result').textContent,matched:hit,observed:[...observed],verdict:b.textContent})
  score();choose()
}
el('undo').onclick=()=>{history.pop();score()}
el('save').onclick=()=>{
  const a=document.createElement('a')
  a.download='Troll-Gesture-Trials.json'
  a.href=URL.createObjectURL(new Blob([JSON.stringify(history,null,2)],{type:'application/json'}))
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
function search(){
  const needle=el('search').value.trim().toLowerCase(), list=el('list')
  list.replaceChildren()
  const results=functions.filter(row=>row.join(' ').toLowerCase().includes(needle))
  show('count',results.length+' matches')
  for(const [group,key,name,...parts] of results){
    const line=document.createElement('div'),head=document.createElement('strong')
    head.textContent=key+' / '+group+' / '+name
    line.append(head,document.createElement('br'),parts.filter(Boolean).join(' | '));list.append(line)
  }
}
el('search').oninput=search
document.querySelector('details').ontoggle=e=>{if(e.target.open)search()}
let pending
async function models(){
  const bytes=id=>Uint8Array.from(atob(el(id).content.textContent),c=>c.charCodeAt(0))
  const url=(id,type='text/javascript')=>URL.createObjectURL(new Blob([bytes(id)],{type}))
  const vision=await import(url('mp-module'))
  const files={wasmLoaderPath:url('mp-loader'),wasmBinaryPath:url('mp-wasm','application/wasm')}
  const options=id=>({baseOptions:{modelAssetBuffer:bytes(id),delegate:'CPU'},runningMode:'VIDEO'})
  const hands=await vision.HandLandmarker.createFromOptions(files,{...options('mp-hand'),numHands:2})
  try{return {hands,body:await vision.PoseLandmarker.createFromOptions(files,options('mp-pose'))}}
  catch(error){hands.close();throw error}
}
function stop(message='Camera off.'){
  generation++;active=false;cancelAnimationFrame(frame)
  stream?.getTracks().forEach(t=>t.stop());stream=null;video.srcObject=null
  ctx.clearRect(0,0,canvas.width,canvas.height);el('idle').hidden=false
  el('start').disabled=false;el('stop').disabled=true;show('status',message)
  matcher.reset();show('hits','Camera off')
}
el('stop').onclick=()=>stop()
window.addEventListener('pagehide',()=>stop())
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()})
function tick(run,models,ms){
  if(run!==generation)return
  try{
    if(video.readyState>=2 && last!==video.currentTime){
      last=video.currentTime
      const points=models.hands.detectForVideo(video,ms).landmarks
      const mirror=p=>({...p,x:1-p.x})
      const pose=/^G2[67]$/.test(exercise.value)?models.body.detectForVideo(video,ms).landmarks[0]?.map(mirror):null
      const found=matcher.read(points.map(hand=>hand.map(mirror)),pose,ms)
      const w=canvas.width,h=canvas.height;ctx.clearRect(0,0,w,h)
      ctx.fillStyle='#81ffcf'
      for(const hand of points)for(const p of hand){ctx.beginPath();ctx.arc(p.x*w,p.y*h,w*.006,0,2*Math.PI);ctx.fill()}
      show('hits',found.map(id=>names[id]).join(' / ')||'No match yet')
      show('status',!points.length?'Show your hand in the frame':/^G2[67]$/.test(exercise.value)&&!pose?'Step back to show both shoulders':points.length+' hand'+(points.length===1?'':'s')+' in view')
      for(const id of found)observed.add(id)
      if(ms-started>350)marks.forEach(b=>b.disabled=false)
      consecutive=found.includes(exercise.value)?consecutive+1:0
      const still=/^G(0[1-5]|1[789]|2[0-3]|28|29|30|31)$/.test(exercise.value)
      if(!hit&&consecutive>=(still?3:1)){
        hit=true;el('trial').classList.add('hit');show('trial','Matched '+names[exercise.value]+'. Check your attempt below.')
      }
    }
    frame=requestAnimationFrame(t=>tick(run,models,t))
  }catch(error){pending=null;console.error(error);stop('Tracking stopped. Restart the camera to retry.')}
}
el('start').onclick=async()=>{
  if(!navigator.mediaDevices?.getUserMedia)return stop('Open this file in Firefox or Chrome with camera access enabled.')
  const run=++generation
  el('start').disabled=true;el('stop').disabled=false;show('status','Allow camera access when prompted.')
  try{
    const input=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:640},height:{ideal:480},facingMode:'user'},audio:false})
    if(run!==generation){input.getTracks().forEach(t=>t.stop());return}
    stream=input;stream.getVideoTracks()[0].onended=()=>{if(run===generation)stop('Camera disconnected.')}
    video.srcObject=input;await video.play()
    if(run!==generation)return
    el('idle').hidden=true;show('status','Loading local hand and shoulder tracking...')
    canvas.width=video.videoWidth;canvas.height=video.videoHeight
    pending??=models().catch(error=>{pending=null;throw error})
    const ready=await pending
    if(run!==generation)return
    active=true;last=-1;choose();frame=requestAnimationFrame(t=>tick(run,ready,t))
  }catch(error){
    if(run!==generation)return
    console.error(error);stop(error.name==='NotAllowedError'?'Camera permission denied. Allow access in browser settings and retry.':
      error.name==='NotFoundError'?'No camera found. Connect a camera and retry.':'Camera or local tracker unavailable. Close other camera apps and retry.')
  }
}
choose()
})()
