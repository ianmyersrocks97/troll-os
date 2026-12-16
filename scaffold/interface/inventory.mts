export const readiness=['Ready here','Ready elsewhere','One part missing','Needs permission','Untested','Incompatible']
export const tiles=[
 ['Mesh import','Fixture mesh reader',0],['Remote render','Fixture render station',1],
 ['Alpha export','Fixture RGB writer',2],['Publish','Fixture publisher',3],
 ['Batch resize','Fixture resampler',4],['HDR output','Fixture SDR writer',5]
] as const
export function inventory(filter:number){
 if(!Number.isInteger(filter)||filter<0||filter>readiness.length)throw Error('Unknown readiness filter')
 return ['INVENTORY / simulated availability','',...tiles.filter(t=>!filter||t[2]===filter-1)
  .flatMap(([name,provider,state])=>['['+name+'] '+readiness[state],'  '+provider,''])].join('\n')
}
