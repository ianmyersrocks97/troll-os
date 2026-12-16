const $=id=>document.getElementById(id)
for(const [id,p] of Object.entries(profiles))$('level').add(new Option(p.name,id))
for(const [id,[name,skill]] of Object.entries(roles))$('role').add(new Option(skill+' / '+name,id))
$('level').onchange=draw
$('role').onchange=()=>{active='Skills';draw()}
const lifecycle=new View()
const timeline=$('time')
timeline.max=run.frames.length-1
timeline.value=timeline.max
let active='Map',cursor=cursorOf(run.final.tasks[0])
const update=mirror(document.querySelector('nav'),cmd=>{active=cmd;draw()})
function draw(){
  const frame=run.frames[Number(timeline.value)]
  const role=$('role').value
  const level=$('level').value
  const face=presenter(level,role,active==='Map')
  $('pose').textContent=face.pose+' '+face.name
  const revision=lifecycle.select([active,level,role].join('/'))
  lifecycle.report(revision,'data','ready')
  const stage=frame.tasks[0].kind
  if(Object.hasOwn(journeys,stage)) lifecycle.show(stage,0)
  else lifecycle.caption='Order recorded'
  $('stage').textContent=lifecycle.caption
  const cols=Math.max(24,Math.min(80,Math.floor($('detail').clientWidth/9.4)))
  const view=direct(frame,cursor,active==='Work orders'?3:0,
    {cols,rows:24,plain:$('plain').checked,kind:'desktop',showsPrivate:true})
  update(active,$('plain').checked)
  $('title').textContent=active
  $('source').textContent=['REPLAY',cursor.run,'simulated',new Date(frame.ts).toISOString(),frame.ageMs+' ms old','effects off'].join(' / ')
  const views={
    'Map':widget(view,cols),
    'Work orders':widget(view,cols),
    'Resources':[resourceCaption,...resources.map(resource)].join('\n\n'),
    'Controls':'Arrow keys move between commands. Enter selects.\n[ and ] change task. Use Replay to scrub.\nProvider offline. No work can be submitted.',
    'Forge':'Fixture only / execution unavailable',
    'Skills':['Role preview / provider offline','',...Object.entries(roles).map(([id,[name,skill,pose]])=>
      (id===role?'> ':'  ')+pose+' '+name+' / '+skill),'','Installed unknown / Loaded unknown','Permitted no / Routable no / Verified unknown'].join('\n')
  }
  $('detail').textContent=views[active]
}
document.addEventListener('keydown',e=>{
  if(e.key==='['||e.key===']'){
    cursor=stepCursor(run.frames[+timeline.value],cursor,e.key==='['?-1:1)
    draw()
  }
})
timeline.oninput=draw
$('plain').onchange=draw
window.addEventListener('resize',draw)
draw()
