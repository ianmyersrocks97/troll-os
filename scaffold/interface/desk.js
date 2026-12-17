const $=id=>document.getElementById(id)
for(const [id,p] of Object.entries(profiles))$('level').add(new Option(p.name,id))
for(const [id,[name,skill]] of Object.entries(roles))$('role').add(new Option(skill+' / '+name,id))
$('level').onchange=draw
$('role').onchange=()=>{active='Skills';draw()}
let run=recordings[0]
const lifecycle=new View()
const timeline=$('time')
timeline.max=Math.max(0,run.frames.length-1)
timeline.value=timeline.max
let active='Map',cursor=run.final.tasks.length?cursorOf(run.final.tasks[0]):null
const update=mirror(document.querySelector('nav'),cmd=>{active=cmd;draw()})
function frameAt(i){
 return run.frames.length && i===run.frames.length-1?run.final:run.frames[i]
}
let prior=null
let cityOpen=false,streetIndex=0
function drawCity(frame){
  const available=run===recordings[3] && !!frame?.tasks.length
  if(!available)cityOpen=false
  $('city').hidden=!cityOpen
  $('openCity').setAttribute('aria-expanded',String(cityOpen))
  $('openCity').textContent=cityOpen?'Close City':'ASCII City / Session 15'
  if(!cityOpen)return
  const index=+timeline.value
  const event=frame.tasks.at(-1)
  const plain=$('plain').checked
  $('skyline').hidden=$('cityStep').hidden=plain
  if(!plain && $('skyline').src!==streets[streetIndex])$('skyline').src=streets[streetIndex]
  $('cityPosition').textContent='SESSION 15 / '+(index+1)+' OF '+run.frames.length+' / '+event.task.toUpperCase()
  $('cityBlocker').textContent=event.blocker
  $('cityArtifact').textContent=event.artifact
  $('cityStamp').textContent=new Date(frame.ts).toISOString()
  $('cityBack').disabled=index===0
  $('cityNext').disabled=index===run.frames.length-1
}
$('openCity').onclick=()=>{
  if(run!==recordings[3])recording(3)
  cityOpen=!cityOpen
  draw()
}
$('cityBack').onclick=()=>seek(+timeline.value-1)
$('cityNext').onclick=()=>seek(+timeline.value+1)
$('cityStep').onclick=()=>{streetIndex=(streetIndex+1)%streets.length;drawCity(frameAt(+timeline.value))}
function draw(){
  $('depths').hidden=!['Map','Work orders'].includes(active)
  if(active==='Work orders')$('depth').selectedIndex=3
  if(active==='Map'&&$('depth').selectedIndex===3)$('depth').selectedIndex=0
  const depth=$('depth').selectedIndex
  $('illustrate').hidden=depth!==2
  $('bench').hidden=active!=='Forge'
  const tab=$('tab').value
  $('graph').hidden=active!=='Forge'||tab!=='Workbench'
  $('filters').hidden=tab!=='Inventory'
  const frame=frameAt(+timeline.value)
  drawCity(frame)
  if(!frame?.tasks.length){
    for(const id of ['actions','guide','depths','bench','graph','portrait'])$(id).hidden=true
    $('start').hidden=false
    $('hint').textContent=''
    $('title').textContent=active
    $('stage').textContent='No data'
    $('pose').textContent='( - ) Offline'
    update(active,$('plain').checked)
    $('detail').textContent='No replay events / provider offline'
    $('source').textContent='REPLAY / simulated / age unknown'
    return
  }
  $('actions').hidden=run!==recordings[1]
  const targetIndex=nextStation(run.frames,+timeline.value)
  $('route').textContent=targetIndex<run.frames.length-1?'Jump to encounter':'Continue to unlock'
  $('route').disabled=targetIndex===+timeline.value
  const selected=frame.tasks.find(t=>JSON.stringify(cursorOf(t))===JSON.stringify(cursor))??frame.tasks[0]
  cursor=cursorOf(selected)
  $('station').selectedIndex=stations.indexOf(selected.kind)+1
  for(const option of $('station').options)option.disabled=option.index>=run.frames.length
  const tour=run===recordings[2]
  $('guide').hidden=!tour
  $('start').hidden=tour
  if(tour){
    $('hint').textContent=instruction(selected)
    $('back').disabled=+timeline.value<=0
    $('next').textContent=+timeline.value===run.frames.length-1?'Try Alpha export':'Next'
  }
  const role=$('role').value
  const level=$('level').value
  const face=presenter(level,role,active==='Map')
  const reaction=selected.state==='failed'||selected.state==='blocked'?'error':selected.state==='running'?'busy':'idle'
  const symbol=level==='butler'?reactions[reaction]:face.pose
  $('pose').textContent=symbol+' '+face.name
  $('portrait').textContent=portraits[face.id==='self'?(level==='genie'?'genie':'butler'):role].join('\n')
  $('portrait').hidden=$('plain').checked
  $('portrait').setAttribute('aria-label',face.name+' / '+reaction)
  const revision=lifecycle.select([active,level,role,timeline.value,JSON.stringify(cursor)].join('/'))
  lifecycle.report(revision,'data','ready')
  const stage=selected.kind
  if(selected.state==='done')lifecycle.caption=stage+' / complete'
  else if(selected.state==='blocked'||selected.state==='failed'){
    lifecycle.caption=selected.state+' / '+(selected.blocker||'reason unknown')
  } else if(Object.hasOwn(journeys,stage)) lifecycle.show(stage,frame.ts,false,1,revision)
  else lifecycle.caption=selected.blocker||stage+' / '+selected.state
  $('stage').textContent=lifecycle.caption+' / '+(lifecycle.can('provider')?'Provider ready':'Provider offline')
  const cols=Math.max(24,Math.min(80,Math.floor($('detail').clientWidth/9.4)))
  const view=direct(frame,cursor,active==='Work orders'?3:0,
    {cols,rows:24,plain:$('plain').checked,kind:'desktop',showsPrivate:true})
  update(active,$('plain').checked)
  $('title').textContent=active
  const recorded=run===recordings[3]
  $('tag').textContent=recorded?'REDACTED REPLAY / OFFLINE':'SIMULATED \u00b7 OFFLINE'
  $('source').textContent=['REPLAY',cursor.run,recorded?'verified receipts / '+(+timeline.value===0?'checkpoint time':'fault test time'):'simulated',new Date(frame.ts).toISOString(),'replay age '+(frame.ageMs===null?'unknown':frame.ageMs+' ms'),'effects off'].join(' / ')
  const views={
    'Map':depth===1?campaign(frame):depth===2?inspect(selected,$('template').checked):widget(view,cols)+'\n\n'+routes(frame),
    'Work orders':widget(view,cols)+'\n'+stationView({...frame,tasks:[selected]}),
    'Resources':[resourceCaption,...resources.map(resource)].join('\n\n'),
    'Controls':commands.join(' / ')+'\nF2 or hold the orb for 1 s. Release at center to cancel.\nArrow keys move between commands. Enter selects.\n[ and ] change task. Use Replay to scrub.\nProvider offline. No work can be submitted.',
    'Forge':tab==='Workbench'?workbench($('target').value,$('collapse').checked,$('replace').checked):tab==='Inspector'?card(meta):tab==='Recipe book'?recipeBook():tab==='Inventory'?inventory($('filter').selectedIndex):stationView({...frame,tasks:[selected]})+'\nOffline / execution unavailable',
    'Skills':['Role preview / provider offline','',...Object.entries(roles).map(([id,[name,skill,pose]])=>
      (id===role?'> ':'  ')+pose+' '+name+' / '+skill),'','Installed unknown / Loaded unknown','Permitted no / Routable no / Verified unknown'].join('\n')
  }
  $('detail').textContent=views[active]
}
document.addEventListener('keydown',e=>{
  if(frameAt(+timeline.value)?.tasks.length && (e.key==='['||e.key===']')){
    cursor=stepCursor(frameAt(+timeline.value),cursor,e.key==='['?-1:1)
    draw()
  }
})
wheel($('wheel'),$('pose'),$('menu'),commands,name=>{
  if(name==='Replay'){timeline.focus();return}
  if(name==='Inventory'){$('tab').value='Inventory';active='Forge'}else active=name
  draw()
})
for(const name of ['order',...stations])$('station').add(new Option(name))
function seek(index){
  index=Math.max(0,Math.min(index,run.frames.length-1))
  timeline.value=index
  const frame=frameAt(index)
  const task=frame && latestTask(frame)
  if(!task){cursor=null;draw();return}
  cursor=cursorOf(task)
  if(run===recordings[2]){$('level').value='pantheon';$('role').value=task.role}
  draw()
}
$('recording').onchange=()=>{
  const incoming=recordings[$('recording').selectedIndex]
  if(incoming===recordings[2]&&!prior)prior=[$('level').value,$('role').value]
  if(incoming!==recordings[2]&&prior){
    $('level').value=prior[0];$('role').value=prior[1];prior=null
  }
  run=incoming
  timeline.max=Math.max(0,run.frames.length-1)
  $('depth').selectedIndex=0
  active=run===recordings[1]?'Work orders':'Map'
  seek(run===recordings[0]?+timeline.max:run===recordings[1]?1:0)
}
function recording(i){$('recording').selectedIndex=i;$('recording').onchange()}
$('start').onclick=()=>{recording(2);$('next').focus()}
$('next').onclick=()=>{if(+timeline.value<run.frames.length-1)seek(+timeline.value+1);else{recording(1);$('route').focus()}}
$('back').onclick=()=>seek(Math.max(0,+timeline.value-1))
$('exit').onclick=()=>{recording(0);$('start').focus()}
$('station').onchange=()=>seek($('station').selectedIndex)
$('route').onclick=()=>seek(nextStation(run.frames,+timeline.value))
$('depth').onchange=()=>{active=$('depth').selectedIndex===3?'Work orders':'Map';draw()}
$('template').onchange=draw
for(const label of readiness)$('filter').add(new Option(label))
$('filter').onchange=$('tab').onchange=draw
$('target').onchange=$('collapse').onchange=$('replace').onchange=draw
timeline.oninput=()=>seek(+timeline.value)
$('plain').onchange=draw
window.addEventListener('resize',draw)
draw()
