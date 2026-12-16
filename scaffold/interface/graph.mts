type Link={from:string;to:string;out:string;input:string;converter?:string;permission?:boolean}
export const links:Link[]=[
 {from:'Mesh',to:'Render',out:'mesh',input:'mesh'},
 {from:'Render',to:'Still',out:'RGBA',input:'RGB',converter:'Drop alpha / cost unknown'},
 {from:'Render',to:'Writer',out:'RGBA',input:'RGBA'},
 {from:'Writer',to:'Alpha',out:'RGB',input:'RGBA'},
 {from:'Profile',to:'HDR',out:'',input:'ICC'},
 {from:'Still',to:'Publish',out:'PNG',input:'PNG',permission:false}]
export function socket(l:Link){
 if(l.permission===false)return '! ! unauthorized / permission required'
 if(!l.out)return '? ? missing / requires '+l.input
 if(l.out===l.input)return '--- compatible'
 if(l.converter)return '-+- convertible / '+l.converter
 return '-X- incompatible / Expected '+l.input+', received '+l.out
}
export function trace(graph:Link[],target:string){
 const seen=new Set<string>()
 function walk(id:string):Link[]{
  if(seen.has(id))return []
  seen.add(id)
  return graph.filter(l=>l.to===id).flatMap(l=>[...walk(l.from),l])
 }
 return walk(target)
}
export function workbench(target:string,collapsed:boolean,repair:boolean){
 if(target!=='All'&&!links.some(l=>l.to===target))throw Error('Unknown output')
 const graph=links.map(l=>repair&&l.from==='Writer'?{...l,out:'RGBA'}:l)
 const path=target==='All'?graph:trace(graph,target)
 const result=path.map(l=>'['+l.from+':'+(l.out||'?')+'] '+socket(l)+' -> ['+l.to+':'+l.input+']')
 return ['WORKBENCH / simulated / no execution',repair?'Copy / replacement writer':'Original / RGB writer',
  ...(collapsed?['[Assembly / '+path.length+' links]']:result),
  'Socket compatibility alone does not verify output.'].join('\n')
}
