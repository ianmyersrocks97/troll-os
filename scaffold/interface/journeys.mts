export const journeys={
 wait:'Waiting for a slot', download:'Downloading assets', load:'Loading tools',
 generate:'Generating a draft', render:'Rendering a preview', verify:'Checking the result'
}
type Stage=keyof typeof journeys
type Requirement='controls'|'data'|'provider'|'result'
type Ready='pending'|'ready'|'failed'|'unavailable'
export class View {
 revision=0
 selected=''
 status:Record<Requirement,Ready>={controls:'ready',data:'pending',provider:'unavailable',result:'pending'}
 errors=new Map<Requirement,string>()
 blocker=''
 effect:{until:number;priority:number;from:string;stage:Stage}|null=null
 caption=''
 select(id:string,retry=false) {
   if(!retry && id===this.selected)return this.revision
   this.errors.clear();this.selected=id; this.revision++;this.effect=null;this.caption='';this.blocker=''
   this.status={controls:'ready',data:'pending',provider:'unavailable',result:'pending'}
   return this.revision
 }
 report(revision:number,key:Requirement,state:Ready,reason=''){
   if(revision!==this.revision)return false
   this.status[key]=state
   if(state==='failed'||state==='unavailable')this.errors.set(key,reason||state)
   else this.errors.delete(key)
   const previous=this.blocker
   this.blocker=this.errors.values().next().value??''
   if(this.blocker || this.can('result')){
     this.effect=null;this.caption=this.blocker||'ready'
   } else if(previous || this.caption==='ready')this.caption=''
   return true
 }
 can(...needs:Requirement[]){return needs.every(key=>this.status[key]==='ready')}
 show(stage:Stage,now:number,motion=false,priority=1,revision=this.revision){
   if(revision!==this.revision||this.blocker||this.can('result'))return
   if(this.effect && now<this.effect.until && priority<this.effect.priority)return
   const from=this.pose(now)
   this.caption=journeys[stage]
   this.effect=motion?{stage,from,until:now+240,priority}:null
 }
 pose(now:number){
   if(this.effect && now>=this.effect.until)this.effect=null
   return this.blocker?'error':this.can('result')?'idle':this.effect?.stage??(this.caption?'busy':'idle')
 }
}
