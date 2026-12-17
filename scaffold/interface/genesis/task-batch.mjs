// Stage 1B item 10: run a tool over many photos, pause it, and resume after a
// restart with no duplicate exports. The run lives in its task record. An
// export is the result written under a fixed key (out/<task>/<item>) in the
// same transaction that marks the item done and logs the event; an item
// already done is never written again. A restart mid-item leaves that item
// pending, so it runs again and lands once. Runs in this page, not in HIVE.
import {addEvent,doneCount} from './task-record.mjs'

export const outKey=(task,item)=>'out/'+task+'/'+item
export const inKey=(task,item)=>'orig/'+task+'/'+item

export function createRunner({store,work,onChange=()=>{}}){
  let active=null
  const mark=(id,fn,extra)=>store.update('tasks',id,r=>{if(!r?.run)return undefined;return fn(r)},extra)
  async function run(id){
    // Resume pressed while a pause is still landing: the run simply carries on.
    if(active){if(active.id!==id)return 'busy';active.stop=false;return 'running'}
    const me=active={id,stop:false}
    const fail=async e=>{await mark(id,r=>{if(r.run.state==='done')return undefined;r.run.state='paused';addEvent(r,'batch-failed',{reason:String(e?.message||e).slice(0,200)});return r}).catch(()=>{})}
    try{
      // Deleted in another tab, or its copies removed there: say so, never "done".
      const at=await store.get('tasks',id)
      if(!at?.run)return 'gone'
      if(at.inputs.files.length&&!at.inputs.files.some(f=>f.stored))return 'removed'
      let startRes='gone'
      await mark(id,r=>{
        if(r.run.state==='done'){startRes='done';return undefined}
        startRes='ok';addEvent(r,doneCount(r.run)?'batch-resume':'batch-start',{done:doneCount(r.run),of:r.run.items.length})
        r.run.state='running';return r
      })
      if(startRes!=='ok')return startRes
      onChange()
      for(;;){
        // Paused, unless it was deleted meanwhile (another tab) or already finished: then say that.
        if(me.stop){
          let res='gone'
          await mark(id,r=>{
            if(r.run.state==='done'){res='done';return undefined}
            res='paused';r.run.state='paused';addEvent(r,'batch-pause',{done:doneCount(r.run)});return r
          })
          onChange();return res
        }
        const rec=await store.get('tasks',id)
        if(!rec?.run)return 'gone'
        const item=rec.run.items.find(i=>i.status==='pending')
        const copy=f=>rec.inputs.files.find(x=>x.id===f.id)
        if(item&&copy(item)?.stored===false){
          let res='gone'
          await mark(id,r=>{
            if(r.run.state==='done'){res='done';return undefined}
            res='removed';r.run.state='paused';addEvent(r,'batch-pause',{done:doneCount(r.run)});return r
          })
          onChange();return res
        }
        if(!item){
          // Two tabs can reach the end together: only the first marks it done.
          await mark(id,r=>{if(r.run.state==='done'||r.run.items.some(i=>i.status==='pending'))return undefined;r.run.state='done';addEvent(r,'batch-done',{done:doneCount(r.run),of:r.run.items.length});return r})
          onChange();return 'done'
        }
        let out=null,reason=null
        try{
          const input=await store.get('blobs',inKey(id,item.id))
          if(!input)throw Error('The stored copy was removed.')
          out=await work(input,item,rec.run.params)
        }catch(e){reason=String(e?.message||e).slice(0,200)}
        const key=outKey(id,item.id)
        await mark(id,r=>{
          const it=r.run.items.find(i=>i.id===item.id)
          // Already done (another tab, or a replay): write nothing again. Its
          // stored copy removed meanwhile (another tab): no result is kept from it.
          if(!it||it.status!=='pending')return undefined
          if(r.inputs.files.find(f=>f.id===item.id)?.stored===false)return undefined
          if(reason){it.status='failed';it.reason=reason;return r}
          it.status='done';it.out={key,name:out.name,bytes:out.blob.size,width:out.width,height:out.height,type:out.blob.type}
          r.outputs.push({id:item.id,inputId:item.id,name:out.name,type:out.blob.type,bytes:out.blob.size,width:out.width,height:out.height,key,at:Date.now()})
          addEvent(r,'exported',{item:item.id,name:out.name,width:out.width,height:out.height})
          return r
        },reason?[]:[{s:'blobs',k:key,v:out.blob}])
        onChange()
      }
    }catch(e){await fail(e);onChange();return 'failed'}
    finally{if(active===me)active=null}
  }
  return {
    run,
    // Pause finishes the item in hand, then stops.
    pause(id){if(active&&(!id||active.id===id))active.stop=true},
    get active(){return active?.id??null},
    get stopping(){return !!active?.stop}
  }
}
