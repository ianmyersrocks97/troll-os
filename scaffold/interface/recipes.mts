type Recipe={name:string;fit:number;compatible:boolean;local:boolean;cost:number|null}
export function rank(items:Recipe[]){
 const price=(n:number|null)=>n!==null&&Number.isFinite(n)&&n>=0?n:Infinity
 return [...items].sort((a,b)=>b.fit-a.fit||Number(b.compatible)-Number(a.compatible)||
 Number(b.local)-Number(a.local)||(price(a.cost)===price(b.cost)?0:price(a.cost)-price(b.cost))||a.name.localeCompare(b.name,'en'))
}
export const book:Recipe[]=[
 {name:'Replace exporter',fit:2,compatible:true,local:true,cost:null},
 {name:'Still image only',fit:1,compatible:true,local:true,cost:2},
 {name:'Convert frames',fit:2,compatible:false,local:false,cost:null}]
export function recipeBook(){
 return ['RECIPE BOOK / simulated alpha export','Ranked by fit, compatibility, local readiness, cost','',
 ...rank(book).flatMap((r,i)=>[(i+1)+'. '+r.name,'   Fit '+r.fit+' / compatible '+(r.compatible?'yes':'no')+
   ' / local '+(r.local?'yes':'no')+' / cost '+(r.cost===null?'unknown':r.cost+' ms')])].join('\n')
}
export function card(meta:{id:string;version:string;scope:string;steps:string[];seconds:number}){
 if(!Number.isFinite(meta.seconds)||meta.seconds<=0)throw Error('Invalid wall limit')
 return ['INSPECTOR / pinned manifest / execution off',meta.id+' v'+meta.version+' / '+meta.scope,
  'Provider / isolated W11 site-preview-transfer','Input / edition (prints or glass)','Output / local preview ZIP',
  ...meta.steps.map((step,i)=>(i+1)+'. '+step),'Effects / audit files and package preview',
  'Network, activation, promotion, publish / disabled','Wall limit / '+meta.seconds+' s   Measured cost / unknown',
  'Safe pause / unknown','Verification / compare archive entries to approved edition',
  'Runtime readiness / untested in this session'].join('\n')
}
