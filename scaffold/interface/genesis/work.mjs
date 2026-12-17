import {$,el,button,row,line,p,h,say,choice,upload,download,store,restored} from './controls.mjs'
const source=__NOTES__
if(source.schema!=='g1-notes-view-v1'||source.truth!=='verified-fixture'||source.model_calls!==0)throw Error('Unsupported Notes evidence')
const max=32000
function readDraft(raw){
  const v=JSON.parse(raw)
  if(typeof v!=='string'||v.length>max)throw Error('Bad draft')
  return v
}
export function editor(){
  let text=restored('draft',readDraft,''),undo=[],redo=[],log=[]
  let index=0,view='compare',lastEdit=-Infinity
  function remember(action){
    log.unshift(action)
    if(log.length>40)log.pop()
  }
  function replace(next,action,manual=false){
    if(next===text)return
    if(next.length>max){say('This draft can hold 32,000 characters.');return}
    const now=performance.now()
    if(!manual||now-lastEdit>600){
      undo.push(text)
      if(undo.length>40)undo.shift()
      remember(action)
    }
    lastEdit=manual?now:-Infinity
    redo=[];text=next
  }
  function render({signal,navigate}){
    lastEdit=-Infinity
    const pair=source.pairs[index]
    const report=pair[view]
    const area=el('textarea',{id:'draft',value:text,maxLength:max,'aria-label':'Working copy',placeholder:'Write here or load the verified sample.'})
    const preview=el('div',{id:'preview',tabIndex:0,'aria-label':'Preview'})
    const history=el('div',{id:'activity'})
    const undoBtn=button('Undo',()=>travel(undo,redo,'Undo'))
    const redoBtn=button('Redo',()=>travel(redo,undo,'Redo'))
    const save=button('Save on device',()=>{
      if(store('draft',text)){
        remember('Saved locally');refresh()
        signal('progress','Saved on this device.',{value:1})
        say('Saved. Reopen Work after a restart to read this draft.')
      }else say('Storage unavailable. Export a copy to keep your work.')
    },'primary')
    function travel(from,to,label){
      if(!from.length)return
      lastEdit=-Infinity;to.push(text);text=from.pop()
      remember(label);refresh();signal('history',label+' complete.')
    }
    function refresh(){
      if(area.value!==text)area.value=text
      undoBtn.disabled=!undo.length;redoBtn.disabled=!redo.length
      history.replaceChildren(...log.map(s=>p('> '+s,'quiet')))
      preview.replaceChildren()
      if(!text)preview.append(p('The preview updates as you type.','quiet'))
      // The preview is inert, even for HTML and scripts.
      for(const s of text.split('\n').slice(0,160)){
        const tag=s.startsWith('# ')?'h2':s.startsWith('## ')?'h3':'p'
        preview.append(el(tag,{},s.replace(/^#{1,2} /,'')||' '))
      }
      if(text.split('\n').length>160)preview.append(p('Showing the first 160 lines.','quiet'))
    }
    const apply=(v,label,type)=>{
      replace(v,label);refresh();signal(type,label+'.');say('You can undo this edit.')
      if(!matchMedia('(prefers-reduced-motion: reduce)').matches&&document.documentElement.dataset.hgMotion!=='reduce')
        area.animate([{color:'#ffdf88'},{color:'inherit'}],{duration:1800})
    }
    area.oninput=()=>{replace(area.value,'Hand edit',true);refresh();signal('listen','Editing a local copy.')}
    area.onkeydown=e=>{
      if((e.ctrlKey||e.metaKey)&&['z','y'].includes(e.key.toLowerCase())){
        e.preventDefault();(e.shiftKey||e.key.toLowerCase()==='y'?redoBtn:undoBtn).click()
      }
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();save.click()}
    }
    const format=button('Make checklist',()=>{
      const result=text.split('\n').map(s=>s.trim()&&!/^\s*(#|[-*] \[)/.test(s)?'- [ ] '+s:s).join('\n')
      if(!text.trim())return say('Write one task per line first.')
      if(result===text)return say('These lines already have checkboxes.')
      if(result.length>max)return say('This draft is too long for checkboxes.')
      apply(result,'Added checkboxes with a local rule','explain')
    })
    const reference=el('details',{},el('summary',{},'Read verified source and citations'),
      p('Saved HIVE fixture · Deterministic comparison · No model calls','quiet'),
      el('pre',{},report.markdown),p('Archive SHA-256 '+report.artifact,'quiet'))
    const loaded=()=>apply(report.markdown,'Loaded '+pair.title+' '+view,view==='compare'?'compare':'steps')
    const route=el('details',{},el('summary',{},'How this sample was made'),
      p('Read two files → local retrieval'),p('Compare changes → deterministic rules'),
      p('Check citations → independent byte checks'),p('Save and reopen → HIVE'),
      p('The original receipt stays unchanged. Your edits affect a separate working copy.','quiet'))
    refresh()
    return [
      choice('Sample',pair.id,source.pairs.map(x=>[x.id,x.title]),v=>{index=source.pairs.findIndex(x=>x.id===v);navigate('work')}),
      choice('Result',view,[['compare','Comparison'],['checklist','Checklist']],v=>{view=v;navigate('work')}),
      row(button('Load sample',loaded),upload('Open text file','.md,.txt,.json,.js,.css,.html',max,s=>apply(s,'Opened a text file','code'))),
      reference,route,
      el('div',{id:'editGrid'},el('div',{},h('Working copy'),area),el('div',{},h('Live preview'),preview)),
      row(undoBtn,redoBtn,format,save,button('Export .md',()=>download('Genie-notes.md',text,'text/markdown'))),
      el('details',{},el('summary',{},'Edit history'),history),
      p('No code runs in this preview. Files stay on this device.','quiet')
    ]
  }
  return render
}
