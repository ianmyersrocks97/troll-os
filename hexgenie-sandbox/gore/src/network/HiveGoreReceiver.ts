export type Vec3 = [number,number,number]
export type GoreType = 'slice'|'gib'|'splatter'|'tear'
export type Source = 'haunt_ar'|'troll_os'
export type GoreEvent = {
  event:'gore_trigger'
  type:GoreType
  position:Vec3
  normal:Vec3
  force:number
  source:Source
}
export type Trigger = Omit<GoreEvent,'event'|'source'> & {target?:string}
export type Transport = {
  send?: (data:string)=>void
  readyState?: number
  subscribe?: (receive:(data:unknown)=>void)=>()=>void
  addEventListener?: (type:string,receive:(data:any)=>void)=>void
  removeEventListener?: (type:string,receive:(data:any)=>void)=>void
}

const kinds = new Set(['slice','gib','splatter','tear'])
const keys = ['event','type','position','normal','force','source']
const isVec = (v:unknown):v is Vec3 => Array.isArray(v) && v.length===3 && v.every(Number.isFinite)

export function parseGoreEvent(message:unknown):GoreEvent|null {
  let value:any = message
  if (typeof value==='string') {
    if(value.length>4096) return null
    try { value=JSON.parse(value) } catch { return null }
  }
  if (!value || typeof value!=='object' || Array.isArray(value) ||
      Object.keys(value).length!==keys.length || !keys.every(key=>Object.hasOwn(value,key))) return null
  const {event,type,position,normal,force,source} = value
  if (event!=='gore_trigger' || !kinds.has(type) || !isVec(position) ||
      !isVec(normal) || !normal.some(n=>n!==0) || !Number.isFinite(force) || force<0 || force>1024 ||
      (source!=='haunt_ar' && source!=='troll_os')) return null
  return {event,type,position:[...position],normal:[...normal],force,source}
}

export function createHiveGoreBridge({
  transport,sendEvent,onEvent,onRemote
}:{
  transport?:Transport
  sendEvent?:(event:GoreEvent)=>void
  onEvent?:(event:GoreEvent)=>void
  onRemote:(event:GoreEvent)=>void
}) {
  let disposed=false
  const receive=(message:unknown)=>{
    if(disposed) return false
    const event=parseGoreEvent(message)
    if(!event || event.source!=='haunt_ar') return false
    onRemote(event)
    onEvent?.(event)
    return true
  }
  const listen=(message:{data?:unknown})=>receive(message.data ?? message)
  const unsubscribe=transport?.subscribe?.(receive)
  if(!transport?.subscribe) transport?.addEventListener?.('message',listen)
  return {
    receive,
    emit(value:Trigger) {
      if(disposed) return null
      const {type,position,normal,force}=value
      const event=parseGoreEvent({event:'gore_trigger',type,position,normal,force,source:'troll_os'})
      if(!event) return null
      onEvent?.(event)
      if(sendEvent) sendEvent(event)
      else if(transport?.readyState===1 || transport?.readyState===undefined)
        transport?.send?.(JSON.stringify(event))
      return event
    },
    dispose() {
      if(disposed) return
      disposed=true
      unsubscribe?.()
      if(!transport?.subscribe) transport?.removeEventListener?.('message',listen)
    }
  }
}
