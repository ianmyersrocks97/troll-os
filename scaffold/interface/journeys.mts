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
 blocker=''
 effect:{until:number;priority:number;from:string;stage:Stage}|null=null
 caption=''
 select(id:string) {
   if(id===this.selected)return this.revision
   this.selected=id; this.revision++;this.effect=null;this.caption='';this.blocker=''
   this.status={controls:'ready',data:'pending',provider:'unavailable',result:'pending'}
   return this.revision
 }
 report(revision:number,key:Requirement,state:Ready,reason=''){
   if(revision!==this.revision)return false
   this.status[key]=state
   if(state==='failed'||state==='unavailable'||(key==='result'&&state==='ready')){
     this.effect=null; this.blocker=reason;this.caption=reason||state
   }
   return true
 }
 can(...needs:Requirement[]){return needs.every(key=>this.status[key]==='ready')}
 show(stage:Stage,now:number,motion=false,priority=1){
   if(this.effect && now<this.effect.until && priority<this.effect.priority)return
   const from=this.pose(now)
   this.caption=journeys[stage]
   this.effect=motion?{stage,from,until:now+240,priority}:null
 }
 pose(now:number){
   if(this.effect && now>=this.effect.until)this.effect=null
   return this.blocker?'error':this.effect?.stage??(this.caption?'busy':'idle')
 }
}
