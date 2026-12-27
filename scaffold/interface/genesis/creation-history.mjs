// Personal versions are links between completed Coordinator tasks. No second
// history, file cache, prompt, or profile token is kept in the browser.
import {button,el,p,row} from './controls.mjs'

const roses=new Map([
  ['rose','3D model'],['illustration','Illustration'],['film','Short film'],['game','3D game']
])
const explanations={
  rose:'The model builds each petal separately. Change the color to recolor the petals or change the count to rebuild their arrangement.',
  illustration:'The color and petal count set the design. The drawing is a PNG you can use in a new request.',
  film:'The renderer draws the rose frame by frame and encodes a silent MP4. Change its length in seconds.',
  game:'Your rose becomes the collectible in Night Garden. Save the HTML file and open it in a browser to play offline.',
  music:'Tempo sets the beat, mood guides the notes and duration sets the length. A new mix leaves this recording intact.',
  sculta:'Sculta builds the solid from the dimensions you reviewed. Change a measurement in millimeters to make a new version.'
}
const labels={petal_color:'Color',petal_count:'Petals',seconds:'Seconds',bpm:'BPM',mood:'Mood',
  width:'Width',depth:'Depth',height:'Height',diameter:'Diameter',wall:'Wall',holes:'Holes',
  hole_diameter:'Hole diameter',shape:'Shape',color:'Color',format:'Format'}

export function roseVariant(recipe,action){
  if(recipe?.version!==1||!roses.has(recipe.action)||!roses.has(action))throw Error('Choose a saved rose.')
  const {petal_count,petal_color,seconds}=recipe.params
  const params={petal_count,petal_color}
  if(action==='film')params.seconds=seconds??5
  return {version:1,action,params}
}

export function changes(before,after){
  if(!before||!after)return []
  const result=[]
  if(before.action!==after.action&&roses.has(before.action)&&roses.has(after.action)){
    result.push(roses.get(before.action)+' → '+roses.get(after.action))
  }
  for(const [key,label] of Object.entries(labels)){
    const a=before.params[key],b=after.params[key]
    if(a!==undefined&&b!==undefined&&a!==b)result.push(label+' '+a+' → '+b)
  }
  return result
}

export function personalVersions(source,tasks){
  if(!source?.profile_id||!source.recipe||source.circle_use_id)return []
  const rows=tasks.filter(t=>t.kind==='intent'&&t.state==='done'&&t.outputs?.length&&
    t.profile_id===source.profile_id&&t.recipe&&!t.circle_use_id)
  if(!rows.some(t=>t.id===source.id))return []
  const edges=new Map(rows.map(t=>[t.id,[]]))
  for(const t of rows){
    const a=edges.get(t.parent_task_id)
    if(a){a.push(t.id);edges.get(t.id).push(t.parent_task_id)}
  }
  const ids=new Set([source.id])
  for(const id of ids)for(const neighbor of edges.get(id))ids.add(neighbor)
  return rows.filter(t=>ids.has(t.id)).sort((a,b)=>a.created-b.created||a.id.localeCompare(b.id))
}

function name(task){
  const r=task.recipe
  if(roses.has(r.action))return roses.get(r.action)+' · '+r.params.petal_count+' petals · '+r.params.petal_color
  return task.goal
}

function withColor(title,task){
  const color=task.recipe.params.petal_color||task.recipe.params.color
  if(/^#[A-Fa-f0-9]{6}$/.test(color)){
    const chip=el('span',{className:'colorChip','aria-hidden':'true'})
    chip.style.backgroundColor=color
    title.append(chip)
  }
  return title
}

export function versionsView(source,tasks,{open,remake,change,keep,back}){
  const versions=personalVersions(source,tasks)
  const index=versions.findIndex(t=>t.id===source.id)
  if(index<0)throw Error('Reopen this result from your own recent work.')
  const current=versions[index],recipe=current.recipe
  const first=versions.find(t=>t.id===current.parent_task_id)
  const diff=changes(first?.recipe,recipe)
  const tag=el('strong',{tabIndex:-1},'Version '+(index+1)+' of '+versions.length+' · '+name(current))
  const view=el('div',{className:'creationHistory'},withColor(tag,current))
  if(diff.length)view.append(p(diff.join(' · '),'versionDelta'))
  view.append(p(explanations[recipe.action]||'View the file or review another run.','quiet'))
  const actions=row(button('Back to result',back),button('Change it',()=>change(current),'primary'),
    button('Keep as tool',e=>keep(current,e)))
  view.append(actions)
  if(roses.has(recipe.action)){
    view.append(p('Use this color and petal count in another format.'))
    const formats=row()
    for(const [action,label] of roses)if(action!==recipe.action){
      formats.append(button(label,()=>remake(current,roseVariant(recipe,action))))
    }
    view.append(formats)
  }
  if(versions.length>1){
    const past=el('div',{className:'versionList'})
    for(const [i,t] of [...versions.entries()].reverse()){
      if(i===index)continue
      const title='Version '+(i+1)+' · '+name(t)
      const differences=changes(recipe,t.recipe)
      const entry=el('div',{className:'versionEntry'},withColor(p(title),t))
      if(differences.length)entry.append(p(differences.join(' · '),'quiet'))
      entry.append(row(button('View version '+(i+1),()=>open(t)),
        button('Make a copy',()=>remake(t,t.recipe))))
      past.append(entry)
    }
    view.append(p('Compare with this version'),past)
  }
  view.append(p('Every new file needs your approval. Existing versions stay saved. Tools keep settings only and start private.','quiet'))
  return view
}
